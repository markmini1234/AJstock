"""A-share session calendar.

Weekends are always closed. Weekday closures are the 2026 Shanghai Stock
Exchange holiday schedule (上证公告〔2025〕45号). Other years fall back to
weekends only; pass extra dates via config data.closed_dates when needed.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from .primitives import parse_date


# Weekday holidays. Weekends inside these ranges are already non-trading.
_CLOSED_WEEKDAYS_2026 = {
    "2026-01-01",
    "2026-01-02",
    "2026-02-16",
    "2026-02-17",
    "2026-02-18",
    "2026-02-19",
    "2026-02-20",
    "2026-02-23",
    "2026-04-06",
    "2026-05-01",
    "2026-05-04",
    "2026-05-05",
    "2026-06-19",
    "2026-09-25",
    "2026-10-01",
    "2026-10-02",
    "2026-10-05",
    "2026-10-06",
    "2026-10-07",
}


def _extra_closed(cfg: dict[str, Any] | None) -> set[str]:
    if not cfg:
        return set()
    raw = cfg.get("data", {}).get("closed_dates") or []
    return {str(item)[:10] for item in raw if str(item).strip()}


def is_trading_day(day: date, cfg: dict[str, Any] | None = None) -> bool:
    iso = day.isoformat()
    if day.weekday() >= 5 or iso in _CLOSED_WEEKDAYS_2026 or iso in _extra_closed(cfg):
        return False
    return True


def sessions_since(
    signal_day: date,
    today: date,
    cfg: dict[str, Any] | None = None,
) -> int | None:
    """Count trading sessions from the day after signal_day through today.

    Returns None when today is not a later trading session.
    """
    if today <= signal_day or not is_trading_day(today, cfg):
        return None
    count = 0
    day = signal_day
    while day < today:
        day += timedelta(days=1)
        if is_trading_day(day, cfg):
            count += 1
    return count


def session_is_allowed(
    signal_date: str,
    today: str,
    cfg: dict[str, Any] | None = None,
    *,
    max_pending_sessions: int = 1,
) -> bool:
    signal = parse_date(signal_date)
    current = parse_date(today)
    if signal is None or current is None:
        return False
    offset = sessions_since(signal, current, cfg)
    return offset is not None and 1 <= offset <= max(1, max_pending_sessions)
