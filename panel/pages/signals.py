"""Signals page: Segmented filter, search, bias-bar table, and right-side stock detail + K-line."""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from panel.charts import (
    BiasBarDelegate,
    ConditionDotsDelegate,
    MiniKlineChart,
    StockNameDelegate,
    TagDelegate,
)
from panel.components import Pill, SectionCard, SegmentedControl, Tag
from panel.icons import svg_pixmap
from panel.pages.common import (
    action_tag_spec,
    advice_tip,
    buy_execution,
    clear_layout,
    execution_tag_spec,
    plan_execution_status,
)
from panel.theme import AMBER, AMBER_HI, DN, FONT_MONO, INFO, LINE, S2, S3, T1, T2, T3, T4, UP, WARN
from panel.widgets import Page, fmt_num, fmt_signed


class SignalsPage(Page):
    def __init__(self, worker, *, on_navigate: Callable[[str], None] | None = None) -> None:
        super().__init__(worker, "正乖离信号", "MA20 / MA60 乖离、成交额量比、趋势与高位确认")
        self.own_kinds = {"signals"}
        self._on_navigate = on_navigate
        self._signals: list[dict[str, Any]] = []
        self._filtered: list[dict[str, Any]] = []
        self._plans_by_code: dict[str, dict[str, Any]] = {}
        self._held_codes: set[str] = set()
        self._advice: dict[str, dict[str, Any]] = {}
        self._llm_has_run: bool = False
        self._selected_code: str = ""
        self._bars_cache: dict[str, list[dict[str, Any]]] = {}

        # Header pills & primary CTA
        self.llm_pill = Pill("LLM 未运行", icon_name="spark", icon_color=AMBER)
        self.date_pill = Pill("信号日 —")
        self.add_header_widget(self.llm_pill)
        self.add_header_widget(self.date_pill)

        self.plan_btn = QPushButton("生成买入计划")
        self.plan_btn.setObjectName("primary")
        self.plan_btn.setCursor(Qt.PointingHandCursor)
        self.plan_btn.clicked.connect(self._generate_plan)
        self.add_header_widget(self.plan_btn, primary=True)

        # Toolbar: Segmented filter + Search + Legend
        toolbar = QHBoxLayout()
        toolbar.setSpacing(10)
        self.filter_seg = SegmentedControl(
            [("全部", "all"), ("可买", "buy"), ("观察", "watch"), ("已持有", "held")],
            current="all",
        )
        self.filter_seg.changed.connect(lambda _k: self._render_table())
        toolbar.addWidget(self.filter_seg)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("搜索代码 / 名称…")
        self.search_input.setFixedWidth(210)
        self.search_input.setFixedHeight(30)
        self.search_input.textChanged.connect(lambda _t: self._render_table())
        toolbar.addWidget(self.search_input)
        toolbar.addStretch(1)

        legend = QLabel("条件：趋 趋势 · 量 量能 · 高 高位 · 20 MA20 · 60 MA60")
        legend.setStyleSheet(f"color:{T3}; font-size:11px;")
        toolbar.addWidget(legend)
        self.body.addLayout(toolbar)

        # Split area: Table card (left) + Detail card (right)
        split = QHBoxLayout()
        split.setSpacing(14)

        self.table_card = SectionCard()
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(
            ["股票", "收盘", "MA20 乖离", "MA60 乖离", "量比", "条件", "智能判断", "执行"]
        )
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.setItemDelegateForColumn(0, StockNameDelegate(self.table))
        self.table.setItemDelegateForColumn(2, BiasBarDelegate(8.0, 25.0, 30.0, self.table))
        self.table.setItemDelegateForColumn(3, BiasBarDelegate(5.0, 20.0, 30.0, self.table))
        self.table.setItemDelegateForColumn(5, ConditionDotsDelegate(self.table))
        self.table.setItemDelegateForColumn(6, TagDelegate(self.table))
        self.table.setItemDelegateForColumn(7, TagDelegate(self.table))
        self.table.currentCellChanged.connect(self._on_row_selected)

        self.table_card.body.setContentsMargins(6, 10, 6, 8)
        self.table_card.body.addWidget(self.table, 1)
        foot_note = QLabel("红色区间 = 规则窗口（MA20 8–25% / MA60 5–20%），竖标 = 当前值；量比 ≥ 2.0 高亮")
        foot_note.setStyleSheet(f"color:{T3}; font-size:11px; padding:6px 12px 4px 12px; border-top:1px solid {LINE};")
        self.table_card.body.addWidget(foot_note)
        split.addWidget(self.table_card, 1)

        # Right Detail Card
        self.detail_card = QFrame()
        self.detail_card.setObjectName("sectionCard")
        self.detail_card.setFixedWidth(312)
        detail_outer = QVBoxLayout(self.detail_card)
        detail_outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.detail_host = QWidget()
        self.detail_layout = QVBoxLayout(self.detail_host)
        self.detail_layout.setContentsMargins(16, 14, 16, 14)
        self.detail_layout.setSpacing(10)
        scroll.setWidget(self.detail_host)
        detail_outer.addWidget(scroll)
        split.addWidget(self.detail_card)

        self.body.addLayout(split, 1)

        worker.signals.done.connect(self._extra_done)
        worker.signals.progress.connect(self._extra_progress)

    def reload(self) -> None:
        self.worker.submit_panel("signals")

    def _generate_plan(self) -> None:
        self.plan_btn.setEnabled(False)
        self.hint.setText("正在生成买入计划…")
        self.worker.submit_action("signals_plan", "plan", {})

    def _extra_progress(self, kind: str, message: str) -> None:
        if kind == "signals_plan":
            self.hint.setText(message)

    def _extra_done(self, kind: str, data: Any) -> None:
        if kind == "signals_plan":
            self.plan_btn.setEnabled(True)
            self.hint.setText("买入计划已生成")
            self.reload()
        elif kind.startswith("bars:"):
            code = kind.split(":", 1)[1]
            bars = (data or {}).get("bars") if isinstance(data, dict) else []
            self._bars_cache[code] = list(bars or [])
            if code == self._selected_code:
                self._render_detail(self._find_signal(code))

    def on_data(self, data: dict[str, Any]) -> None:
        self._signals = list(data.get("signals") or [])
        self._plans_by_code = {
            str(item.get("code")): item
            for item in ((data.get("plan") or {}).get("plans") or [])
            if isinstance(item, dict) and item.get("code")
        }
        self._held_codes = {
            str(item.get("code"))
            for item in ((data.get("paper") or {}).get("positions") or [])
            if isinstance(item, dict) and item.get("code")
        }
        llm = data.get("llm") or {}
        self._advice = llm.get("trade_advice") or {}
        self._llm_has_run = bool(llm.get("generated_at"))

        model = llm.get("model_used") or "未运行"
        gen = str(llm.get("generated_at") or "")
        short_gen = gen[5:16].replace("T", " ") if len(gen) >= 16 else (gen or "尚无分析")
        self.llm_pill.set_text(f"{model} · {short_gen}")
        self.date_pill.set_text(f"信号日 {data.get('data_date') or '—'}")

        # Update filter counts
        c_all = len(self._signals)
        c_buy = sum(1 for s in self._signals if self._category(s) == "buy")
        c_watch = sum(1 for s in self._signals if self._category(s) == "watch")
        c_held = sum(1 for s in self._signals if self._category(s) == "held")
        cur_filter = self.filter_seg.current_key()
        self.filter_seg.set_items(
            [
                (f"全部 {c_all}", "all"),
                (f"可买 {c_buy}", "buy"),
                (f"观察 {c_watch}", "watch"),
                (f"已持有 {c_held}", "held"),
            ],
            current=cur_filter,
        )
        self._render_table()

    def _category(self, item: dict[str, Any]) -> str:
        code = str(item.get("code") or "")
        if code in self._held_codes:
            return "held"
        adv = self._advice.get(code)
        plan = self._plans_by_code.get(code)
        _ratio, qty = buy_execution(plan or {}, adv)
        if (adv and str(adv.get("action") or "").lower() == "buy") or (plan and qty > 0):
            return "buy"
        return "watch"

    def _render_table(self) -> None:
        fkey = self.filter_seg.current_key()
        query = self.search_input.text().strip().lower()
        self._filtered = []
        for item in self._signals:
            if fkey != "all" and self._category(item) != fkey:
                continue
            if query:
                code = str(item.get("code") or "").lower()
                name = str(item.get("name") or "").lower()
                if query not in code and query not in name:
                    continue
            self._filtered.append(item)

        self.table.blockSignals(True)
        self.table.setRowCount(len(self._filtered))
        mono = QFont("Menlo", 12)
        selected_row = 0

        for row, item in enumerate(self._filtered):
            self.table.setRowHeight(row, 48)
            signal = item.get("signal") or {}
            metrics = signal.get("metrics") or {}
            checks = {str(c.get("name") or ""): bool(c.get("passed")) for c in (signal.get("checks") or []) if isinstance(c, dict)}
            code = str(item.get("code") or "")
            name = str(item.get("name") or "")
            if code == self._selected_code:
                selected_row = row

            c0 = QTableWidgetItem(name)
            c0.setData(Qt.UserRole, (name, code))
            self.table.setItem(row, 0, c0)

            c1 = QTableWidgetItem(fmt_num(metrics.get("close")))
            c1.setFont(mono)
            c1.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(row, 1, c1)

            m20 = metrics.get("ma20_bias_pct")
            c2 = QTableWidgetItem(fmt_signed(m20, "%"))
            c2.setData(Qt.UserRole, m20)
            self.table.setItem(row, 2, c2)

            m60 = metrics.get("ma60_bias_pct")
            c3 = QTableWidgetItem(fmt_signed(m60, "%"))
            c3.setData(Qt.UserRole, m60)
            self.table.setItem(row, 3, c3)

            vr = metrics.get("amount_ratio")
            c4 = QTableWidgetItem(fmt_num(vr) + "×")
            c4.setFont(mono)
            c4.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if vr is not None and float(vr) >= 2.0:
                c4.setForeground(QColor(AMBER_HI))
            self.table.setItem(row, 4, c4)

            flags = (
                checks.get("趋势确认", True),
                checks.get("成交额量比(前5日)", True),
                checks.get("近20日高位", True),
                bool(metrics.get("fast_bias_signal")),
                bool(metrics.get("slow_bias_signal")),
            )
            c5 = QTableWidgetItem()
            c5.setData(Qt.UserRole, flags)
            self.table.setItem(row, 5, c5)

            adv = self._advice.get(code)
            c6 = QTableWidgetItem()
            fallback_lbl = "未送审" if self._llm_has_run else "待分析"
            c6.setData(Qt.UserRole, action_tag_spec(adv, fallback_lbl))
            c6.setToolTip(
                advice_tip(adv)
                or ("上次 LLM 分析未覆盖该标的（可能超出 context_candidates 上限），重新运行分析即可覆盖" if self._llm_has_run else "")
            )
            self.table.setItem(row, 6, c6)

            plan = self._plans_by_code.get(code)
            ratio, qty = buy_execution(plan or {}, adv)
            exec_raw = (
                "已持有"
                if code in self._held_codes
                else plan_execution_status(adv, qty)
                if plan
                else "无计划"
            )
            e_text, e_var = execution_tag_spec(exec_raw)
            c7 = QTableWidgetItem()
            c7.setData(Qt.UserRole, (e_text, e_var, ""))
            if plan:
                c7.setToolTip(f"计划 {int(plan.get('quantity') or 0):,} 股 × 买入比例 {ratio:.0%} = {qty:,} 股")
            self.table.setItem(row, 7, c7)

        hdr = self.table.horizontalHeader()
        hdr.setHighlightSections(False)
        hdr.setMinimumSectionSize(48)
        for col, width in [(0, 96), (1, 92), (4, 74), (5, 118), (6, 100), (7, 68)]:
            hdr.setSectionResizeMode(col, QHeaderView.Fixed)
            self.table.setColumnWidth(col, width)
        hdr.setSectionResizeMode(2, QHeaderView.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.blockSignals(False)

        if self._filtered:
            self.table.selectRow(selected_row)
            self._select_item(self._filtered[selected_row])
        else:
            self._selected_code = ""
            self._render_detail(None)

    def _on_row_selected(self, row: int, _col: int, _prev_row: int, _prev_col: int) -> None:
        if 0 <= row < len(self._filtered):
            self._select_item(self._filtered[row])

    def _select_item(self, item: dict[str, Any]) -> None:
        code = str(item.get("code") or "")
        self._selected_code = code
        self._render_detail(item)
        if code and code not in self._bars_cache:
            self.worker.submit(f"bars:{code}", lambda c=code: self.worker.client.bars(c))

    def _find_signal(self, code: str) -> dict[str, Any] | None:
        return next((s for s in self._signals if str(s.get("code") or "") == code), None)

    def _render_detail(self, item: dict[str, Any] | None) -> None:
        clear_layout(self.detail_layout)
        if item is None:
            empty = QLabel("选择左侧信号查看个股详情与 K 线")
            empty.setStyleSheet(f"color:{T3}; padding:36px 0;")
            empty.setAlignment(Qt.AlignCenter)
            self.detail_layout.addWidget(empty)
            self.detail_layout.addStretch(1)
            return

        code = str(item.get("code") or "")
        name = str(item.get("name") or code)
        signal = item.get("signal") or {}
        metrics = signal.get("metrics") or {}
        adv = self._advice.get(code)
        plan = self._plans_by_code.get(code)

        # Header: Name + Code + Action Tag
        top = QHBoxLayout()
        left = QVBoxLayout()
        left.setSpacing(2)
        nr = QHBoxLayout()
        nr.setSpacing(6)
        n_lbl = QLabel(name)
        n_lbl.setStyleSheet(f"color:{T1}; font-size:16px; font-weight:600;")
        c_lbl = QLabel(code)
        c_lbl.setStyleSheet(f"color:{T3}; font-family:{FONT_MONO}; font-size:11px;")
        nr.addWidget(n_lbl)
        nr.addWidget(c_lbl)
        nr.addStretch(1)
        left.addLayout(nr)

        close_val = float(metrics.get("close") or 0.0)
        open_val = float(metrics.get("open") or close_val)
        chg = ((close_val / open_val - 1.0) * 100.0) if open_val > 0 else 0.0
        pr = QLabel(f"{close_val:.2f}")
        pr.setStyleSheet(f"color:{T1}; font-family:{FONT_MONO}; font-size:20px; font-weight:600;")
        left.addWidget(pr)
        top.addLayout(left, 1)

        t_lbl, t_var, t_conf = action_tag_spec(adv, "待分析")
        top.addWidget(Tag(t_lbl, t_var), 0, Qt.AlignTop)
        self.detail_layout.addLayout(top)

        # Mini K-line Chart
        chart = MiniKlineChart()
        bars = self._bars_cache.get(code)
        cap = item.get("max_entry_price")
        if bars is None:
            chart.set_data([], cap, empty_text="加载近 60 日 K 线…")
        else:
            chart.set_data(bars, float(cap) if cap is not None else None)
        self.detail_layout.addWidget(chart)

        leg = QLabel(f"— MA20   — MA60   -- 买入上限 {fmt_num(cap)}")
        leg.setStyleSheet(f"color:{T3}; font-family:{FONT_MONO}; font-size:10px;")
        self.detail_layout.addWidget(leg)

        # Key-value rows
        ratio, qty = buy_execution(plan or {}, adv)
        pos_pct = float((plan or {}).get("position_pct") or 0.0) * 100.0
        kv_items = [
            ("20 日均额", fmt_num(metrics.get("avg_amount_20d_yi")) + " 亿"),
            ("计划数量 / 单票仓位", f"{int((plan or {}).get('quantity') or 0):,} 股 · {pos_pct:.1f}%" if plan else "无计划"),
            ("本次实际新增仓位", f"{pos_pct * ratio:.1f}%" if plan else "—"),
        ]
        for k, v in kv_items:
            row = QFrame()
            row.setStyleSheet(f"border-bottom:1px solid {LINE};")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 6, 0, 6)
            kl = QLabel(k)
            kl.setStyleSheet(f"color:{T3}; font-size:12px;")
            vl = QLabel(v)
            vl.setStyleSheet(f"color:{T1}; font-family:{FONT_MONO}; font-size:12px;")
            rl.addWidget(kl)
            rl.addStretch(1)
            rl.addWidget(vl)
            self.detail_layout.addWidget(row)

        # Rule Checklist
        checks = list(signal.get("checks") or [])
        key_checks = [
            ("收盘站上 MA60 且 MA20 > MA60", f"{fmt_num(metrics.get('close'))} > {fmt_num(metrics.get('ma60'))}", True),
            ("MA20 乖离 8–25%", fmt_signed(metrics.get("ma20_bias_pct"), "%"), bool(metrics.get("fast_bias_signal"))),
            ("MA60 乖离 5–20%", fmt_signed(metrics.get("ma60_bias_pct"), "%"), bool(metrics.get("slow_bias_signal"))),
            ("成交额 ≥ 前 5 日均额 1.3×", fmt_num(metrics.get("amount_ratio")) + "×", float(metrics.get("amount_ratio") or 0) >= 1.3),
            ("收盘 ≥ 20 日高点 95%", fmt_num(float(metrics.get("close_to_high_ratio") or 0) * 100.0, "{:.1f}%"), float(metrics.get("close_to_high_ratio") or 0) >= 0.95),
        ]
        passed_n = sum(1 for _, _, ok in key_checks if ok)
        chk_hdr = QLabel(f"规则核验 · {passed_n}/{len(key_checks)}")
        chk_hdr.setStyleSheet(f"color:{T3}; font-size:11px; margin-top:4px;")
        self.detail_layout.addWidget(chk_hdr)

        for desc, val, ok in key_checks:
            row_l = QHBoxLayout()
            row_l.setSpacing(6)
            badge = QLabel("✓" if ok else "×")
            badge.setFixedSize(16, 16)
            badge.setAlignment(Qt.AlignCenter)
            badge.setStyleSheet(
                f"background:{'rgba(45,181,122,0.16)' if ok else S3}; "
                f"color:{DN if ok else T4}; border-radius:4px; font-size:10px; font-weight:700;"
            )
            dl = QLabel(desc)
            dl.setStyleSheet(f"color:{T2}; font-size:11px;")
            vl = QLabel(val)
            vl.setStyleSheet(f"color:{T3}; font-family:{FONT_MONO}; font-size:11px;")
            row_l.addWidget(badge)
            row_l.addWidget(dl, 1)
            row_l.addWidget(vl)
            self.detail_layout.addLayout(row_l)

        # LLM Judgment Box
        llm_box = QFrame()
        llm_box.setObjectName("subCard")
        ll = QVBoxLayout(llm_box)
        ll.setContentsMargins(12, 10, 12, 10)
        ll.setSpacing(6)
        lh = QHBoxLayout()
        lh.setSpacing(5)
        ico = QLabel()
        ico.setPixmap(svg_pixmap("spark", AMBER, 12))
        lt = QLabel(f"智能判断{f' · {t_conf}' if t_conf else ''}")
        lt.setStyleSheet(f"color:{AMBER_HI}; font-size:12px; font-weight:600;")
        lh.addWidget(ico)
        lh.addWidget(lt)
        lh.addStretch(1)
        ll.addLayout(lh)

        reason = advice_tip(adv) or "尚未生成该标的的 LLM 分析建议。"
        rlbl = QLabel(reason)
        rlbl.setWordWrap(True)
        rlbl.setStyleSheet(f"color:{T2}; font-size:12px;")
        ll.addWidget(rlbl)
        self.detail_layout.addWidget(llm_box)
        self.detail_layout.addStretch(1)
