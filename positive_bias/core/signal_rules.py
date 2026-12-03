"""Universe and positive-bias signal rules."""

from __future__ import annotations

from typing import Any

from .models import Bar, Check, SignalResult, Stock
from .primitives import bias_pct, inclusive_range, mean, sma


ST_MARKERS = ("ST", "*ST", "PT", "退")


def is_st_name(name: str) -> bool:
    upper = str(name or "").upper()
    return any(marker in upper for marker in ST_MARKERS)


def is_special_board(stock: Stock, cfg: dict[str, Any]) -> bool:
    prefixes = tuple(
        str(prefix).lower()
        for prefix in cfg.get("universe", {}).get("excluded_board_prefixes", [])
    )
    return stock.exchange_code.lower().startswith(prefixes) if prefixes else False


def limit_threshold_pct(stock: Stock, name: str = "") -> float:
    """Daily limit threshold before the 0.2 percentage-point market tolerance."""
    code = stock.code6
    if is_st_name(name):
        return 5.0
    if stock.market == "bj":
        return 30.0
    if stock.market == "sh" and code.startswith(("688", "689")):
        return 20.0
    if stock.market == "sz" and code.startswith(("300", "301", "302")):
        return 20.0
    return 10.0


def amount_ratio(amounts: list[float], lookback: int = 5) -> float | None:
    """Today's amount / mean amount of the previous N completed sessions."""
    if len(amounts) <= lookback:
        return None
    base = mean(amounts[-lookback - 1 : -1])
    return amounts[-1] / base if base and base > 0 else None


def evaluate_signal(
    stock: Stock,
    bars: list[Bar],
    cfg: dict[str, Any],
) -> SignalResult:
    signal_cfg = cfg.get("signal", {})
    universe_cfg = cfg.get("universe", {})
    fast = int(signal_cfg.get("ma_fast", 20))
    slow = int(signal_cfg.get("ma_slow", 60))
    min_bars = max(int(universe_cfg.get("min_bars", 61)), slow + 1)
    checks: list[Check] = []
    metrics: dict[str, Any] = {}

    if not bars:
        return SignalResult(
            code=stock.code,
            name=stock.name,
            signal_date="",
            passed=False,
            checks=[Check("K线", False, reason="无K线数据")],
        )

    ordered = sorted(bars, key=lambda bar: bar.date)
    last = ordered[-1]
    metrics["bar_date"] = last.date
    metrics["open"] = last.open
    metrics["close"] = last.close
    metrics["amount_yi"] = round(last.amount / 1e8, 4)
    metrics["amount_source"] = last.amount_source

    checks.append(
        Check(
            "数据长度",
            len(ordered) >= min_bars,
            len(ordered),
            f">={min_bars}",
            "" if len(ordered) >= min_bars else f"K线仅{len(ordered)}根，不足{min_bars}根",
        )
    )
    if universe_cfg.get("exclude_st", True):
        st_ok = not is_st_name(stock.name)
        checks.append(Check("非ST/退市风险", st_ok, stock.name, "非ST", "" if st_ok else "ST/退市风险名称"))
    if universe_cfg.get("exclude_special_boards", True):
        board_ok = not is_special_board(stock, cfg)
        checks.append(
            Check(
                "板块范围",
                board_ok,
                stock.exchange_code,
                "排除特殊涨跌幅板块",
                "" if board_ok else "科创板/创业板/北交所等特殊涨跌幅标的已排除",
            )
        )

    closes = [bar.close for bar in ordered]
    amounts = [bar.amount for bar in ordered]
    ma_fast = sma(closes, fast)
    ma_slow = sma(closes, slow)
    d_fast = bias_pct(last.close, ma_fast)
    d_slow = bias_pct(last.close, ma_slow)
    metrics.update(
        {
            "ma20": round(ma_fast, 4) if ma_fast is not None else None,
            "ma60": round(ma_slow, 4) if ma_slow is not None else None,
            "ma20_bias_pct": round(d_fast, 4) if d_fast is not None else None,
            "ma60_bias_pct": round(d_slow, 4) if d_slow is not None else None,
        }
    )

    min_price = float(universe_cfg.get("min_price", 5.0))
    price_ok = last.close >= min_price
    checks.append(
        Check("股价下限", price_ok, last.close, f">={min_price:g}", "" if price_ok else f"收盘价低于{min_price:g}元")
    )

    avg_amount = mean(amounts[-20:])
    avg_amount_yi = (avg_amount or 0.0) / 1e8
    min_amount = float(universe_cfg.get("min_avg_amount_yi", 1.0))
    liquidity_ok = avg_amount_yi >= min_amount
    metrics["avg_amount_20d_yi"] = round(avg_amount_yi, 4)
    checks.append(
        Check(
            "20日日均成交额",
            liquidity_ok,
            round(avg_amount_yi, 4),
            f">={min_amount:g}亿",
            "" if liquidity_ok else f"20日日均成交额{avg_amount_yi:.2f}亿，低于{min_amount:g}亿",
        )
    )

    d20_min = float(signal_cfg.get("ma20_bias_min_pct", 8.0))
    d20_max = float(signal_cfg.get("ma20_bias_max_pct", 25.0))
    d60_min = float(signal_cfg.get("ma60_bias_min_pct", 5.0))
    d60_max = float(signal_cfg.get("ma60_bias_max_pct", 20.0))
    fast_signal = inclusive_range(d_fast, d20_min, d20_max)
    slow_signal = inclusive_range(d_slow, d60_min, d60_max)
    metrics["fast_bias_signal"] = fast_signal
    metrics["slow_bias_signal"] = slow_signal
    checks.append(
        Check(
            "正乖离信号",
            fast_signal or slow_signal,
            {
                "ma20_bias_pct": round(d_fast, 4) if d_fast is not None else None,
                "ma60_bias_pct": round(d_slow, 4) if d_slow is not None else None,
            },
            {
                "ma20": [d20_min, d20_max],
                "ma60": [d60_min, d60_max],
            },
            ""
            if fast_signal or slow_signal
            else f"乖离不在MA20[{d20_min:g},{d20_max:g}]或MA60[{d60_min:g},{d60_max:g}]区间",
        )
    )

    lookback = int(signal_cfg.get("volume_lookback", 5))
    ratio = amount_ratio(amounts, lookback)
    ratio_min = float(signal_cfg.get("volume_ratio_min", 1.3))
    ratio_ok = ratio is not None and ratio >= ratio_min
    metrics["amount_ratio"] = round(ratio, 4) if ratio is not None else None
    checks.append(
        Check(
            f"成交额量比(前{lookback}日)",
            ratio_ok,
            round(ratio, 4) if ratio is not None else None,
            f">={ratio_min:g}",
            ""
            if ratio_ok
            else (
                f"当日成交额为前{lookback}日均额的{ratio:.2f}倍，低于{ratio_min:g}"
                if ratio is not None
                else "成交额量比数据不足"
            ),
        )
    )

    if signal_cfg.get("require_trend", True):
        trend_ok = (
            ma_slow is not None
            and ma_fast is not None
            and last.close > ma_slow
            and ma_fast > ma_slow
        )
        checks.append(
            Check(
                "趋势确认",
                trend_ok,
                {"close": last.close, "ma20": ma_fast, "ma60": ma_slow},
                "close>MA60且MA20>MA60",
                "" if trend_ok else "收盘价或MA20未站上MA60，趋势确认失败",
            )
        )

    if signal_cfg.get("require_high_proximity", True):
        high_n = int(signal_cfg.get("high_lookback", 20))
        high_20 = max(bar.high for bar in ordered[-high_n:])
        high_ratio = last.close / high_20 if high_20 > 0 else 0.0
        high_min = float(signal_cfg.get("high_proximity_min", 0.95))
        high_ok = high_ratio >= high_min
        metrics["high_20d"] = round(high_20, 4)
        metrics["close_to_high_ratio"] = round(high_ratio, 4)
        checks.append(
            Check(
                f"近{high_n}日高位",
                high_ok,
                round(high_ratio, 4),
                f">={high_min:g}",
                "" if high_ok else f"收盘价仅为近{high_n}日高点的{high_ratio:.1%}，低于{high_min:.0%}",
            )
        )

    passed = all(check.passed for check in checks)
    return SignalResult(
        code=stock.code,
        name=stock.name,
        signal_date=last.date,
        passed=passed,
        checks=checks,
        metrics=metrics,
    )
