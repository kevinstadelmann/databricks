from datetime import UTC, datetime

from formatting import fmt_ago, fmt_count, fmt_datetime, fmt_duration, fmt_percent, to_bool, to_number


def test_numbers():
    assert to_number("42") == 42
    assert to_number("") is None and to_number(None) is None and to_number("abc") is None
    assert fmt_count("1234") == "1,234" and fmt_count(None) == "–"
    assert fmt_percent(0.8) == "80.0%" and fmt_percent("") == "–"


def test_durations():
    assert fmt_duration(33) == "33s"
    assert fmt_duration(98) == "1m 38s"
    assert fmt_duration(3 * 3600 + 15 * 60) == "3h 15m"
    assert fmt_duration(None) == "–"


def test_bool():
    assert to_bool(True) and to_bool("true") and not to_bool("false") and not to_bool(None)


def test_times():
    now = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
    assert fmt_ago(datetime(2026, 12, 16, 11, 59, 40), now) == "just now"
    assert fmt_ago(datetime(2026, 12, 16, 11, 35), now) == "25 min ago"
    assert fmt_ago("2026-12-16T06:00:00Z", now) == "6 h ago"
    assert fmt_ago(datetime(2026, 12, 10, 12, 0), now) == "6 days ago"
    assert fmt_ago(None, now) == "–"
    assert fmt_datetime(datetime(2026, 12, 16, 8, 25)) == "2026-12-16 08:25 UTC"
