"""Buy Plan page: KPI summary strip + styled plan table with ratio/position bars and status tags."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
)

from panel.charts import ProgressBar, StockNameDelegate, TagDelegate
from panel.components import KpiCard, Pill, SectionCard
from panel.pages.common import (
    advice_tip,
    buy_execution,
    clear_layout,
    execution_tag_spec,
    plan_execution_status,
)
from panel.theme import AMBER, AMBER_HI, FONT_MONO, T1, T2, T3, UP, WARN
from panel.widgets import Page, fmt_num


class PlanPage(Page):
    def __init__(self, worker) -> None:
        super().__init__(
            worker,
            "买入计划",
            "智能配仓 · 下一交易日 09:31—10:00 自动提交 Paper 订单",
        )
        self.own_kinds = {"plan"}
        self._plans: list[dict[str, Any]] = []
        self._held_codes: set[str] = set()
        self._advice: dict[str, dict[str, Any]] = {}
        self.llm_pill = Pill("LLM 未运行", icon_name="spark", icon_color=AMBER)
        self.add_header_widget(self.llm_pill)
        self.worker.signals.done.connect(self._extra_done)

    def _extra_done(self, kind: str, data: Any) -> None:
        if kind in {"paper_buy", "auto_buy"}:
            self.reload()

    def reload(self) -> None:
        self.worker.submit_panel("plan")

    def on_data(self, data: dict[str, Any]) -> None:
        clear_layout(self.body)
        plan = data.get("plan") or {}
        self._plans = list(plan.get("plans") or [])
        self._held_codes = {
            str(item.get("code"))
            for item in ((data.get("paper") or {}).get("positions") or [])
            if isinstance(item, dict) and item.get("code")
        }
        llm = data.get("llm") or {}
        self._advice = llm.get("trade_advice") or {}
        self.llm_pill.set_text(f"LLM {llm.get('model_used') or '未运行'}")

        # KPI Strip
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(14)
        executable = 0
        total_actual_pct = 0.0
        for item in self._plans:
            code = str(item.get("code") or "")
            adv = self._advice.get(code)
            ratio, qty = buy_execution(item, adv)
            if code not in self._held_codes and qty > 0:
                executable += 1
                total_actual_pct += float(item.get("position_pct") or 0.0) * ratio * 100.0

        end_exp = float(plan.get("ending_gross_exposure_pct") or 0.0) * 100.0
        start_exp = float(plan.get("starting_gross_exposure_pct") or 0.0) * 100.0
        kpi_row.addWidget(KpiCard("计划标的", str(len(self._plans)), f"可执行 {executable} 笔", compact=True), 1)
        kpi_row.addWidget(KpiCard("预计新增仓位", f"{total_actual_pct:.1f}%", "按当前智能配仓比例折算", value_color=AMBER_HI if total_actual_pct > 0 else T1, compact=True), 1)
        kpi_row.addWidget(
            KpiCard(
                "计划后总仓位",
                f"{end_exp:.1f}%",
                f"当前 {start_exp:.1f}% → 计划 {end_exp:.1f}%",
                bottom_widget=ProgressBar(start_exp, max(0.0, end_exp - start_exp), primary_color=AMBER),
                compact=True,
            ),
            1,
        )
        kpi_row.addWidget(KpiCard("信号数据日", str(plan.get("signal_data_date") or "—"), f"总资金 {fmt_num(plan.get('capital'))}", compact=True), 1)
        self.body.addLayout(kpi_row)

        # Plan Table Card
        card = SectionCard("次日限价买入队列", "不绕过追价上限、单票仓位和重复持仓检查")
        if not self._plans:
            empty = QLabel("当前无买入计划。请在「动作执行」或「正乖离信号」页生成次日买入计划。")
            empty.setStyleSheet(f"color:{T3}; padding:28px 0;")
            empty.setAlignment(Qt.AlignCenter)
            card.body.addWidget(empty)
            self.body.addWidget(card, 1)
            return

        table = QTableWidget(len(self._plans), 9)
        table.setHorizontalHeaderLabels(
            ["股票", "信号价", "最高买入", "计划数量", "单票计划", "买入比例", "本次数量", "实际仓位", "状态"]
        )
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.verticalHeader().setVisible(False)
        table.setShowGrid(False)
        table.setFocusPolicy(Qt.NoFocus)
        table.setItemDelegateForColumn(0, StockNameDelegate(table))
        table.setItemDelegateForColumn(8, TagDelegate(table))

        mono = QFont("Menlo", 12)
        for row, item in enumerate(self._plans):
            table.setRowHeight(row, 48)
            code = str(item.get("code") or "")
            name = str(item.get("name") or code)
            adv = self._advice.get(code)
            ratio, qty = buy_execution(item, adv)
            pos_pct = float(item.get("position_pct") or 0.0)
            held = code in self._held_codes

            c0 = QTableWidgetItem(name)
            c0.setData(Qt.UserRole, (name, code))
            table.setItem(row, 0, c0)

            vals = [
                (1, fmt_num(item.get("signal_price")), T2),
                (2, fmt_num(item.get("max_entry_price")), AMBER_HI),
                (3, fmt_num(item.get("quantity"), "{:,.0f}"), T2),
                (4, f"{pos_pct * 100:.1f}%", T2),
                (5, f"{ratio * 100:.0f}%", UP if ratio > 0 else T3),
                (6, fmt_num(qty, "{:,.0f}"), T1 if qty > 0 else T3),
                (7, f"{pos_pct * ratio * 100:.1f}%", UP if qty > 0 else T3),
            ]
            for col, text, col_hex in vals:
                it = QTableWidgetItem(text)
                it.setFont(mono)
                it.setForeground(QColor(col_hex))
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if col == 5:
                    it.setToolTip(advice_tip(adv))
                table.setItem(row, col, it)

            st_raw = "已持有" if held else plan_execution_status(adv, qty)
            st_lbl, st_var = execution_tag_spec(st_raw)
            c8 = QTableWidgetItem()
            c8.setData(Qt.UserRole, (st_lbl, st_var, ""))
            table.setItem(row, 8, c8)

        hdr = table.horizontalHeader()
        hdr.setHighlightSections(False)
        hdr.setSectionResizeMode(QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        card.body.setContentsMargins(6, 0, 6, 8)
        card.body.addWidget(table, 1)
        self.body.addWidget(card, 1)
