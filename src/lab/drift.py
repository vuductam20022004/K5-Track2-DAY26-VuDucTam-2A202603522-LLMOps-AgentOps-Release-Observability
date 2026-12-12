"""(Bonus B2) Phát hiện drift đầu vào bằng PSI trên phân phối category (slide §5).

Mùa cao điểm (ship hàng dịp lễ) làm đổi đầu vào dù model không đổi. PSI đo mức lệch giữa hai phân phối.
Quy ước thường dùng: PSI < 0.1 ổn định, 0.1–0.2 theo dõi, > 0.2 drift đáng kể.
"""

import math
from collections import Counter

CATEGORIES = ["giao_tre", "hang_hong", "sai_dia_chi", "hoan_tien", "khac"]


def distribution(rows: list[dict], categories=CATEGORIES) -> dict:
    """Có sẵn: tỉ lệ từng category (theo nhãn gold) trong `rows`."""
    c = Counter(r["gold"]["category"] for r in rows)
    n = sum(c[k] for k in categories) or 1
    return {k: c[k] / n for k in categories}


def psi(expected: dict, actual: dict, eps: float = 1e-4) -> float:
    """Population Stability Index giữa hai phân phối (dict category -> tỉ lệ).

    PSI = sum over k of (a_k - e_k) * ln(a_k / e_k), với e_k = max(expected[k], eps), a_k = max(actual[k], eps).
    Category thiếu trong một dict được coi là tỉ lệ 0 (rồi áp eps). Lấy hợp các key của hai dict.
    """
    keys = set(expected) | set(actual)
    total = 0.0
    for k in keys:
        e_k = max(float(expected.get(k, 0.0)), eps)
        a_k = max(float(actual.get(k, 0.0)), eps)
        total += (a_k - e_k) * math.log(a_k / e_k)
    return total


def drift_level(value: float) -> str:
    return "stable" if value < 0.1 else ("watch" if value <= 0.2 else "drift")
