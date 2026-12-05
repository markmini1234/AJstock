"""Paper Positions page: 5 KPIs, Position Cards with StopLadder & inline sell ratio, History table."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from positive_bias.core.primitives import floor_lot
from panel.charts import ProgressBar, StockNameDelegate, StopLadder, TagDelegate
from panel.components import KpiCard, Pill, SectionCard, SegmentedControl, Tag
from panel.pages.common import action_tag_spec, advice_tip, clear_layout, exit_reason_spec
from panel.theme import AMBER, DN, FONT_MONO, LINE, S2, T1, T2, T3, UP, WARN
from panel.widgets import Page, fmt_num, fmt_signed, pnl_color


class _PositionCard(QFrame):
    """Card for a single open Paper position with StopLadder and inline sell ratio."""

    def __init__(
        self,
        item: dict[str, Any],
        advice: dict[str, Any] | None,
        on_sell,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("sectionCard")
        self.item = item
        self.code = str(item.get("code") or "")
        self.qty = int(item.get("quantity") or 0)
        self._on_sell = on_sell

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 15, 18, 14)
        lay.setSpacing(10)

        # Header row
        top = QHBoxLayout()
        top.setSpacing(8)
        name_lbl = QLabel(str(item.get("name") or self.code))
        name_lbl.setStyleSheet(f"color:{T1}; font-size:16px; font-weight:600;")
        code_lbl = QLabel(self.code)
        code_lbl.setStyleSheet(f"color:{T3}; font-family:{FONT_MONO}; font-size:11px;")
        top.addWidget(name_lbl)
        top.addWidget(code_lbl)
        top.addWidget(Tag("正乖离", "ol"))

        held_days = item.get("held_trading_days")
        t1_ok = held_days is None or int(held_days) >= 1
        top.addWidget(Tag("T+1 可卖" if t1_ok else "T+1 锁定", "ol" if t1_ok else "mut"))
        top.addStretch(1)

        if advice:
            t_lbl, t_var, _ = action_tag_spec(advice, "持有")
            top.addWidget(Tag(f"✦ {t_lbl}", t_var))
        elif item.get("exit_signal"):
            top.addWidget(Tag("⚠ 出场 · 规则触发", "warn"))
        else:
            top.addWidget(Tag("持有", "vi"))
        lay.addLayout(top)

        # Metrics row
        metrics = QHBoxLayout()
        metrics.setSpacing(20)
        pnl = float(item.get("pnl_amount") or 0.0)
        pct = float(item.get("pnl_pct") or 0.0)
        p_col = pnl_color(pnl)

        def metric_col(title: str, val: str, col: str, size: int = 14) -> QVBoxLayout:
            col_l = QVBoxLayout()
            col_l.setSpacing(2)
            tl = QLabel(title)
            tl.setStyleSheet(f"color:{T3}; font-size:11px;")
            vl = QLabel(val)
            vl.setStyleSheet(f"color:{col}; font-family:{FONT_MONO}; font-size:{size}px; font-weight:600;")
            col_l.addWidget(tl)
            col_l.addWidget(vl)
            return col_l

        metrics.addLayout(metric_col("浮动盈亏", fmt_signed(pnl), p_col, size=22))
        metrics.addLayout(metric_col("收益率", fmt_signed(pct, "%"), p_col, size=15))
        metrics.addLayout(metric_col("持仓", f"{self.qty:,} 股", T1, size=14))
        bias = item.get("current_bias_pct")
        metrics.addLayout(
            metric_col(
                "MA20 乖离",
                fmt_signed(bias, "%") if bias is not None else "—",
                pnl_color(bias) if bias is not None else T2,
                size=14,
            )
        )

        # Holding days bar
        days_box = QVBoxLayout()
        days_box.setSpacing(5)
        days_top = QHBoxLayout()
        d1 = QLabel("持股天数")
        d1.setStyleSheet(f"color:{T3}; font-size:11px;")
        d_num = int(held_days) if held_days is not None else 0
        d_over = d_num > 10
        d2 = QLabel(f"{d_num} / 10 天" if held_days is not None else "— / 10 天")
        d2.setStyleSheet(f"color:{WARN if d_over else T2}; font-family:{FONT_MONO}; font-size:11px; font-weight:600;")
        days_top.addWidget(d1)
        days_top.addStretch(1)
        days_top.addWidget(d2)
        days_box.addLayout(days_top)
        days_box.addWidget(ProgressBar(min(100.0, d_num * 10.0), primary_color=WARN if d_over else AMBER, height=5))
        metrics.addLayout(days_box, 1)
        lay.addLayout(metrics)

        # Stop Ladder
        entry = float(item.get("entry_price") or 0.0)
        last = float(item.get("last_price") or entry)
        stop = float(item.get("stop_price") or round(entry * 0.94, 2))
        peak = float(item.get("peak_price") or max(entry, last))
        lay.addWidget(StopLadder(stop=stop, entry=entry, current=last, peak=peak))

        # Note / Advice box
        note_text = advice_tip(advice)
        if not note_text:
            if item.get("exit_signal"):
                note_text = f"规则触发出场信号：{item.get('exit_reason') or '请核查止损与乖离'}。"
            else:
                dd_peak = ((last / peak - 1.0) * 100.0) if peak > 0 else 0.0
                note_text = f"峰值回撤 {abs(dd_peak):.1f}%，距硬止损 {((last - stop) / last * 100.0) if last > 0 else 0.0:.1f}%，继续按规则跟踪。"
        note_box = QFrame()
        note_box.setObjectName("subCard")
        nl = QVBoxLayout(note_box)
        nl.setContentsMargins(12, 8, 12, 8)
        n_lbl = QLabel(note_text)
        n_lbl.setWordWrap(True)
        n_lbl.setStyleSheet(f"color:{T2}; font-size:12px;")
        nl.addWidget(n_lbl)
        lay.addWidget(note_box)

        # Inline Sell Ratio Bar
        foot = QHBoxLayout()
        foot.setSpacing(10)
        s_lbl = QLabel("卖出")
        s_lbl.setStyleSheet(f"color:{T3}; font-size:11px;")
        foot.addWidget(s_lbl)

        default_ratio = "1/2" if str((advice or {}).get("action") or "").lower() == "reduce" else "全部"
        self.ratio_seg = SegmentedControl(
            [("1/4", "1/4"), ("1/3", "1/3"), ("1/2", "1/2"), ("全部", "全部")],
            current=default_ratio,
        )
        self.ratio_seg.setFixedHeight(28)
        foot.addWidget(self.ratio_seg)

        self.preview_lbl = QLabel("")
        self.preview_lbl.setStyleSheet(f"color:{T3}; font-family:{FONT_MONO}; font-size:11px;")
        foot.addWidget(self.preview_lbl)
        foot.addStretch(1)

        sell_btn = QPushButton("卖出 Paper")
        sell_btn.setObjectName("danger")
        sell_btn.setFixedHeight(28)
        sell_btn.setCursor(Qt.PointingHandCursor)
        sell_btn.clicked.connect(lambda: self._on_sell(self.code, self.ratio_seg.current_key()))
        foot.addWidget(sell_btn)

        self.ratio_seg.changed.connect(self._update_preview)
        self._update_preview(default_ratio)
        lay.addLayout(foot)

    def _update_preview(self, ratio_key: str) -> None:
        frac = {"1/4": 0.25, "1/3": 1 / 3, "1/2": 0.5, "全部": 1.0}.get(ratio_key, 1.0)
        shares = floor_lot(self.qty * frac, 100)
        self.preview_lbl.setText(f"≈ {shares:,} 股")


class PositionsPage(Page):
    def __init__(self, worker) -> None:
        super().__init__(
            worker,
            "Paper 持仓",
            "实时盈亏、止损阶梯、持股天数与分批出场",
            show_session=True,
        )
        self.own_kinds = {"positions"}
        self._positions: list[dict[str, Any]] = []
        self._closed: list[dict[str, Any]] = []
        self._alerts: dict[str, dict[str, Any]] = {}
        self._trade_advice: dict[str, dict[str, Any]] = {}
        self._history_tab = "closed"

        self.source_pill = Pill("现价来源 TDX 实时")
        self.add_header_widget(self.source_pill)
        self.worker.signals.done.connect(self._extra_done)

    def _extra_done(self, kind: str, data: Any) -> None:
        if kind == "paper_sell":
            self.reload()

    def reload(self) -> None:
        self.worker.submit_panel("positions")

    def on_data(self, data: dict[str, Any]) -> None:
        clear_layout(self.body)
        paper = data.get("paper") or {}
        self._positions = list(paper.get("positions") or [])
        self._closed = list(paper.get("closed") or [])
        llm = data.get("llm") or {}
        self._alerts = llm.get("position_alerts") or {}
        self._trade_advice = llm.get("trade_advice") or {}

        # ------------------------------------------------------------------
        # 5 Account KPIs
        # ------------------------------------------------------------------
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(12)
        equity = float(paper.get("equity") or 0.0)
        mv = float(paper.get("market_value") or 0.0)
        used_pct = (mv / equity * 100.0) if equity > 0 else 0.0
        unreal = float(paper.get("unrealized_pnl") or 0.0)
        unreal_pct = (unreal / (mv - unreal) * 100.0) if (mv - unreal) > 0 else 0.0
        realized = float(paper.get("realized_pnl") or 0.0)
        wins = sum(1 for c in self._closed if float(c.get("pnl_amount") or 0.0) > 0)
        win_rate = (wins / len(self._closed) * 100.0) if self._closed else 0.0
        cash = float(paper.get("cash") or 0.0)
        t1_sellable = sum(1 for p in self._positions if int(p.get("held_trading_days") or 1) >= 1)

        risk_exposure = 0.0
        for p in self._positions:
            qty = int(p.get("quantity") or 0)
            last = float(p.get("last_price") or p.get("entry_price") or 0.0)
            stop = float(p.get("stop_price") or round(float(p.get("entry_price") or 0.0) * 0.94, 2))
            if stop < last:
                risk_exposure += (stop - last) * qty

        kpi_row.addWidget(KpiCard("持仓市值", fmt_num(mv), f"{len(self._positions)} 只 · 仓位 {used_pct:.1f}%", compact=True), 1)
        kpi_row.addWidget(KpiCard("浮动盈亏", fmt_signed(unreal), fmt_signed(unreal_pct, "%"), value_color=pnl_color(unreal), compact=True), 1)
        kpi_row.addWidget(KpiCard("已实现盈亏", fmt_signed(realized), f"已平仓 {len(self._closed)} 笔 · 胜率 {win_rate:.0f}%", value_color=pnl_color(realized), compact=True), 1)
        kpi_row.addWidget(KpiCard("可用现金", fmt_num(cash), f"T+1 可卖 {t1_sellable} 只", compact=True), 1)
        kpi_row.addWidget(KpiCard("风险敞口", fmt_num(risk_exposure), "全部触发止损时亏损", value_color=WARN if risk_exposure < 0 else T1, compact=True), 1)
        self.body.addLayout(kpi_row)

        # ------------------------------------------------------------------
        # Open Position Cards (2-column grid)
        # ------------------------------------------------------------------
        if self._positions:
            cards_grid = QGridLayout()
            cards_grid.setSpacing(14)
            for idx, item in enumerate(self._positions):
                code = str(item.get("code") or "")
                adv = self._alerts.get(code) or self._trade_advice.get(code)
                card = _PositionCard(item, adv, self._sell_code)
                cards_grid.addWidget(card, idx // 2, idx % 2)
            if len(self._positions) == 1:
                cards_grid.setColumnStretch(0, 1)
                cards_grid.setColumnStretch(1, 1)
            self.body.addLayout(cards_grid)
        else:
            empty_card = SectionCard("当前持仓")
            lbl = QLabel("当前无 Paper 持仓。买入计划将在交易日 09:31–10:00 由自动模式匹配执行。")
            lbl.setStyleSheet(f"color:{T3}; padding:22px 0;")
            lbl.setAlignment(Qt.AlignCenter)
            empty_card.body.addWidget(lbl)
            self.body.addWidget(empty_card)

        # ------------------------------------------------------------------
        # Bottom Tabbed History Card
        # ------------------------------------------------------------------
        hist_card = SectionCard()
        seg = SegmentedControl(
            [(f"已平仓 {len(self._closed)}", "closed"), (f"持仓明细 {len(self._positions)}", "open")],
            current=self._history_tab,
        )
        seg.setFixedHeight(28)
        hist_card.header_layout.insertWidget(0, seg)
        meta = QLabel("按平仓日倒序")
        meta.setObjectName("sectionMeta")
        hist_card.add_header_widget(meta)
        hist_card.root.insertWidget(0, hist_card.header_widget)

        self._hist_host = QVBoxLayout()
        hist_card.body.setContentsMargins(6, 0, 6, 8)
        hist_card.body.addLayout(self._hist_host)

        def switch_tab(key: str) -> None:
            self._history_tab = key
            meta.setText("按平仓日倒序" if key == "closed" else "实时 TDX 估值")
            self._fill_history_table()

        seg.changed.connect(switch_tab)
        self._fill_history_table()
        self.body.addWidget(hist_card, 1)

    def _fill_history_table(self) -> None:
        clear_layout(self._hist_host)
        mono = QFont("Menlo", 12)
        if self._history_tab == "closed":
            if not self._closed:
                lbl = QLabel("暂无已平仓记录")
                lbl.setStyleSheet(f"color:{T3}; padding:20px 0;")
                lbl.setAlignment(Qt.AlignCenter)
                self._hist_host.addWidget(lbl)
                return
            table = QTableWidget(len(self._closed), 7)
            table.setHorizontalHeaderLabels(["股票", "持有区间", "入场价", "出场价", "盈亏", "收益", "出场原因"])
            table.setEditTriggers(QTableWidget.NoEditTriggers)
            table.setSelectionBehavior(QTableWidget.SelectRows)
            table.verticalHeader().setVisible(False)
            table.setShowGrid(False)
            table.setFocusPolicy(Qt.NoFocus)
            table.setItemDelegateForColumn(0, StockNameDelegate(table))
            table.setItemDelegateForColumn(6, TagDelegate(table))

            for row, item in enumerate(self._closed):
                table.setRowHeight(row, 44)
                c0 = QTableWidgetItem(str(item.get("name") or ""))
                c0.setData(Qt.UserRole, (item.get("name", ""), item.get("code", "")))
                table.setItem(row, 0, c0)

                ed = str(item.get("entry_date") or "")[-5:]
                xd = str(item.get("exit_date") or "")[-5:]
                c1 = QTableWidgetItem(f"{ed} → {xd}" if (ed or xd) else "—")
                c1.setFont(mono)
                c1.setForeground(QColor(T2))
                table.setItem(row, 1, c1)

                for col, val in [(2, fmt_num(item.get("entry_price"))), (3, fmt_num(item.get("exit_price")))]:
                    it = QTableWidgetItem(val)
                    it.setFont(mono)
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    table.setItem(row, col, it)

                for col, val in [(4, fmt_signed(item.get("pnl_amount"))), (5, fmt_signed(item.get("pnl_pct"), "%"))]:
                    it = QTableWidgetItem(val)
                    it.setFont(mono)
                    it.setForeground(QColor(pnl_color(val)))
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    table.setItem(row, col, it)

                r_lbl, r_var = exit_reason_spec(str(item.get("exit_reason") or ""))
                c6 = QTableWidgetItem()
                c6.setData(Qt.UserRole, (r_lbl, r_var, ""))
                table.setItem(row, 6, c6)

            hdr = table.horizontalHeader()
            hdr.setHighlightSections(False)
            hdr.setSectionResizeMode(QHeaderView.ResizeToContents)
            hdr.setSectionResizeMode(1, QHeaderView.Stretch)
            self._hist_host.addWidget(table)
        else:
            table = QTableWidget(len(self._positions), 7)
            table.setHorizontalHeaderLabels(["股票", "数量", "入场价", "现价", "止损价", "市值", "入场日"])
            table.setEditTriggers(QTableWidget.NoEditTriggers)
            table.setSelectionBehavior(QTableWidget.SelectRows)
            table.verticalHeader().setVisible(False)
            table.setShowGrid(False)
            table.setFocusPolicy(Qt.NoFocus)
            table.setItemDelegateForColumn(0, StockNameDelegate(table))
            for row, item in enumerate(self._positions):
                table.setRowHeight(row, 44)
                c0 = QTableWidgetItem(str(item.get("name") or ""))
                c0.setData(Qt.UserRole, (item.get("name", ""), item.get("code", "")))
                table.setItem(row, 0, c0)
                vals = [
                    fmt_num(item.get("quantity"), "{:,.0f}"),
                    fmt_num(item.get("entry_price")),
                    fmt_num(item.get("last_price")),
                    fmt_num(item.get("stop_price")),
                    fmt_num(item.get("market_value")),
                    str(item.get("entry_date") or ""),
                ]
                for idx, v in enumerate(vals, start=1):
                    it = QTableWidgetItem(v)
                    it.setFont(mono)
                    if idx < 6:
                        it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    if idx == 4:
                        it.setForeground(QColor(WARN))
                    table.setItem(row, idx, it)
            hdr = table.horizontalHeader()
            hdr.setHighlightSections(False)
            hdr.setSectionResizeMode(QHeaderView.ResizeToContents)
            hdr.setSectionResizeMode(0, QHeaderView.Stretch)
            self._hist_host.addWidget(table)

    def _sell_code(self, code: str, preset_ratio: str | None = None) -> None:
        item = next(
            (value for value in self._positions if str(value.get("code") or "") == code),
            None,
        )
        if item is None:
            QMessageBox.information(self, "Paper 卖出", "当前没有这条持仓")
            return
        advice = self._alerts.get(code) or self._trade_advice.get(code) or {}
        default_ratio = preset_ratio or (
            "1/2" if str(advice.get("action") or "").lower() == "reduce" else "全部"
        )
        held_quantity = int(item.get("quantity") or 0)
        lot_size = 100

        dialog = QDialog(self)
        dialog.setWindowTitle("记录 Paper 卖出")
        dialog.setMinimumWidth(340)
        form = QFormLayout(dialog)
        form.setContentsMargins(20, 18, 20, 18)
        form.setSpacing(12)
        title_lbl = QLabel(f"{item.get('name') or code} ({code}) · 当前持仓 {held_quantity:,} 股")
        title_lbl.setStyleSheet(f"color:{T1}; font-weight:600; font-size:13px;")
        form.addRow(title_lbl)

        price_input = QDoubleSpinBox(dialog)
        price_input.setRange(0.001, 1_000_000)
        price_input.setDecimals(3)
        price_input.setSingleStep(0.01)
        price_input.setValue(float(item.get("last_price") or 0))
        price_input.setSuffix(" 元")
        form.addRow("卖出价", price_input)

        ratio_input = QComboBox(dialog)
        default_index = 0
        ratios = [("全部", 1, 1), ("1/2", 1, 2), ("1/3", 1, 3), ("1/4", 1, 4)]
        for label, numerator, denominator in ratios:
            quantity = floor_lot(held_quantity * numerator / denominator, lot_size)
            enabled = quantity > 0
            ratio_input.addItem(f"{label} · {quantity:,} 股", quantity)
            ratio_input.model().item(ratio_input.count() - 1).setEnabled(enabled)
            if enabled and label == default_ratio:
                default_index = ratio_input.count() - 1
        ratio_input.setCurrentIndex(default_index)
        form.addRow("卖出比例", ratio_input)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=dialog,
        )
        ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok_btn.setText("确认卖出")
        ok_btn.setObjectName("danger")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        body = {
            "code": code,
            "price": price_input.value(),
            "quantity": ratio_input.currentData(),
            "reason": item.get("exit_reason") or "panel_manual",
        }
        self.worker.submit("paper_sell", lambda: self.worker.client.paper_sell(body))
