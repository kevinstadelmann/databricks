"""Display formatting. Timestamps from the warehouse are naive datetimes in UTC."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any


def to_number(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return n if math.isfinite(n) else None


def to_bool(value: Any) -> bool:
    return value is True or (isinstance(value, str) and value.lower() == "true")


def fmt_count(value: Any) -> str:
    n = to_number(value)
    return "–" if n is None else f"{int(n):,}"


def fmt_percent(ratio: Any) -> str:
    n = to_number(ratio)
    return "–" if n is None else f"{n * 100:.1f}%"


def fmt_duration(seconds: Any) -> str:
    s = to_number(seconds)
    if s is None:
        return "–"
    if s < 60:
        return f"{round(s)}s"
    if s < 3600:
        return f"{int(s // 60)}m {round(s % 60)}s"
    return f"{int(s // 3600)}h {round((s % 3600) / 60)}m"


def _utc(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, str) and value:
        try:
            d = datetime.fromisoformat(value)  # Python 3.11+ accepts a trailing Z
        except ValueError:
            return None
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    return None


def fmt_datetime(value: Any) -> str:
    """Shown in UTC: the server doesn't know the viewer's time zone."""
    d = _utc(value)
    return "–" if d is None else d.strftime("%Y-%m-%d %H:%M UTC")


def fmt_ago(value: Any, now: datetime | None = None) -> str:
    d = _utc(value)
    if d is None:
        return "–"
    minutes = round(((now or datetime.now(UTC)) - d).total_seconds() / 60)
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes} min ago"
    hours = round(minutes / 60)
    if hours < 48:
        return f"{hours} h ago"
    return f"{round(hours / 24)} days ago"
