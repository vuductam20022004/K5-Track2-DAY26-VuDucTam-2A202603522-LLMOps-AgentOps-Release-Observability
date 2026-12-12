"""(Bonus B1) Session router cho canary: giữ nguyên bundle trong cả session (slide §3).

Ticket hỗ trợ là hội thoại nhiều lượt. Nếu mỗi lượt lại "bốc thăm" theo tỉ lệ canary hiện tại, một ticket
có thể đổi bundle giữa chừng khi tăng tỉ lệ 5% -> 25%. Router phải gán cohort MỘT LẦN cho mỗi session.
"""

import hashlib


class StickyRouter:
    def __init__(self, salt: str = "logix"):
        self.salt = salt
        self.canary_percent = 0          # 0..100, chỉ áp dụng cho session MỚI
        self.aborted = False
        self.assignments: dict[str, str] = {}   # session_id -> "canary" | "stable"

    def bucket(self, session_id: str) -> int:
        """Có sẵn: số 0..99 ổn định theo session_id."""
        return int(hashlib.sha256(f"{self.salt}:{session_id}".encode()).hexdigest(), 16) % 100

    def set_percent(self, percent: int) -> None:
        if not 0 <= percent <= 100:
            raise ValueError("percent phải trong 0..100")
        self.canary_percent = percent

    def assign(self, session_id: str) -> str:
        """Trả về "canary" hoặc "stable" cho session.

        Luật:
        - Session đã được gán: luôn trả lại cohort cũ (kể cả khi đổi tỉ lệ hoặc sau abort).
        - Session mới: "canary" nếu chưa abort và bucket(session_id) < canary_percent, ngược lại "stable";
          lưu lại kết quả.
        """
        if session_id in self.assignments:
            return self.assignments[session_id]
        cohort = (
            "canary"
            if (not self.aborted and self.bucket(session_id) < self.canary_percent)
            else "stable"
        )
        self.assignments[session_id] = cohort
        return cohort

    def end_session(self, session_id: str) -> None:
        """Ticket đóng: giải phóng assignment."""
        self.assignments.pop(session_id, None)

    def abort(self) -> list[str]:
        """Analyzer báo FAIL: dừng canary.

        Luật: đánh dấu aborted, đưa canary_percent về 0 (mọi session mới đi stable),
        và trả về danh sách session_id đang ở "canary" (sắp xếp tăng dần) để drain có kiểm soát.
        """
        self.aborted = True
        self.canary_percent = 0
        return sorted(sid for sid, cohort in self.assignments.items() if cohort == "canary")
