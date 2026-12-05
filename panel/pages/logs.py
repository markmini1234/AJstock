"""Decision Logs page (with pass/veto filter & tags) plus auxiliary compatibility pages."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
)

from panel.charts import StockNameDelegate, TagDelegate
from panel.components import SectionCard, SegmentedControl
from panel.pages.common import buy_execution, clear_layout, plan_execution_status
from panel.theme import AMBER_HI, T1, T2, T3
from panel.widgets import Page, fmt_num, fmt_signed, make_table, pnl_color


class LogsPage(Page):
    def __init__(self, worker) -> None:
        super().__init__(worker, "决策日志", "通过、否决及其当时阈值和指标")
        self.own_kinds = {"logs"}
        self._decisions: list[dict[str, Any]] = []

        toolbar = QHBoxLayout()
        toolbar.setSpacing(10)
        self.filter_seg = SegmentedControl(
            [("全部", "all"), ("通过", "pass"), ("否决", "veto")],
            current="all",
        )
        self.filter_seg.changed.connect(lambda _k: self._render_table())
        toolbar.addWidget(self.filter_seg)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("搜索代码 / 名称 / 原因…")
        self.search_input.setFixedWidth(240)
        self.search_input.setFixedHeight(30)
        self.search_input.textChanged.connect(lambda _t: self._render_table())
        toolbar.addWidget(self.search_input)
        toolbar.addStretch(1)
        self.body.addLayout(toolbar)

        self.card = SectionCard()
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["时间", "股票", "结果", "原因", "MA20 乖离", "量比"])
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.setItemDelegateForColumn(1, StockNameDelegate(self.table))
        self.table.setItemDelegateForColumn(2, TagDelegate(self.table))
        self.card.body.setContentsMargins(6, 10, 6, 8)
        self.card.body.addWidget(self.table, 1)
        self.body.addWidget(self.card, 1)

    def reload(self) -> None:
        self.worker.submit_panel("logs")

    def on_data(self, data: dict[str, Any]) -> None:
        self._decisions = list(data.get("decisions") or [])
        c_all = len(self._decisions)
        c_pass = sum(1 for d in self._decisions if d.get("passed"))
        c_veto = c_all - c_pass
        cur = self.filter_seg.current_key()
        self.filter_seg.set_items(
            [(f"全部 {c_all}", "all"), (f"通过 {c_pass}", "pass"), (f"否决 {c_veto}", "veto")],
            current=cur,
        )
        self._render_table()

    def _render_table(self) -> None:
        fkey = self.filter_seg.current_key()
        q = self.search_input.text().strip().lower()
        filtered = []
        for item in self._decisions:
            passed = bool(item.get("passed"))
            if fkey == "pass" and not passed:
                continue
            if fkey == "veto" and passed:
                continue
            if q:
                blob = f"{item.get('code', '')} {item.get('name', '')} {' '.join(item.get('reasons') or [])}".lower()
                if q not in blob:
                    continue
            filtered.append(item)

        self.table.setRowCount(len(filtered))
        mono = QFont("Menlo", 11)
        for row, item in enumerate(filtered):
            self.table.setRowHeight(row, 46)
            metrics = item.get("metrics") or {}
            ts = str(item.get("ts") or "").replace("T", " ")[:19]
            c0 = QTableWidgetItem(ts)
            c0.setFont(mono)
            c0.setForeground(QColor(T3))
            self.table.setItem(row, 0, c0)

            c1 = QTableWidgetItem(str(item.get("name") or ""))
            c1.setData(Qt.UserRole, (item.get("name", ""), item.get("code", "")))
            self.table.setItem(row, 1, c1)

            passed = bool(item.get("passed"))
            c2 = QTableWidgetItem()
            c2.setData(Qt.UserRole, ("通过", "dn", "") if passed else ("否决", "warn", ""))
            self.table.setItem(row, 2, c2)

            reason = "；".join(item.get("reasons") or []) or "—"
            c3 = QTableWidgetItem(reason)
            c3.setForeground(QColor(T2))
            self.table.setItem(row, 3, c3)

            m20 = fmt_signed(metrics.get("ma20_bias_pct"), "%")
            c4 = QTableWidgetItem(m20)
            c4.setFont(mono)
            c4.setForeground(QColor(pnl_color(m20)))
            c4.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(row, 4, c4)

            vr = metrics.get("amount_ratio")
            c5 = QTableWidgetItem(fmt_num(vr) + "×")
            c5.setFont(mono)
            c5.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if vr is not None and float(vr) >= 2.0:
                c5.setForeground(QColor(AMBER_HI))
            self.table.setItem(row, 5, c5)

        hdr = self.table.horizontalHeader()
        hdr.setHighlightSections(False)
        hdr.setSectionResizeMode(QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.Stretch)


# ---------------------------------------------------------------------------
# Compatibility secondary pages (kept exported from panel.pages)
# ---------------------------------------------------------------------------


class WatchPage(Page):
    def __init__(self, worker) -> None:
        super().__init__(worker, "当日观察池", "价格信号与事件过滤后的触发/否决归因")
        self.own_kinds = {"watch"}

    def reload(self) -> None:
        self.worker.submit_panel("watch")

    def on_data(self, data: dict[str, Any]) -> None:
        clear_layout(self.body)
        rows = []
        for item in data.get("decisions") or []:
            metrics = item.get("metrics") or {}
            rows.append(
                [
                    item.get("signal_date") or str(item.get("ts") or "")[:10],
                    item.get("code", ""),
                    item.get("name", ""),
                    fmt_num(metrics.get("close")),
                    fmt_signed(metrics.get("ma20_bias_pct"), "%"),
                    fmt_signed(metrics.get("ma60_bias_pct"), "%"),
                    fmt_num(metrics.get("amount_ratio")) + "×",
                    fmt_num(metrics.get("avg_amount_20d_yi")) + "亿",
                    "触发" if item.get("passed") else "否决",
                    "；".join(item.get("reasons") or []) or "—",
                ]
            )
        card = SectionCard()
        card.body.addWidget(
            make_table(
                ["日期", "代码", "名称", "收盘", "MA20", "MA60", "量比", "20日均额", "状态", "原因"],
                rows,
                {4: pnl_color, 5: pnl_color},
                stretch=9,
                mono_cols={0, 1, 3, 4, 5, 6, 7},
                right_cols={3, 4, 5, 6, 7},
            ),
            1,
        )
        self.body.addWidget(card, 1)


class OrdersPage(Page):
    def __init__(self, worker) -> None:
        super().__init__(worker, "订单", "自动下单计划与已平仓 Paper 交易")
        self.own_kinds = {"orders"}

    def reload(self) -> None:
        self.worker.submit_panel("orders")

    def on_data(self, data: dict[str, Any]) -> None:
        clear_layout(self.body)
        plans = (data.get("plan") or {}).get("plans") or []
        advice = (data.get("llm") or {}).get("trade_advice") or {}
        c1 = SectionCard("自动下单计划", f"{len(plans)} 笔")
        pending_rows = []
        for item in plans:
            item_advice = advice.get(str(item.get("code") or ""))
            ratio, quantity = buy_execution(item, item_advice)
            position_pct = float(item.get("position_pct") or 0.0)
            pending_rows.append(
                [
                    item.get("signal_date", ""),
                    item.get("code", ""),
                    item.get("name", ""),
                    "买入",
                    fmt_num(item.get("max_entry_price")),
                    fmt_num(item.get("quantity"), "{:,.0f}"),
                    fmt_num(ratio * 100) + "%",
                    fmt_num(quantity, "{:,.0f}"),
                    fmt_num(position_pct * ratio * 100) + "%",
                    plan_execution_status(item_advice, quantity),
                ]
            )
        c1.body.addWidget(
            make_table(
                ["信号日", "代码", "名称", "方向", "限价", "计划数量", "买入比例", "本次数量", "实际仓位", "状态"],
                pending_rows,
                stretch=2,
            ),
            1,
        )
        self.body.addWidget(c1, 2)

        closed = (data.get("paper") or {}).get("closed") or []
        c2 = SectionCard("已成交 / 已平仓", f"{len(closed)} 笔")
        closed_rows = [
            [
                item.get("exit_date", ""),
                item.get("code", ""),
                item.get("name", ""),
                "卖出",
                fmt_num(item.get("exit_price")),
                fmt_num(item.get("quantity"), "{:,.0f}"),
                fmt_signed(item.get("pnl_amount")),
                item.get("exit_reason", ""),
            ]
            for item in closed
        ]
        c2.body.addWidget(
            make_table(
                ["日期", "代码", "名称", "方向", "成交价", "数量", "盈亏", "原因"],
                closed_rows,
                {6: pnl_color},
                stretch=2,
            ),
            1,
        )
        self.body.addWidget(c2, 1)


class EventsPage(Page):
    def __init__(self, worker) -> None:
        super().__init__(worker, "事件", "候选股票的财报、除权与重大风险公告")
        self.own_kinds = {"events"}

    def reload(self) -> None:
        self.worker.submit_panel("events")

    def on_data(self, data: dict[str, Any]) -> None:
        clear_layout(self.body)
        rows = []
        for item in data.get("signals") or []:
            events = item.get("events") or {}
            for event_date in events.get("financial_dates") or []:
                rows.append([event_date, item.get("code", ""), item.get("name", ""), "财报", "观察"])
            for event_date in events.get("ex_dividend_dates") or []:
                rows.append([event_date, item.get("code", ""), item.get("name", ""), "除权除息", "观察"])
            for event in events.get("risk_events") or []:
                rows.append([event.get("date", ""), item.get("code", ""), item.get("name", ""), "重大风险", event.get("title", "")])
        rows.sort(key=lambda row: str(row[0]), reverse=True)
        card = SectionCard()
        card.body.addWidget(make_table(["日期", "代码", "名称", "类型", "内容"], rows, stretch=4), 1)
        self.body.addWidget(card, 1)


class SettingsPage(Page):
    def __init__(self, worker) -> None:
        super().__init__(worker, "仓位设置", "策略规则与本地 Paper 账户")
        self.own_kinds = {"settings"}
        self.worker.signals.done.connect(self._extra_done)
        self.reset_button = QPushButton("重置 Paper 账户")
        self.reset_button.setObjectName("danger")
        self.reset_button.clicked.connect(self._reset)
        self.add_header_widget(self.reset_button)
        self.detail = QGridLayout()
        card = SectionCard("策略规则参数")
        card.body.addLayout(self.detail)
        self.body.addWidget(card)
        self.body.addStretch(1)

    def reload(self) -> None:
        self.worker.submit_panel("settings")

    def on_data(self, data: dict[str, Any]) -> None:
        clear_layout(self.detail)
        rules = data.get("rules") or {}
        signal = rules.get("signal") or {}
        entry = rules.get("entry") or {}
        exit_rules = rules.get("exit") or {}
        paper = data.get("paper") or {}
        details = [
            ("策略", data.get("strategy_name")),
            ("MA20正乖离", f"{signal.get('ma20_bias_min_pct')}% ~ {signal.get('ma20_bias_max_pct')}%"),
            ("MA60正乖离", f"{signal.get('ma60_bias_min_pct')}% ~ {signal.get('ma60_bias_max_pct')}%"),
            ("成交额量比", f"≥ {signal.get('volume_ratio_min')}"),
            ("单票仓位", f"{fmt_num((entry.get('position_pct') or 0) * 100, '{:,.1f}')}%"),
            ("最大持仓", f"{entry.get('max_positions')} 只"),
            ("总仓位上限", f"{fmt_num((entry.get('max_gross_exposure') or 0) * 100, '{:,.1f}')}%"),
            ("硬止损", f"-{exit_rules.get('hard_stop_pct')}%"),
            ("正乖离出场", f"< {exit_rules.get('bias_exit_below_pct')}%"),
            ("时间止损", f"{exit_rules.get('time_stop_days')} 个交易日"),
            ("Paper 权益", fmt_num(paper.get("equity"))),
            ("Paper 现金", fmt_num(paper.get("cash"))),
        ]
        for row, (label, value) in enumerate(details):
            key = QLabel(label)
            key.setObjectName("cardTitle")
            val = QLabel("—" if value in (None, "") else str(value))
            self.detail.addWidget(key, row, 0)
            self.detail.addWidget(val, row, 1)
        self.detail.setColumnStretch(1, 1)

    def _reset(self) -> None:
        if QMessageBox.question(
            self,
            "重置 Paper 账户",
            "确定清空所有 Paper 持仓与成交记录，并恢复初始资金？",
            QMessageBox.Yes | QMessageBox.No,
        ) != QMessageBox.Yes:
            return
        self.worker.submit("paper_reset", self.worker.client.paper_reset)

    def _extra_done(self, kind: str, data: Any) -> None:
        if kind == "paper_reset":
            self.reload()
