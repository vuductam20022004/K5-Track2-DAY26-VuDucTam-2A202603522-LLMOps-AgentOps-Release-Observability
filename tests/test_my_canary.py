"""Unit tests tự viết cho Bonus B1 — StickyRouter (src/lab/canary.py)."""

from lab.canary import StickyRouter


def _find_session_in_bucket_range(router: StickyRouter, low: int, high: int, start: int = 0) -> str:
    """Tìm một session_id có bucket nằm trong [low, high)."""
    i = start
    while True:
        sid = f"ticket-session-{i}"
        if low <= router.bucket(sid) < high:
            return sid
        i += 1


def test_sticky_assignment_survives_canary_ramp_up():
    """Tăng tỉ lệ canary 5% -> 25% -> 50% không được đổi cohort của session đang mở.

    Test này sẽ FAIL nếu assign() đánh giá lại `bucket(session_id) < canary_percent` ở mỗi lượt.
    """
    router = StickyRouter(salt="logix")
    router.set_percent(5)

    # Session có bucket trong [5, 25): lúc 5% sẽ vào "stable"
    open_sid = _find_session_in_bucket_range(router, 5, 25)
    assert router.assign(open_sid) == "stable"

    # Tăng canary lên 25% rồi 50%: session đang mở vẫn giữ nguyên "stable"
    router.set_percent(25)
    assert router.assign(open_sid) == "stable"

    router.set_percent(50)
    assert router.assign(open_sid) == "stable"

    # Nhưng một session MỚI khác cũng có bucket trong [5, 25) ở mức 50% sẽ vào "canary"
    new_sid = _find_session_in_bucket_range(router, 5, 25, start=int(open_sid.split("-")[-1]) + 1)
    assert router.assign(new_sid) == "canary"


def test_sticky_assignment_survives_canary_scale_down_until_end():
    """Session đang ở canary giữ nguyên cohort khi hạ tỉ lệ, chỉ giải phóng sau end_session()."""
    router = StickyRouter(salt="logix")
    router.set_percent(50)

    canary_sid = _find_session_in_bucket_range(router, 10, 50)
    assert router.assign(canary_sid) == "canary"

    # Hạ tỉ lệ xuống 5%: session đang mở vẫn phải ở "canary"
    router.set_percent(5)
    assert router.assign(canary_sid) == "canary"

    # Sau khi ticket đóng, gán lại sẽ đi "stable" theo tỉ lệ mới (5%)
    router.end_session(canary_sid)
    assert router.assign(canary_sid) == "stable"


def test_abort_stops_new_canary_and_returns_sorted_drain_list():
    """Khi abort(), tỉ lệ về 0, session mới luôn đi stable, và trả về danh sách canary cần drain sắp xếp tăng dần."""
    router = StickyRouter(salt="logix")
    router.set_percent(50)

    c1 = _find_session_in_bucket_range(router, 0, 50, start=0)
    c2 = _find_session_in_bucket_range(router, 0, 50, start=100)
    s1 = _find_session_in_bucket_range(router, 50, 100, start=0)

    assert router.assign(c2) == "canary"
    assert router.assign(c1) == "canary"
    assert router.assign(s1) == "stable"

    to_drain = router.abort()
    assert router.aborted is True
    assert router.canary_percent == 0
    assert to_drain == sorted([c1, c2])

    # Session đang mở ở canary vẫn giữ cohort cũ trong lúc drain
    assert router.assign(c1) == "canary"
    assert router.assign(s1) == "stable"

    # Session mới (dù bucket < 50 và kể cả set_percent lại) vẫn đi "stable" vì đã aborted
    router.set_percent(100)
    brand_new = _find_session_in_bucket_range(router, 0, 10, start=500)
    assert router.assign(brand_new) == "stable"

    # Đóng session c1 -> không còn trong danh sách drain
    router.end_session(c1)
    assert router.abort() == [c2]
