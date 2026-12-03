"""Small numerical and market helpers shared by all rule layers."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, ROUND_FLOOR
from typing import Any, Iterable


def to_float(value: Any, default: float | None = None) -> float | None:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def parse_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    raw = str(value or "").strip()[:10]
    if not raw:
        return None
    for fmt in ("%Y-%m-%d", "%Y%m%d"):
        try:
            candidate = raw.replace("/", "-") if "/" in raw else raw
            return datetime.strptime(candidate, fmt).date()
        except ValueError:
            continue
    return None


def sma(values: Iterable[float], period: int) -> float | None:
    seq = list(values)
    if period <= 0 or len(seq) < period:
        return None
    return sum(seq[-period:]) / period


def mean(values: Iterable[float]) -> float | None:
    seq = list(values)
    return sum(seq) / len(seq) if seq else None


def bias_pct(price: float, moving_average: float | None) -> float | None:
    if moving_average is None or moving_average <= 0:
        return None
    return (price / moving_average - 1.0) * 100.0


def pct_change(price: float, previous: float) -> float | None:
    if previous <= 0:
        return None
    return (price / previous - 1.0) * 100.0


def floor_lot(quantity: float, lot_size: int = 100) -> int:
    if quantity <= 0 or lot_size <= 0:
        return 0
    whole = Decimal(str(quantity)).quantize(Decimal("1"), rounding=ROUND_FLOOR)
    return (int(whole) // lot_size) * lot_size


def round_price(value: float | None) -> float | None:
    return round(value, 2) if value is not None else None


def inclusive_range(value: float | None, low: float, high: float) -> bool:
    return value is not None and low <= value <= high
