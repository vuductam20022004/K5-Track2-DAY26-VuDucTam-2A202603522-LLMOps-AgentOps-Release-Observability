"""Release unit = config bundle có version (slide §2).

Một bundle gom mọi thứ quyết định hành vi của trợ lý: model, tham số decoding, prompt và tool schema.
Bundle được định danh bằng content hash (digest) để rollback khôi phục đúng thứ đã chạy.
"""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import yaml

# Các trường quyết định hành vi -> phải nằm trong digest.
PINNED_FIELDS = ("model", "params", "prompt", "tools")
# Các trường mô tả (name, description, commit_message, ...) KHÔNG được làm đổi digest.


def compute_digest(data: dict) -> str:
    """Tính content hash của bundle.

    Yêu cầu (có test công khai và test ẩn kiểm tra):
    - Chỉ dùng các trường trong PINNED_FIELDS có mặt trong `data`; bỏ qua mọi trường khác.
    - Kết quả không phụ thuộc thứ tự key, kể cả key lồng bên trong (ví dụ trong `params`).
    - Đổi bất kỳ giá trị nào trong PINNED_FIELDS (ví dụ temperature 0.2 -> 0.3) phải ra digest khác.
    - Định dạng trả về: "sha256:" + 16 ký tự hex đầu tiên của SHA-256, ví dụ "sha256:3f2a9c0d11b4e7aa".
    """
    pinned = {k: data[k] for k in PINNED_FIELDS if k in data}
    canonical = json.dumps(pinned, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return f"sha256:{_sha(canonical)[:16]}"


@dataclass
class Bundle:
    path: Path
    data: dict
    digest: str

    @property
    def name(self) -> str:
        return self.data.get("name", self.path.stem)

    @property
    def model(self) -> str:
        return self.data["model"]

    @property
    def prompt(self) -> str:
        return self.data["prompt"]

    @property
    def params(self) -> dict:
        return self.data.get("params", {})

    @property
    def tools(self) -> list:
        return self.data.get("tools", [])


def load_bundle(path) -> Bundle:
    path = Path(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    missing = [k for k in ("model", "prompt") if k not in data]
    if missing:
        raise ValueError(f"{path}: bundle thiếu trường {missing}")
    return Bundle(path=path, data=data, digest=compute_digest(data))


def save_bundle(data: dict, path) -> Bundle:
    path = Path(path)
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=1000), encoding="utf-8")
    return load_bundle(path)


def diff_bundles(a: dict, b: dict) -> list[str]:
    """Liệt kê các trường pinned khác nhau giữa hai bundle (dùng khi điều tra sự cố)."""
    out = []
    for key in PINNED_FIELDS:
        if json.dumps(a.get(key), sort_keys=True, ensure_ascii=False) != json.dumps(b.get(key), sort_keys=True, ensure_ascii=False):
            out.append(key)
    return out


def _sha(text: str) -> str:  # tiện ích dùng chung
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
