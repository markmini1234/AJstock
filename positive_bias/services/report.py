"""Standalone Markdown and HTML reports."""

from __future__ import annotations

import html
from typing import Any


def render_scan_markdown(result: dict[str, Any]) -> str:
    summary = result.get("summary", {})
    lines = [
        f"# 正乖离趋势延续扫描 · {result.get('generated_at', '')}",
        "",
        f"- 策略：`{result.get('strategy_name', '')}`",
        f"- 数据日：`{result.get('data_date') or '未知'}`",
        f"- Universe：{summary.get('universe', 0)} 只",
        f"- 有行情：{summary.get('quoted', 0)} 只",
        f"- 价格信号通过：{summary.get('signal_passed', 0)} 只",
        f"- 最终候选：{summary.get('candidates', 0)} 只",
        f"- 取数失败：{summary.get('errors', 0)} 只",
        "",
        "## 候选",
        "",
    ]
    items = result.get("candidates", [])
    if not items:
        lines.append("无候选。")
    else:
        lines.extend(
            [
                "| 代码 | 名称 | 收盘 | MA20乖离 | MA60乖离 | 成交额量比 | 20日均额(亿) | 买入上限 |",
                "|---|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for item in items:
            signal = item.get("signal", {})
            metrics = signal.get("metrics", {})
            lines.append(
                "| {code} | {name} | {close:.2f} | {d20:+.2f}% | {d60:+.2f}% | "
                "{ratio:.2f} | {liq:.2f} | {cap:.2f} |".format(
                    code=item.get("code", ""),
                    name=item.get("name", ""),
                    close=float(metrics.get("close") or 0),
                    d20=float(metrics.get("ma20_bias_pct") or 0),
                    d60=float(metrics.get("ma60_bias_pct") or 0),
                    ratio=float(metrics.get("amount_ratio") or 0),
                    liq=float(metrics.get("avg_amount_20d_yi") or 0),
                    cap=float(item.get("max_entry_price") or 0),
                )
            )
    warnings = result.get("warnings", [])
    if warnings:
        lines.extend(["", "## 数据告警", ""])
        lines.extend(f"- {warning}" for warning in warnings)
    return "\n".join(lines) + "\n"


def render_scan_html(result: dict[str, Any]) -> str:
    summary = result.get("summary", {})
    cards = [
        ("Universe", summary.get("universe", 0)),
        ("有行情", summary.get("quoted", 0)),
        ("信号通过", summary.get("signal_passed", 0)),
        ("最终候选", summary.get("candidates", 0)),
    ]
    card_html = "".join(
        f'<div class="card"><span>{html.escape(str(label))}</span><strong>{value}</strong></div>'
        for label, value in cards
    )
    rows = []
    for item in result.get("candidates", []):
        signal = item.get("signal", {})
        metrics = signal.get("metrics", {})
        rows.append(
            "<tr>"
            f"<td>{html.escape(str(item.get('code', '')))}</td>"
            f"<td>{html.escape(str(item.get('name', '')))}</td>"
            f"<td>{float(metrics.get('close') or 0):.2f}</td>"
            f"<td>{float(metrics.get('ma20_bias_pct') or 0):+.2f}%</td>"
            f"<td>{float(metrics.get('ma60_bias_pct') or 0):+.2f}%</td>"
            f"<td>{float(metrics.get('amount_ratio') or 0):.2f}</td>"
            f"<td>{float(metrics.get('avg_amount_20d_yi') or 0):.2f}</td>"
            f"<td>{float(item.get('max_entry_price') or 0):.2f}</td>"
            "</tr>"
        )
    warnings = "".join(
        f"<li>{html.escape(str(item))}</li>" for item in result.get("warnings", [])
    )
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>正乖离扫描</title>
<style>
:root{{--ink:#171717;--muted:#6b7280;--line:#e7e5e4;--accent:#dc2626;--paper:#fffdf8}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--paper);color:var(--ink);font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}}
main{{max-width:1180px;margin:0 auto;padding:40px 24px 64px}}header{{border-bottom:2px solid var(--ink);padding-bottom:22px;margin-bottom:24px}}
h1{{font-size:clamp(28px,5vw,52px);line-height:1;margin:0 0 12px;letter-spacing:-.04em}}p{{color:var(--muted)}}
.cards{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:24px 0}}.card{{background:#fff;border:1px solid var(--line);padding:18px;border-radius:12px}}
.card span{{display:block;color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.08em}}.card strong{{font-size:32px}}
.table-wrap{{overflow:auto;background:#fff;border:1px solid var(--line);border-radius:12px}}table{{width:100%;border-collapse:collapse;min-width:850px}}
th,td{{padding:12px 14px;text-align:right;border-bottom:1px solid var(--line)}}th:first-child,td:first-child,th:nth-child(2),td:nth-child(2){{text-align:left}}
th{{font-size:12px;color:var(--muted);letter-spacing:.05em}}td:nth-child(5){{color:var(--accent)}}tr:last-child td{{border-bottom:0}}
.notice{{margin-top:24px;padding:16px;border-left:4px solid var(--accent);background:#fff1f0}}@media(max-width:700px){{.cards{{grid-template-columns:repeat(2,1fr)}}}}
</style></head><body><main>
<header><h1>正乖离趋势延续</h1><p>{html.escape(result.get('strategy_name', ''))} · 数据日 {html.escape(str(result.get('data_date') or '未知'))}</p></header>
<section class="cards">{card_html}</section>
<div class="table-wrap"><table><thead><tr><th>代码</th><th>名称</th><th>收盘</th><th>MA20乖离</th><th>MA60乖离</th><th>成交额量比</th><th>20日均额(亿)</th><th>买入上限</th></tr></thead>
<tbody>{''.join(rows) or '<tr><td colspan="8">无候选</td></tr>'}</tbody></table></div>
<section class="notice"><strong>执行边界</strong><p>扫描只生成下一交易日限价买入计划，不直接下单。成交额来源以候选快照为准。</p></section>
{f'<h2>数据告警</h2><ul>{warnings}</ul>' if warnings else ''}
</main></body></html>"""


def render_backtest_markdown(result: dict[str, Any]) -> str:
    metrics = result.get("metrics", {})
    lines = [
        "# 正乖离策略回测",
        "",
        f"- 区间：{result.get('start', '')} → {result.get('end', '')}",
        f"- 股票数：{result.get('stock_count', 0)}",
        f"- 交易数：{metrics.get('trades', 0)}",
        f"- 总收益：{metrics.get('total_return_pct', 0):+.2f}%",
        f"- 胜率：{metrics.get('win_rate_pct', 0):.2f}%",
        f"- 平均单笔净收益：{metrics.get('avg_trade_return_pct', 0):+.2f}%",
        f"- 盈亏比：{metrics.get('profit_factor', 0):.2f}",
        f"- 最大回撤：{metrics.get('max_drawdown_pct', 0):.2f}%",
        "",
        "## 限制",
        "",
        "- 次日只在开盘价不高于信号收盘价 +2% 时成交；没有历史 30 分钟线，无法模拟盘中回落。",
        "- 事件过滤需要历史事件库；当前回测聚焦价格信号和完整出场链。",
        "- 使用前复权日 K；成交额来自数据源字段。",
    ]
    reasons = metrics.get("exit_reasons", {})
    if reasons:
        lines.extend(["", "## 出场分布", "", "| 原因 | 次数 |", "|---|---:|"])
        lines.extend(f"| {reason} | {count} |" for reason, count in sorted(reasons.items()))
    return "\n".join(lines) + "\n"
