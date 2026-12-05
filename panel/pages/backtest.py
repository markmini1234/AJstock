"""Backtest page: 5 KPIs, dual Equity + Drawdown chart, and styled trades table."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QHBoxLayout, QHeaderView, QLabel, QTableWidget, QTableWidgetItem

from panel.charts import EquityCurve, StockNameDelegate, TagDelegate
from panel.components import KpiCard, Pill, SectionCard
from panel.pages.common import clear_layout, exit_reason_spec
from panel.theme import DN, T1, T2, T3, WARN
from panel.widgets import Page, fmt_num, fmt_signed, pnl_color


class BacktestPage(Page):
    def __init__(self, worker) -> None:
        super().__init__(worker, "策略回测", "次日开盘追价上限、组合仓位与完整出场链")
        self.own_kinds = {"backtest"}
        self.range_pill = Pill("区间 —")
        self.add_header_widget(self.range_pill)

        self.metrics_row = QHBoxLayout()
        self.metrics_row.setSpacing(12)
        self.body.addLayout(self.metrics_row)

        self.curve = EquityCurve()
        self.body.addWidget(self.curve, 3)

        self.trades_host = QHBoxLayout()
        self.body.addLayout(self.trades_host, 2)

    def reload(self) -> None:
        self.worker.submit_panel("backtest")

    def on_data(self, data: dict[str, Any]) -> None:
        clear_layout(self.metrics_row)
        clear_layout(self.trades_host)
        backtest = data.get("backtest") or {}
        metrics = backtest.get("metrics") or {}
        start = backtest.get("start") or "—"
        end = backtest.get("end") or "—"
        self.range_pill.set_text(f"{start} → {end} · {backtest.get('stock_count', 0)} 只样本")

        self.curve.set_points(backtest.get("equity_curve"))
        kpis = [
            ("总收益", fmt_signed(metrics.get("total_return_pct"), "%"), "组合累计净值", pnl_color(metrics.get("total_return_pct"))),
            ("胜率", fmt_num(metrics.get("win_rate_pct")) + "%", "盈利笔数占比", None),
            ("盈亏比", fmt_num(metrics.get("profit_factor")), "总盈利 / 总亏损", None),
            ("最大回撤", fmt_num(metrics.get("max_drawdown_pct")) + "%", "峰值到谷底", WARN),
            ("交易数", fmt_num(metrics.get("trades"), "{:,.0f}"), "已完成闭环交易", None),
        ]
        for title, value, sub, color in kpis:
            self.metrics_row.addWidget(KpiCard(title, value, sub, value_color=color, compact=True), 1)

        trades = list(backtest.get("trades") or [])
        card = SectionCard("最近逐笔交易", f"展示最近 {len(trades)} 笔")
        if not trades:
            lbl = QLabel("暂无回测交易记录。请在「动作执行」页运行样本回测。")
            lbl.setStyleSheet(f"color:{T3}; padding:20px 0;")
            lbl.setAlignment(Qt.AlignCenter)
            card.body.addWidget(lbl)
            self.trades_host.addWidget(card)
            return

        table = QTableWidget(len(trades), 7)
        table.setHorizontalHeaderLabels(["股票", "持有区间", "买入价", "卖出价", "净盈亏", "收益%", "出场原因"])
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.verticalHeader().setVisible(False)
        table.setShowGrid(False)
        table.setFocusPolicy(Qt.NoFocus)
        table.setItemDelegateForColumn(0, StockNameDelegate(table))
        table.setItemDelegateForColumn(6, TagDelegate(table))

        mono = QFont("Menlo", 12)
        for row, item in enumerate(trades):
            table.setRowHeight(row, 44)
            c0 = QTableWidgetItem(str(item.get("name") or ""))
            c0.setData(Qt.UserRole, (item.get("name", ""), item.get("code", "")))
            table.setItem(row, 0, c0)

            c1 = QTableWidgetItem(f"{item.get('entry_date', '')} → {item.get('exit_date', '')}")
            c1.setFont(mono)
            c1.setForeground(QColor(T2))
            table.setItem(row, 1, c1)

            for col, val in [(2, fmt_num(item.get("entry_price"))), (3, fmt_num(item.get("exit_price")))]:
                it = QTableWidgetItem(val)
                it.setFont(mono)
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                table.setItem(row, col, it)

            for col, val in [(4, fmt_signed(item.get("net_pnl"))), (5, fmt_signed(item.get("net_return_pct"), "%"))]:
                it = QTableWidgetItem(val)
                it.setFont(mono)
                it.setForeground(QColor(pnl_color(val)))
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                table.setItem(row, col, it)

            r_lbl, r_var = exit_reason_spec(str(item.get("reason") or ""))
            c6 = QTableWidgetItem()
            c6.setData(Qt.UserRole, (r_lbl, r_var, ""))
            table.setItem(row, 6, c6)

        hdr = table.horizontalHeader()
        hdr.setHighlightSections(False)
        hdr.setSectionResizeMode(QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        card.body.setContentsMargins(6, 0, 6, 8)
        card.body.addWidget(table, 1)
        self.trades_host.addWidget(card)
