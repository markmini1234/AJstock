"""Command-line entrypoint for scanning, planning, backtesting and exit checks."""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import webbrowser
from typing import Any

from positive_bias.core.models import Bar, Position, Stock
from positive_bias.data.universe import load_universe
from positive_bias.services.backtest import load_backtest_bars, simulate
from positive_bias.services.config import load_config, resolve_path, with_runtime_overrides
from positive_bias.services.monitor import check_position_exit
from positive_bias.services.panel import render_panel
from positive_bias.services.panel_data import build_panel_data
from positive_bias.services.paper import account_equity, load_account
from positive_bias.services.planner import plan_buys
from positive_bias.services.llm_evaluation import evaluate_llm_vetoes
from positive_bias.services.report import (
    render_backtest_markdown,
    render_scan_html,
    render_scan_markdown,
)
from positive_bias.services.scanner import build_market_provider, run_scan
from positive_bias.services.storage import (
    data_dir,
    read_json_artifact,
    write_json_artifact,
)


def _load_bars_json(path: str) -> tuple[list[Stock], dict[str, list[Bar]]]:
    with open(path, "r", encoding="utf-8") as handle:
        raw = json.load(handle)
    mapping = raw.get("bars", raw) if isinstance(raw, dict) else {}
    if not isinstance(mapping, dict):
        raise ValueError("bars JSON must map code -> list[bar]")
    stocks: list[Stock] = []
    bars: dict[str, list[Bar]] = {}
    for code, rows in mapping.items():
        stock = Stock(code=str(code))
        stocks.append(stock)
        bars[str(code)] = [Bar.from_dict(row) for row in rows]
    return stocks, bars


def _cmd_scan(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    cfg = with_runtime_overrides(
        cfg,
        max_workers=args.workers,
        cache_hours=args.cache_hours,
        fail_closed_events=True if args.fail_closed_events else None,
    )
    result = run_scan(
        cfg,
        universe_path=args.universe,
        limit=args.limit,
        force_stale=args.force_stale,
        progress=lambda message: print(message, file=sys.stderr, flush=True),
    )
    md_path = os.path.join(data_dir(cfg), "scan_latest.md")
    html_path = os.path.join(data_dir(cfg), "scan_latest.html")
    with open(md_path, "w", encoding="utf-8") as handle:
        handle.write(render_scan_markdown(result))
    with open(html_path, "w", encoding="utf-8") as handle:
        handle.write(render_scan_html(result))
    summary = result["summary"]
    print(
        f"数据日 {result.get('data_date') or '未知'} | universe {summary['universe']} | "
        f"有行情 {summary['quoted']} | 信号 {summary['signal_passed']} | "
        f"候选 {summary['candidates']} | 错误 {summary['errors']}"
    )
    for item in result["candidates"]:
        metrics = item["signal"]["metrics"]
        print(
            f"{item['code']:<10} {item['name']:<10} "
            f"close={float(metrics.get('close') or 0):7.2f} "
            f"d20={float(metrics.get('ma20_bias_pct') or 0):+6.2f}% "
            f"d60={float(metrics.get('ma60_bias_pct') or 0):+6.2f}% "
            f"ratio={float(metrics.get('amount_ratio') or 0):5.2f} "
            f"cap={float(item.get('max_entry_price') or 0):7.2f}"
        )
    print(f"JSON: {os.path.join(data_dir(cfg), 'scan_latest.json')}")
    print(f"Markdown: {md_path}")
    print(f"HTML: {html_path}")
    return 0


def _cmd_plan(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    pending = read_json_artifact(cfg, "pending_buys.json")
    if not pending:
        raise RuntimeError("pending_buys.json 不存在，请先运行 scan")
    positions: list[dict[str, Any]] = []
    equity = None
    if args.positions:
        with open(args.positions, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
        positions = raw.get("positions", raw) if isinstance(raw, dict) else raw
        if not isinstance(positions, list):
            raise ValueError("positions file must contain a list")
    elif os.path.exists(os.path.join(data_dir(cfg), "paper_account.json")):
        account = load_account(cfg)
        positions = [
            dict(value, code=code)
            for code, value in (account.get("positions") or {}).items()
            if isinstance(value, dict)
        ]
        equity = account_equity(account)
    if args.capital is not None:
        capital = args.capital
    elif equity is not None and equity > 0:
        capital = equity
    else:
        capital = float(cfg.get("paper", {}).get("initial_cash", 1_000_000))
    result = plan_buys(pending, cfg, capital=capital, existing_positions=positions)
    path = write_json_artifact(cfg, "buy_plan_latest.json", result)
    print(
        f"生成 {len(result['plans'])} 笔计划 | 跳过 {len(result['skipped'])} | "
        f"计划后仓位 {result['ending_gross_exposure_pct']:.1%}"
    )
    for plan in result["plans"]:
        print(
            f"{plan['code']} {plan['name']} qty={plan['quantity']} "
            f"limit<= {plan['max_entry_price']:.2f} window={plan['buy_window_minutes']}m"
        )
    print(f"计划文件: {path}")
    print("execution.enabled=false；本命令只生成 paper 计划。")
    return 0


def _cmd_exit(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    stock = Stock(code=args.code)
    provider = build_market_provider(cfg)
    bars = provider.fetch_bars(stock, int(cfg.get("data", {}).get("kline_count", 90)))
    position = Position(
        code=args.code,
        entry_date=args.entry_date,
        entry_price=args.entry_price,
        quantity=args.quantity,
        peak_price=args.peak_price or args.entry_price,
    )
    result = check_position_exit(
        position,
        bars,
        cfg,
        current_price=args.current_price,
        current_date=args.current_date,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not result["sell"] else 2


def _cmd_backtest(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    if args.bars_json:
        stocks, bars = _load_bars_json(args.bars_json)
        errors = []
    else:
        resolved_universe = resolve_path(
            args.universe
            or cfg.get("universe", {}).get("path", "data/universe_hs.json")
        )
        all_stocks = load_universe(resolved_universe or "", cfg)
        if args.sample and 0 < args.sample < len(all_stocks):
            random.seed(args.seed)
            stocks = sorted(random.sample(all_stocks, args.sample), key=lambda s: s.code)
        else:
            stocks = all_stocks
        history_limit = int(cfg.get("backtest", {}).get("kline_count", 800))
        cfg["data"]["kline_count"] = history_limit
        provider = build_market_provider(cfg)
        bars, errors = load_backtest_bars(
            provider,
            stocks,
            cfg,
            max_workers=args.workers or int(cfg.get("data", {}).get("max_workers", 8)),
        )
    result = simulate(
        cfg,
        stocks,
        bars,
        start=args.start,
        end=args.end,
        max_workers=args.workers or 1,
    )
    result["errors"] = errors
    json_path = write_json_artifact(cfg, "backtest_latest.json", result)
    md = render_backtest_markdown(result)
    md_path = os.path.join(data_dir(cfg), "backtest_latest.md")
    with open(md_path, "w", encoding="utf-8") as handle:
        handle.write(md)
    metrics = result["metrics"]
    print(
        f"{result['stock_count']} 只 | {metrics['trades']} 笔 | "
        f"总收益 {metrics['total_return_pct']:+.2f}% | 胜率 {metrics['win_rate_pct']:.1f}% | "
        f"回撤 {metrics['max_drawdown_pct']:.2f}%"
    )
    print(f"JSON: {json_path}")
    print(f"Markdown: {md_path}")
    if errors:
        print(f"取数失败: {len(errors)} 只", file=sys.stderr)
    return 0


def _cmd_status(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    latest = read_json_artifact(cfg, "scan_latest.json")
    pending = read_json_artifact(cfg, "pending_buys.json", {})
    if not latest:
        print("尚无扫描结果。")
        return 0
    summary = latest.get("summary", {})
    print(
        f"策略 {latest.get('strategy_name')} | 数据日 {latest.get('data_date')} | "
        f"候选 {summary.get('candidates', 0)} | 待购 {len(pending.get('items', []))}"
    )
    for warning in latest.get("warnings", []):
        print(f"WARN: {warning}")
    return 0


def _cmd_llm_evaluate(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    horizons = tuple(sorted({int(value) for value in args.horizons if int(value) > 0}))
    if not horizons:
        raise ValueError("至少需要一个正数评估周期")
    report = evaluate_llm_vetoes(
        cfg,
        horizons=horizons,
        from_date=args.from_date,
        to_date=args.to_date,
    )
    print(f"LLM 否决样本 {report['decision_count']} | 评估结果: {os.path.join(data_dir(cfg), 'llm_evaluation_latest.json')}")
    for horizon in horizons:
        summary = report["summary"][str(horizon)]
        print(
            f"{horizon}日: 已评估 {summary['evaluated']} | "
            f"待观察 {summary['pending']} | 不可执行 {summary['not_executable']} | "
            f"否决正确率 {summary['veto_accuracy_pct'] if summary['veto_accuracy_pct'] is not None else '暂无'}% | "
            f"误杀率 {summary['false_veto_pct'] if summary['false_veto_pct'] is not None else '暂无'}%"
        )
    return 0


def _cmd_panel(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    data = build_panel_data(cfg)
    path = os.path.join(data_dir(cfg), "panel_latest.html")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(render_panel(data, live=False))
    print(f"桌面面板快照: {path}")
    if args.open:
        webbrowser.open(f"file://{path}")
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    from positive_bias.api.server import run_server
    from positive_bias.services.config import DEFAULT_CONFIG_PATH

    return run_server(
        args.config or DEFAULT_CONFIG_PATH,
        host=args.host,
        port=args.port,
        open_browser=args.open,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="正乖离趋势延续策略：扫描、买入计划、回测与出场监控"
    )
    parser.add_argument("--config", help="config.json 路径")
    sub = parser.add_subparsers(dest="command", required=True)

    scan = sub.add_parser("scan", help="收盘后全市场扫描")
    scan.add_argument("--universe", help="universe JSON 路径")
    scan.add_argument("--limit", type=int, help="只扫描前 N 只，用于验证")
    scan.add_argument("--workers", type=int, help="并发数")
    scan.add_argument("--cache-hours", type=float, help="行情缓存 TTL")
    scan.add_argument("--force-stale", action="store_true", help="允许非今日数据建池")
    scan.add_argument(
        "--fail-closed-events",
        action="store_true",
        help="事件数据缺失时否决信号",
    )
    scan.set_defaults(func=_cmd_scan)

    plan = sub.add_parser("plan-buys", help="从待购池生成次日限价计划")
    plan.add_argument(
        "--capital",
        type=float,
        default=None,
        help="计划资金。省略时使用已有 paper 账户权益",
    )
    plan.add_argument("--positions", help="现有持仓 JSON")
    plan.set_defaults(func=_cmd_plan)

    exit_check = sub.add_parser("exit-check", help="检查单笔持仓是否应退出")
    exit_check.add_argument("--code", required=True)
    exit_check.add_argument("--entry-date", required=True)
    exit_check.add_argument("--entry-price", type=float, required=True)
    exit_check.add_argument("--quantity", type=int, default=100)
    exit_check.add_argument("--peak-price", type=float)
    exit_check.add_argument("--current-price", type=float)
    exit_check.add_argument("--current-date")
    exit_check.set_defaults(func=_cmd_exit)

    backtest = sub.add_parser("backtest", help="组合级日线回测")
    backtest.add_argument("--universe")
    backtest.add_argument("--sample", type=int, default=30)
    backtest.add_argument("--seed", type=int, default=42)
    backtest.add_argument("--start")
    backtest.add_argument("--end")
    backtest.add_argument("--workers", type=int)
    backtest.add_argument("--bars-json", help="离线 bars JSON")
    backtest.set_defaults(func=_cmd_backtest)

    status = sub.add_parser("status", help="查看最新扫描状态")
    status.set_defaults(func=_cmd_status)

    llm_evaluate = sub.add_parser("llm-evaluate", help="评估已记录的 LLM 买入否决")
    llm_evaluate.add_argument(
        "--horizons", nargs="+", default=["1", "3", "5", "10"],
        help="未来交易日周期，例如 1 3 5 10",
    )
    llm_evaluate.add_argument("--from", dest="from_date")
    llm_evaluate.add_argument("--to", dest="to_date")
    llm_evaluate.set_defaults(func=_cmd_llm_evaluate)

    panel = sub.add_parser("panel", help="生成离线桌面面板快照")
    panel.add_argument("--open", action="store_true", help="生成后打开浏览器")
    panel.set_defaults(func=_cmd_panel)

    serve = sub.add_parser("serve", help="启动本地桌面面板与 API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8800)
    serve.add_argument("--open", action="store_true", help="启动后打开浏览器")
    serve.set_defaults(func=_cmd_serve)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
