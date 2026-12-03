"""Event and tradability vetoes applied after the price signal passes."""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Iterable

from .models import Bar, Check, EventSnapshot, FilterResult, Stock
from .primitives import parse_date, pct_change
from .signal_rules import limit_threshold_pct


FINANCIAL_KEYWORDS = (
    "年度报告",
    "半年度报告",
    "季度报告",
    "一季度报告",
    "三季度报告",
    "业绩预告",
    "业绩快报",
)


def _date_hit(
    signal_date: str,
    event_dates: Iterable[str],
    before: int,
    after: int,
) -> tuple[str, str] | None:
    signal_day = parse_date(signal_date)
    if signal_day is None:
        return None
    for raw in event_dates:
        event_day = parse_date(raw)
        if event_day is None:
            continue
        if event_day - timedelta(days=before) <= signal_day <= event_day + timedelta(days=after):
            return event_day.isoformat(), raw
    return None


def _bar_pct(bar: Bar, previous_close: float | None) -> float | None:
    if bar.pct_change is not None:
        return bar.pct_change
    if previous_close is None:
        return None
    return pct_change(bar.close, previous_close)


def evaluate_filters(
    stock: Stock,
    bars: list[Bar],
    events: EventSnapshot,
    cfg: dict[str, Any],
    concept_limit_up_count: int | None = None,
) -> FilterResult:
    fcfg = cfg.get("filter", {})
    checks: list[Check] = []
    ordered = sorted(bars, key=lambda bar: bar.date)
    if not ordered:
        return FilterResult(stock.code, False, [Check("过滤数据", False, reason="无K线")])
    signal_date = ordered[-1].date
    fail_closed = bool(fcfg.get("fail_closed_on_unknown_events", False))

    financial_status = events.financial_status
    if financial_status == "off":
        checks.append(Check("财报披露窗口", True, status="off"))
    elif financial_status == "ok":
        before = int(fcfg.get("financial_blackout_days_before", 5))
        after = int(fcfg.get("financial_blackout_days_after", 1))
        hit = _date_hit(signal_date, events.financial_dates, before, after)
        checks.append(
            Check(
                "财报披露窗口",
                hit is None,
                hit[0] if hit else None,
                f"公告日前{before}日至后{after}日",
                f"处于财报公告窗口，事件日{hit[0]}" if hit else "",
            )
        )
    else:
        checks.append(
            Check(
                "财报披露窗口",
                not fail_closed,
                None,
                "无法确认时不放行" if fail_closed else "无法确认时放行并告警",
                "财报事件状态未知" + (f"：{events.error}" if events.error else ""),
                status="unknown",
            )
        )

    ex_status = events.ex_dividend_status
    ex_window = int(fcfg.get("ex_dividend_window_days", 2))
    if ex_status == "off":
        checks.append(Check("除权除息窗口", True, status="off"))
    elif ex_status == "ok":
        hit = _date_hit(signal_date, events.ex_dividend_dates, ex_window, ex_window)
        checks.append(
            Check(
                "除权除息窗口",
                hit is None,
                hit[0] if hit else None,
                f"除权日前後{ex_window}日",
                f"处于除权除息窗口，事件日{hit[0]}" if hit else "",
            )
        )
    else:
        checks.append(
            Check(
                "除权除息窗口",
                not fail_closed,
                None,
                "无法确认时不放行" if fail_closed else "无法确认时放行并告警",
                "除权除息状态未知" + (f"：{events.error}" if events.error else ""),
                status="unknown",
            )
        )

    risk_status = events.risk_status
    if risk_status == "off":
        checks.append(Check("退市/重大风险公告", True, status="off"))
    elif risk_status == "ok":
        risk_lookback = int(fcfg.get("risk_announcement_lookback_days", 365))
        signal_day = parse_date(signal_date)
        risk_hits = []
        exceptions = ("撤销退市风险警示", "不触及退市", "不存在退市")
        for event in events.risk_events:
            title = str(event.get("title", ""))
            event_day = parse_date(event.get("date"))
            if title and any(marker in title for marker in exceptions):
                continue
            if (
                title
                and event_day is not None
                and signal_day is not None
                and 0 <= (signal_day - event_day).days <= risk_lookback
            ):
                risk_hits.append(event)
        checks.append(
            Check(
                "退市/重大风险公告",
                not risk_hits,
                risk_hits[:3],
                f"近{risk_lookback}日无重大风险公告",
                f"存在重大风险公告：{risk_hits[0].get('title', '')}" if risk_hits else "",
            )
        )
    else:
        checks.append(
            Check(
                "退市/重大风险公告",
                not fail_closed,
                None,
                "无法确认时不放行" if fail_closed else "无法确认时放行并告警",
                "重大风险公告状态未知" + (f"：{events.error}" if events.error else ""),
                status="unknown",
            )
        )

    tolerance = float(fcfg.get("limit_up_tolerance_pct", 0.2))
    limit_up_threshold = limit_threshold_pct(stock, stock.name) - tolerance
    if fcfg.get("block_limit_up_same_or_prev_day", True):
        relevant = ordered[-2:]
        limit_up_hits = []
        for index, bar in enumerate(relevant):
            absolute_index = len(ordered) - len(relevant) + index
            previous_close = ordered[absolute_index - 1].close if absolute_index > 0 else None
            change = _bar_pct(bar, previous_close)
            if change is not None and change >= limit_up_threshold:
                limit_up_hits.append({"date": bar.date, "pct_change": round(change, 4)})
        checks.append(
            Check(
                "当日/前一日未涨停",
                not limit_up_hits,
                limit_up_hits,
                f"涨幅<{limit_up_threshold:.1f}%",
                f"当日或前一日涨停：{limit_up_hits[0]['date']}" if limit_up_hits else "",
            )
        )

    down_lookback = int(fcfg.get("limit_down_lookback_days", 10))
    down_tolerance = float(fcfg.get("limit_down_tolerance_pct", 0.2))
    limit_down_threshold = -(limit_threshold_pct(stock, stock.name) - down_tolerance)
    recent = ordered[-down_lookback:]
    down_hits = []
    for relative_index, bar in enumerate(recent):
        absolute_index = len(ordered) - len(recent) + relative_index
        previous_close = ordered[absolute_index - 1].close if absolute_index > 0 else None
        change = _bar_pct(bar, previous_close)
        if change is not None and change <= limit_down_threshold:
            down_hits.append({"date": bar.date, "pct_change": round(change, 4)})
    checks.append(
        Check(
            f"近{down_lookback}日无跌停",
            not down_hits,
            down_hits,
            f"跌幅>{limit_down_threshold:.1f}%",
            f"近{down_lookback}日出现跌停：{down_hits[0]['date']}" if down_hits else "",
        )
    )

    if fcfg.get("concept_overheat_enabled", False):
        threshold = int(fcfg.get("concept_limit_up_veto_count", 3))
        concept_fail_closed = bool(fcfg.get("fail_closed_on_unknown_concept", False))
        if concept_limit_up_count is None:
            checks.append(
                Check(
                    "概念板块过热",
                    not concept_fail_closed,
                    None,
                    f"同概念涨停<{threshold}只",
                    "概念热度数据未知" + ("，按严格模式否决" if concept_fail_closed else ""),
                    status="unknown",
                )
            )
        else:
            concept_ok = concept_limit_up_count < threshold
            checks.append(
                Check(
                    "概念板块过热",
                    concept_ok,
                    concept_limit_up_count,
                    f"<{threshold}",
                    f"同概念已有{concept_limit_up_count}只涨停，疑似当日透支" if not concept_ok else "",
                )
            )

    return FilterResult(stock.code, all(check.passed for check in checks), checks)
