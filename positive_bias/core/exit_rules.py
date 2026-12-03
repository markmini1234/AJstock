"""Exit rules for the positive-bias strategy."""

from __future__ import annotations

from typing import Any

from .models import Bar, Check, ExitDecision, Position
from .primitives import bias_pct, parse_date, sma, to_float


def held_trading_days(entry_date: str, bars: list[Bar], current_date: str) -> int:
    entry = parse_date(entry_date)
    current = parse_date(current_date)
    if entry is None or current is None or current <= entry:
        return 0
    return sum(
        1
        for bar in bars
        if (day := parse_date(bar.date)) is not None and entry < day <= current
    )


def _session_price(
    explicit: float | None,
    bar: Bar | None,
    today: str,
    field: str,
) -> float | None:
    if explicit is not None:
        value = to_float(explicit)
        return value if value is not None and value > 0 else None
    if bar is not None and bar.date == today:
        value = to_float(getattr(bar, field))
        return value if value is not None and value > 0 else None
    return None


def evaluate_exit(
    position: Position,
    bars: list[Bar],
    cfg: dict[str, Any],
    *,
    current_price: float | None = None,
    current_date: str | None = None,
    intraday_low: float | None = None,
    intraday_high: float | None = None,
    intraday_open: float | None = None,
) -> ExitDecision:
    ex = cfg.get("exit", {})
    ordered = sorted(bars, key=lambda bar: bar.date)
    if current_date:
        ordered = [bar for bar in ordered if bar.date <= current_date]
    if not ordered and current_price is None:
        return ExitDecision(False, "no_price", None)

    last = ordered[-1] if ordered else None
    today = current_date or (last.date if last else position.entry_date)
    price = to_float(current_price, last.close if last else None)
    if price is None or price <= 0:
        return ExitDecision(False, "no_price", None)
    # Only the current session's range can arm an intraday stop. A stored peak
    # from earlier sessions is what the trailing stop is allowed to use, so a
    # single daily bar cannot make a new high and stop itself out.
    low = _session_price(intraday_low, last, today, "low")
    high = _session_price(intraday_high, last, today, "high")
    open_price = _session_price(intraday_open, last, today, "open")
    stored_peak = max(position.peak_price, position.entry_price)
    updated_peak = max(stored_peak, high or 0.0, price)
    checks: list[Check] = []

    if today <= position.entry_date:
        checks.append(Check("T+1", False, today, f">{position.entry_date}", "买入当日不可卖"))
        return ExitDecision(
            False,
            "t1_block",
            price,
            checks,
            {
                "current_price": price,
                "entry_price": position.entry_price,
                "peak_price": stored_peak,
                "updated_peak": round(updated_peak, 4),
                "return_pct": round((price / position.entry_price - 1.0) * 100.0, 4),
            },
        )

    hard_stop_pct = float(ex.get("hard_stop_pct", 6.0))
    stop_price = round(position.entry_price * (1.0 - hard_stop_pct / 100.0), 4)
    stop_hit = price <= stop_price or (low is not None and low <= stop_price)
    checks.append(Check("硬止损", not stop_hit, low, f"> {stop_price:.2f}"))

    closes_through_today = [bar.close for bar in ordered if bar.date <= today]
    if not closes_through_today or ordered[-1].date != today:
        closes_through_today.append(price)
    trend_ma = int(ex.get("trend_ma", 20))
    ma_trend = sma(closes_through_today, trend_ma)
    trend_break = bool(ex.get("exit_below_ma", True)) and ma_trend is not None and price < ma_trend
    checks.append(
        Check(
            f"跌破MA{trend_ma}",
            not trend_break,
            price,
            f">={ma_trend:.2f}" if ma_trend is not None else None,
        )
    )

    current_bias = bias_pct(price, ma_trend)
    bias_floor = float(ex.get("bias_exit_below_pct", 3.0))
    bias_exit = current_bias is not None and current_bias < bias_floor
    checks.append(
        Check(
            "正乖离收缩",
            not bias_exit,
            round(current_bias, 4) if current_bias is not None else None,
            f">={bias_floor:g}",
            f"正乖离收缩至{current_bias:.2f}%，低于{bias_floor:g}%" if bias_exit else "",
        )
    )

    held_days = held_trading_days(position.entry_date, ordered, today)
    time_limit = int(ex.get("time_stop_days", 10))
    min_profit = float(ex.get("time_stop_min_profit_pct", 1.0))
    current_return = (price / position.entry_price - 1.0) * 100.0
    time_exit = held_days >= time_limit and current_return < min_profit
    checks.append(
        Check(
            "时间止损",
            not time_exit,
            {"held_days": held_days, "return_pct": round(current_return, 4)},
            {"days": time_limit, "min_profit_pct": min_profit},
            f"持仓{held_days}日，收益{current_return:.2f}%未达到{min_profit:g}%" if time_exit else "",
        )
    )

    activate_pct = float(ex.get("profit_activate_pct", 12.0))
    trailing_pct = float(ex.get("trailing_drawdown_pct", 5.0))
    peak_return = (stored_peak / position.entry_price - 1.0) * 100.0
    trailing_price = round(stored_peak * (1.0 - trailing_pct / 100.0), 4)
    trailing_active = peak_return >= activate_pct
    trailing_exit = trailing_active and (
        price <= trailing_price or (low is not None and low <= trailing_price)
    )
    checks.append(
        Check(
            "移动止盈",
            not trailing_exit,
            {
                "peak_price": round(stored_peak, 4),
                "trailing_price": trailing_price,
                "active": trailing_active,
            },
            f"峰值浮盈>={activate_pct:g}%后回撤{trailing_pct:g}%",
            f"浮盈自高点回撤达到{trailing_pct:g}%" if trailing_exit else "",
        )
    )

    metrics = {
        "current_price": round(price, 4),
        "entry_price": position.entry_price,
        "current_return_pct": round(current_return, 4),
        "peak_price": round(stored_peak, 4),
        "updated_peak": round(updated_peak, 4),
        "peak_return_pct": round(peak_return, 4),
        "ma_trend": round(ma_trend, 4) if ma_trend is not None else None,
        "current_bias_pct": round(current_bias, 4) if current_bias is not None else None,
        "held_trading_days": held_days,
        "stop_price": stop_price,
        "trailing_price": trailing_price,
    }

    if stop_hit:
        if open_price is not None and open_price <= stop_price:
            fill = open_price
        elif price <= stop_price:
            fill = price
        else:
            fill = stop_price
        return ExitDecision(True, "hard_stop", fill, checks, metrics)
    if trailing_exit:
        if open_price is not None and open_price <= trailing_price:
            fill = open_price
        else:
            fill = trailing_price
        return ExitDecision(True, "profit_trailing_stop", fill, checks, metrics)
    if trend_break:
        return ExitDecision(True, "close_below_ma20", price, checks, metrics)
    if bias_exit:
        return ExitDecision(True, "bias_below_3pct", price, checks, metrics)
    if time_exit:
        return ExitDecision(True, "time_stop", price, checks, metrics)
    return ExitDecision(False, "hold", price, checks, metrics)
