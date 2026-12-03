"""Portfolio-level daily backtest for the positive-bias system.

Entry model is deliberately conservative: a signal discovered at close can only
fill at the next available bar's open when that open is no higher than the
signal-close chase cap. Historical 30-minute bars are not assumed.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from positive_bias.core.exit_rules import evaluate_exit
from positive_bias.core.filter_rules import evaluate_filters
from positive_bias.core.models import Bar, EventSnapshot, Position, Stock
from positive_bias.core.primitives import floor_lot
from positive_bias.core.signal_rules import evaluate_signal


EVENT_FILTER_OFF = EventSnapshot(
    code="",
    financial_status="off",
    ex_dividend_status="off",
    risk_status="off",
    source="backtest_price_rules_only",
)


def _commission(notional: float, fee_bps: float) -> float:
    return max(5.0, notional * fee_bps / 10000.0) if notional > 0 else 0.0


def _sell_cost(notional: float, fee_bps: float, stamp_tax_bps: float) -> float:
    return _commission(notional, fee_bps) + notional * stamp_tax_bps / 10000.0


def _max_drawdown(equity_points: list[tuple[str, float]]) -> float:
    peak = 0.0
    worst = 0.0
    for _, value in equity_points:
        peak = max(peak, value)
        if peak > 0:
            worst = max(worst, (peak - value) / peak * 100.0)
    return worst


def _precompute_signals(
    stock: Stock,
    bars: list[Bar],
    cfg: dict[str, Any],
    start: str | None,
    end: str | None,
) -> list[dict[str, Any]]:
    min_bars = max(
        int(cfg.get("universe", {}).get("min_bars", 61)),
        int(cfg.get("signal", {}).get("ma_slow", 60)) + 1,
    )
    output = []
    for index in range(min_bars - 1, len(bars) - 1):
        signal_bar = bars[index]
        if start and signal_bar.date < start:
            continue
        if end and signal_bar.date > end:
            continue
        window = bars[: index + 1]
        signal = evaluate_signal(stock, window, cfg)
        if not signal.passed:
            continue
        filter_result = evaluate_filters(stock, window, EVENT_FILTER_OFF, cfg)
        if not filter_result.passed:
            continue
        next_bar = bars[index + 1]
        output.append(
            {
                "stock": stock,
                "signal": signal,
                "signal_index": index,
                "entry_index": index + 1,
                "signal_date": signal_bar.date,
                "entry_date": next_bar.date,
                "signal_close": signal_bar.close,
                "cap": round(signal_bar.close * (1 + float(cfg.get("entry", {}).get("max_chase_pct", 2.0)) / 100.0), 4),
                "entry_bias_pct": float(signal.metrics.get("ma20_bias_pct") or 0.0),
            }
        )
    return output


def prepare_backtest(
    cfg: dict[str, Any],
    stocks: list[Stock],
    bars_by_code: dict[str, list[Bar]],
    *,
    start: str | None = None,
    end: str | None = None,
    max_workers: int = 1,
) -> dict[str, Any]:
    normalized = {
        Stock(code=code).code6: sorted(bars, key=lambda bar: bar.date)
        for code, bars in bars_by_code.items()
    }
    candidates: list[dict[str, Any]] = []

    def work(stock: Stock) -> list[dict[str, Any]]:
        return _precompute_signals(stock, normalized.get(stock.code6, []), cfg, start, end)

    if max_workers <= 1 or len(stocks) <= 1:
        for stock in stocks:
            candidates.extend(work(stock))
    else:
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(work, stock) for stock in stocks]
            for future in as_completed(futures):
                candidates.extend(future.result())
    return {"bars": normalized, "candidates": candidates}


def simulate(
    cfg: dict[str, Any],
    stocks: list[Stock],
    bars_by_code: dict[str, list[Bar]],
    *,
    start: str | None = None,
    end: str | None = None,
    prepared: dict[str, Any] | None = None,
    max_workers: int = 1,
) -> dict[str, Any]:
    model = prepared or prepare_backtest(
        cfg,
        stocks,
        bars_by_code,
        start=start,
        end=end,
        max_workers=max_workers,
    )
    bars_by_code6: dict[str, list[Bar]] = model["bars"]
    candidates: list[dict[str, Any]] = model["candidates"]
    stock_by_code = {stock.code6: stock for stock in stocks}
    index_by_code = {
        code: {bar.date: index for index, bar in enumerate(bars)}
        for code, bars in bars_by_code6.items()
    }
    all_dates = sorted(
        {
            bar.date
            for bars in bars_by_code6.values()
            for bar in bars
            if (not start or bar.date >= start) and (not end or bar.date <= end)
        }
    )
    if not all_dates:
        return _summarize(cfg, [], [], [], start or "", end or "", len(stocks))

    entry_cfg = cfg.get("entry", {})
    bt_cfg = cfg.get("backtest", {})
    initial_cash = float(bt_cfg.get("initial_cash", 1_000_000.0))
    fee_bps = float(bt_cfg.get("fee_bps", 3.0))
    slippage = float(bt_cfg.get("slippage_bps", 5.0)) / 10000.0
    stamp_tax_bps = float(bt_cfg.get("stamp_tax_bps", 5.0))
    position_pct = float(entry_cfg.get("position_pct", 0.075))
    max_positions = int(entry_cfg.get("max_positions", 10))
    max_gross = float(entry_cfg.get("max_gross_exposure", 0.8))
    lot_size = int(entry_cfg.get("lot_size", 100))

    signals_by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for candidate in candidates:
        signals_by_date[candidate["entry_date"]].append(candidate)
    for values in signals_by_date.values():
        values.sort(
            key=lambda item: (
                float(item["signal"].metrics.get("ma20_bias_pct") or -999),
                float(item["signal"].metrics.get("amount_ratio") or 0),
            ),
            reverse=True,
        )

    cash = initial_cash
    positions: dict[str, dict[str, Any]] = {}
    trades: list[dict[str, Any]] = []
    daily_equity: list[tuple[str, float]] = []
    last_close: dict[str, float] = {}

    def current_bar(code: str, day: str) -> Bar | None:
        index = index_by_code.get(code, {}).get(day)
        if index is None:
            return None
        return bars_by_code6[code][index]

    def equity_at(day: str, use_open: bool = False) -> float:
        market_value = 0.0
        for code, position in positions.items():
            bar = current_bar(code, day)
            if bar is not None:
                price = bar.open if use_open else bar.close
            else:
                price = last_close.get(code, position["entry_price"])
            market_value += position["quantity"] * price
        return cash + market_value

    def close_position(
        code: str,
        day: str,
        price: float,
        reason: str,
        *,
        signal_date: str | None = None,
    ) -> None:
        nonlocal cash
        position = positions.pop(code)
        notional = price * position["quantity"]
        cost = _sell_cost(notional, fee_bps, stamp_tax_bps)
        cash += notional - cost
        net_pnl = notional - cost - position["cost_basis"]
        entry_notional = position["entry_price"] * position["quantity"]
        trades.append(
            {
                "code": code,
                "name": stock_by_code.get(code, Stock(code)).name,
                "signal_date": signal_date or position.get("signal_date"),
                "entry_date": position["entry_date"],
                "exit_date": day,
                "entry_price": round(position["entry_price"], 4),
                "exit_price": round(price, 4),
                "quantity": position["quantity"],
                "holding_bars": position["holding_bars"],
                "reason": reason,
                "net_pnl": round(net_pnl, 2),
                "net_return_pct": round(net_pnl / entry_notional * 100.0, 4) if entry_notional else 0.0,
                "entry_bias_pct": position["entry_bias_pct"],
            }
        )

    for day in all_dates:
        # 1. Exit existing positions. T+1 is guaranteed because entries are queued
        # for the next available bar.
        for code in list(positions):
            position = positions[code]
            bar = current_bar(code, day)
            if bar is None:
                continue
            bar_index = index_by_code[code][day]
            position["holding_bars"] = bar_index - position["entry_index"]
            if bar.date <= position["entry_date"]:
                position["peak_price"] = max(position["peak_price"], bar.high)
                continue

            history = bars_by_code6[code][: bar_index + 1]
            decision = evaluate_exit(
                Position(
                    code=code,
                    entry_date=position["entry_date"],
                    entry_price=position["entry_price"],
                    quantity=int(position["quantity"]),
                    peak_price=float(position["peak_price"]),
                    entry_bias_pct=float(position.get("entry_bias_pct") or 0.0),
                ),
                history,
                cfg,
                current_price=bar.close,
                current_date=day,
                intraday_low=bar.low,
                intraday_high=bar.high,
                intraday_open=bar.open,
            )
            if decision.sell and decision.price is not None:
                close_position(
                    code,
                    day,
                    decision.price * (1.0 - slippage),
                    decision.reason,
                )
                continue
            position["peak_price"] = float(
                decision.metrics.get("updated_peak") or position["peak_price"]
            )
            last_close[code] = bar.close

        # 2. Fill signals whose next session is today.
        for candidate in signals_by_date.get(day, []):
            code = candidate["stock"].code6
            if code in positions or len(positions) >= max_positions:
                continue
            bar = current_bar(code, day)
            if bar is None or bar.date != candidate["entry_date"]:
                continue
            fill_price = bar.open * (1.0 + slippage)
            if fill_price > candidate["cap"]:
                continue
            equity = equity_at(day, use_open=True)
            current_market_value = equity - cash
            current_gross = current_market_value / equity if equity > 0 else 1.0
            if current_gross + position_pct > max_gross + 1e-9:
                continue
            budget = min(equity * position_pct, cash)
            quantity = floor_lot(budget / fill_price, lot_size)
            if quantity <= 0:
                continue
            notional = quantity * fill_price
            fee = _commission(notional, fee_bps)
            if notional + fee > cash:
                continue
            cash -= notional + fee
            positions[code] = {
                "entry_date": day,
                "entry_index": index_by_code[code][day],
                "entry_price": fill_price,
                "quantity": quantity,
                "cost_basis": notional + fee,
                "peak_price": max(fill_price, bar.high),
                "holding_bars": 0,
                "entry_bias_pct": candidate["entry_bias_pct"],
                "signal_date": candidate["signal_date"],
            }
            last_close[code] = bar.close

        # 3. Signals are generated after today's close.
        for code, position in positions.items():
            bar = current_bar(code, day)
            if bar is not None:
                last_close[code] = bar.close
        daily_equity.append((day, equity_at(day)))

    final_day = all_dates[-1]
    for code in list(positions):
        position = positions[code]
        price = last_close.get(code, position["entry_price"])
        close_position(code, final_day, price * (1.0 - slippage), "end_of_test")
    daily_equity[-1] = (final_day, cash)
    return _summarize(
        cfg,
        trades,
        daily_equity,
        candidates,
        all_dates[0],
        all_dates[-1],
        len(stocks),
    )


def _summarize(
    cfg: dict[str, Any],
    trades: list[dict[str, Any]],
    equity: list[tuple[str, float]],
    signals: list[dict[str, Any]],
    start: str,
    end: str,
    stock_count: int,
) -> dict[str, Any]:
    initial = float(cfg.get("backtest", {}).get("initial_cash", 1_000_000.0))
    final = equity[-1][1] if equity else initial
    wins = [trade for trade in trades if trade["net_pnl"] > 0]
    losses = [trade for trade in trades if trade["net_pnl"] < 0]
    gross_profit = sum(trade["net_pnl"] for trade in wins)
    gross_loss = abs(sum(trade["net_pnl"] for trade in losses))
    reasons = Counter(trade["reason"] for trade in trades)
    metrics = {
        "initial_cash": round(initial, 2),
        "final_equity": round(final, 2),
        "net_profit": round(final - initial, 2),
        "total_return_pct": round((final / initial - 1.0) * 100.0, 4) if initial > 0 else 0.0,
        "trades": len(trades),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": round(len(wins) / len(trades) * 100.0, 4) if trades else 0.0,
        "avg_trade_return_pct": round(
            sum(trade["net_return_pct"] for trade in trades) / len(trades), 4
        )
        if trades
        else 0.0,
        "avg_win_pct": round(sum(trade["net_return_pct"] for trade in wins) / len(wins), 4)
        if wins
        else 0.0,
        "avg_loss_pct": round(sum(trade["net_return_pct"] for trade in losses) / len(losses), 4)
        if losses
        else 0.0,
        "profit_factor": round(gross_profit / gross_loss, 4) if gross_loss > 0 else None,
        "max_drawdown_pct": round(_max_drawdown(equity), 4),
        "avg_holding_days": round(
            sum(trade["holding_bars"] for trade in trades) / len(trades), 2
        )
        if trades
        else 0.0,
        "signals": len(signals),
        "exit_reasons": dict(sorted(reasons.items())),
    }
    return {
        "strategy_name": cfg.get("strategy_name"),
        "schema_version": cfg.get("schema_version"),
        "start": start,
        "end": end,
        "stock_count": stock_count,
        "entry_mode": "next_open_cap",
        "event_filter": "disabled_historical_event_db_not_supplied",
        "metrics": metrics,
        "trades": trades,
        "equity_curve": [
            {"date": day, "equity": round(value, 2)} for day, value in equity
        ],
    }


def load_backtest_bars(
    provider,
    stocks: list[Stock],
    cfg: dict[str, Any],
    *,
    max_workers: int = 8,
) -> tuple[dict[str, list[Bar]], list[dict[str, str]]]:
    limit = int(cfg.get("data", {}).get("kline_count", 90))
    bars: dict[str, list[Bar]] = {}
    errors: list[dict[str, str]] = []

    def work(stock: Stock) -> tuple[str, list[Bar]]:
        return stock.code, provider.fetch_bars(stock, limit)

    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as executor:
        futures = {executor.submit(work, stock): stock for stock in stocks}
        for future in as_completed(futures):
            stock = futures[future]
            try:
                code, stock_bars = future.result()
                bars[code] = stock_bars
            except Exception as exc:  # noqa: BLE001
                errors.append({"code": stock.code, "error": f"{type(exc).__name__}: {exc}"})
    return bars, errors
