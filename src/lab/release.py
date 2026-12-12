"""Pipeline phát hành: eval -> gate -> promote / chặn / tạm dừng -> ghi audit (slide §3).

Phần đã có sẵn: chạy eval cho baseline và candidate, gọi gate, rollback, ghi file audit.
Phần bạn viết (TODO CP4): `decide_and_record` — quyết định làm gì với kết quả gate và ghi lại vì sao.
"""

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .evaluate import evaluate, save_report
from .gate import decide

AUDIT_FIELDS = (
    "release_id", "timestamp", "actor", "stage", "decision", "action",
    "candidate_version", "candidate_digest", "baseline_version", "baseline_digest",
    "policy_version", "dataset_version", "evidence", "override", "production_version_after",
)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_release_id() -> str:
    return "rel-" + uuid.uuid4().hex[:10]


def append_audit(path, record: dict) -> None:
    """Ghi thêm MỘT dòng JSON vào cuối audit log (append-only, không sửa dòng cũ)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def decide_and_record(*, release_id: str, gate_result: dict, candidate, baseline_entry: dict, registry, audit_path, policy: dict,
                      dataset_version: str, evidence: dict, actor: str, override: dict | None = None) -> dict:
    """Quyết định hành động sau gate, cập nhật registry và ghi audit. Trả về bản ghi audit (dict).

    Tham số:
        release_id: mã lần phát hành (đã dùng để đặt tên file report) — ghi đúng mã này vào audit.
        gate_result: kết quả `gate.decide(...)`.
        candidate: Bundle candidate (có .digest, .path, .data).
        baseline_entry: entry của version đang giữ nhãn production (dict trong registry: version, digest, ...).
        registry: LocalRegistry — dùng `registry.register(bundle)` và `registry.set_label(version, "production", reason)`.
        audit_path: đường dẫn audit log; ghi bằng `append_audit(audit_path, record)`.
        policy: nội dung policy.yaml (có "policy_version", "allowed_overrides").
        evidence: dict đường dẫn tới report baseline/candidate/gate.
        override: None, hoặc {"name": ..., "reason": ..., "ticket": ...} khi cần promote khẩn cấp dù gate không PASS.

    Luật (test công khai và test ẩn kiểm tra):
    1. Luôn `register` candidate (version bất biến; cùng digest thì registry trả lại version cũ).
    2. Chọn `action`:
       - decision "PASS"                         -> dời nhãn production sang candidate, action = "promoted"
       - không PASS và có override hợp lệ        -> dời nhãn production sang candidate, action = "override-promoted"
       - "FAIL" và không override                -> KHÔNG đụng production, action = "blocked"
       - "INCONCLUSIVE" và không override        -> KHÔNG đụng production, action = "paused"
       Override hợp lệ khi: override["name"] nằm trong policy["allowed_overrides"], và "reason", "ticket"
       đều là chuỗi không rỗng. Override không hợp lệ -> raise ValueError, KHÔNG ghi audit, KHÔNG promote.
    3. Ghi đúng một bản ghi audit có đủ các key trong AUDIT_FIELDS:
       stage = "production"; override = dict override (nếu có) hoặc None;
       production_version_after = version đang giữ nhãn production SAU khi xử lý xong.
    """
    decision = gate_result["decision"]
    if decision not in ("PASS", "FAIL", "INCONCLUSIVE"):
        raise ValueError(f"Decision không hợp lệ: {decision}")

    if override is not None:
        if not isinstance(override, dict):
            raise ValueError("Override phải là dict chứa name, reason và ticket.")
        ov_name = override.get("name")
        ov_reason = override.get("reason")
        ov_ticket = override.get("ticket")
        allowed = policy.get("allowed_overrides") or []
        if not isinstance(ov_name, str) or ov_name not in allowed:
            raise ValueError(f"Override '{ov_name}' không hợp lệ; cho phép: {allowed}")
        if not isinstance(ov_reason, str) or not ov_reason.strip():
            raise ValueError("Override bắt buộc phải có 'reason' là chuỗi không rỗng.")
        if not isinstance(ov_ticket, str) or not ov_ticket.strip():
            raise ValueError("Override bắt buộc phải có 'ticket' là chuỗi không rỗng.")

    cand_entry = registry.register(candidate)

    if decision == "PASS":
        registry.set_label(cand_entry["version"], "production", reason=f"promoted ({release_id})")
        action = "promoted"
    elif override is not None:
        registry.set_label(
            cand_entry["version"],
            "production",
            reason=f"override {override['name']}: {override['reason']} ({override['ticket']})",
        )
        action = "override-promoted"
    elif decision == "FAIL":
        action = "blocked"
    else:
        action = "paused"

    prod_after = registry.by_label("production")
    record = {
        "release_id": release_id,
        "timestamp": now(),
        "actor": actor,
        "stage": "production",
        "decision": decision,
        "action": action,
        "candidate_version": cand_entry["version"],
        "candidate_digest": cand_entry["digest"],
        "baseline_version": baseline_entry["version"],
        "baseline_digest": baseline_entry["digest"],
        "policy_version": policy["policy_version"],
        "dataset_version": dataset_version,
        "evidence": evidence,
        "override": override if override is not None else None,
        "production_version_after": prod_after["version"] if prod_after else None,
    }
    append_audit(audit_path, record)
    return record


# ---------------------------------------------------------------------------
# Phần dưới đã hoàn chỉnh.
# ---------------------------------------------------------------------------

def run_release(*, candidate, registry, policy: dict, tickets: list[dict], dataset_version: str, student_id: str,
                reports_dir: Path, audit_path: Path, actor: str, tracer=None, override: dict | None = None,
                judge_timeout: float = 0.0, limit: int | None = None) -> dict:
    from .bundle import load_bundle

    baseline_entry = registry.by_label("production")
    if baseline_entry is None:
        raise SystemExit("Registry chưa có version production. Chạy `python src/run.py init` trước.")
    from .config import REPO_ROOT

    baseline = load_bundle(REPO_ROOT / baseline_entry["bundle_path"])
    if baseline.digest != baseline_entry["digest"]:
        raise SystemExit(f"File {baseline_entry['bundle_path']} đã bị sửa sau khi đăng ký (digest khác). "
                         "Version trong registry là bất biến: hãy tạo bundle mới thay vì sửa bundle cũ.")
    if candidate.digest == baseline.digest:
        raise SystemExit("Candidate giống hệt production (cùng digest) — không có gì để phát hành.")

    rows = tickets[:limit] if limit else tickets
    release_id = new_release_id()
    rep_base = evaluate(baseline, rows, student_id=student_id, dataset_version=dataset_version,
                        run_label="baseline", version_label=f"v{baseline_entry['version']}-{baseline.digest[7:15]}",
                        judge_timeout=judge_timeout, tracer=tracer)
    rep_cand = evaluate(candidate, rows, student_id=student_id, dataset_version=dataset_version,
                        run_label="candidate", version_label=f"cand-{candidate.digest[7:15]}",
                        judge_timeout=judge_timeout, tracer=tracer)
    gate_result = decide(rep_base["metrics"], rep_cand["metrics"], policy)

    paths = {k: reports_dir / f"{release_id}-{k}.json" for k in ("baseline", "candidate", "gate")}
    save_report(rep_base, paths["baseline"])
    save_report(rep_cand, paths["candidate"])
    save_report({"release_id": release_id, "baseline_run": rep_base["run_id"], "candidate_run": rep_cand["run_id"],
                 **gate_result}, paths["gate"])
    from .registry import _rel

    record = decide_and_record(
        release_id=release_id, gate_result=gate_result, candidate=candidate, baseline_entry=baseline_entry, registry=registry,
        audit_path=audit_path, policy=policy, dataset_version=dataset_version,
        evidence={k: _rel(p) for k, p in paths.items()}, actor=actor, override=override,
    )
    return {"record": record, "baseline": rep_base, "candidate": rep_cand, "gate": gate_result}


def rollback(*, registry, to_version: int, audit_path: Path, actor: str, reason: str, ticket: str,
             policy: dict) -> dict:
    """Rollback = dời nhãn production về một version cũ. Không chạy eval, không deploy lại (slide §3)."""
    if not reason or not ticket:
        raise ValueError("Rollback cần --reason và --ticket để lưu vết.")
    before = registry.by_label("production")
    target = registry.entry(to_version)
    registry.set_label(to_version, "production", reason=f"rollback: {reason} ({ticket})")
    record = {
        "release_id": new_release_id(), "timestamp": now(), "actor": actor, "stage": "production",
        "decision": "ROLLBACK", "action": "rolled-back",
        "candidate_version": target["version"], "candidate_digest": target["digest"],
        "baseline_version": before["version"] if before else None, "baseline_digest": before["digest"] if before else None,
        "policy_version": policy["policy_version"], "dataset_version": None, "evidence": {},
        "override": {"name": "rollback", "reason": reason, "ticket": ticket},
        "production_version_after": registry.by_label("production")["version"],
    }
    append_audit(audit_path, record)
    return record
