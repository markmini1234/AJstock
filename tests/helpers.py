from __future__ import annotations

from datetime import date, timedelta

from positive_bias.core.models import Bar


def make_bars(
    closes: list[float],
    *,
    amounts: list[float] | None = None,
    start: date = date(2026, 1, 1),
    high_pad: float = 0.0,
    open_price: float | None = None,
    opens: list[float] | None = None,
) -> list[Bar]:
    amounts = amounts or [150_000_000.0] * len(closes)
    bars = []
    previous = closes[0]
    for index, close in enumerate(closes):
        pct = (close / previous - 1.0) * 100.0 if index else 0.0
        bars.append(
            Bar(
                date=(start + timedelta(days=index)).isoformat(),
                open=(
                    opens[index]
                    if opens is not None
                    else open_price
                    if open_price is not None and index == len(closes) - 1
                    else close
                ),
                high=close + high_pad,
                low=min(close, previous),
                close=close,
                volume=1_000_000.0,
                amount=amounts[index],
                pct_change=pct,
                amount_source="reported",
            )
        )
        previous = close
    return bars


def breakout_bars() -> list[Bar]:
    closes = [10.0] * 60 + [10.9]
    amounts = [150_000_000.0] * 60 + [300_000_000.0]
    return make_bars(closes, amounts=amounts)
