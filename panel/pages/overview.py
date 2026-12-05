"""Overview cockpit page: KPIs, Market Strip, Signal Band, Positions, Auto Timeline, LLM."""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from panel.charts import (
    BiasBarDelegate,
    LatencyBars,
    ProgressBar,
    Sparkline,
    StockNameDelegate,
    TagDelegate,
)
from panel.components import KpiCard, Pill, SectionCard, StatusDot, Tag
from panel.icons import svg_pixmap
from panel.pages.common import action_tag_spec, advice_tip, clear_layout
from panel.theme import AMBER, AMBER_HI, DN, FONT_MONO, LINE, S1, S2, T1, T2, T3, T4, UP, WARN
from panel.widgets import Page, fmt_num, fmt_signed, pnl_color


class OverviewPage(Page):
    def __init__(
        self,
        worker,
        *,
        on_navigate: Callable[[str], None] | None = None,
        auto_page=None,
    ) -> None:
        super().__init__(
            worker,
            "数据概览",
            "信号、TDX 链路、Paper 账户与今日自动流程",
            show_session=True,
        )
        self.own_kinds = {"overview"}
        self._on_navigate = on_navigate
        self._auto_page = auto_page
        self._latency_history: list[float] = []

        self.date_pill = Pill("交易日 —")
        self.add_header_widget(self.date_pill)

    def reload(self) -> None:
        self.worker.submit_panel("overview")

    def on_data(self, data: dict[str, Any]) -> None:
        clear_layout(self.body)
        summary = data.get("summary") or {}
        paper = data.get("paper") or {}
        tdx = data.get("tdx") or {}
        plan = data.get("plan") or {}
        llm = data.get("llm") or {}
        signals = list(data.get("signals") or [])
        positions = list(paper.get("positions") or [])

        data_date = str(data.get("data_date") or "尚无扫描")
        self.date_pill.set_text(f"扫描日 {data_date}")

        # ------------------------------------------------------------------
        # Row 1: 4 KPI Cards
        # ------------------------------------------------------------------
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(14)

        equity = float(paper.get("equity") or 0.0)
        initial = float(paper.get("initial_cash") or 1_000_000.0)
        ret_pct = float(paper.get("total_return_pct") or 0.0)
        eq_curve = [float(p.get("equity") or 0.0) for p in ((data.get("backtest") or {}).get("equity_curve") or [])[-16:]]
        if len(eq_curve) < 2:
            eq_curve = [initial, equity] if equity else [1.0, 1.0]
        eq_spark = Sparkline(eq_curve, UP if ret_pct >= 0 else DN)
        k1 = KpiCard(
            "Paper 权益",
            fmt_num(equity),
            f"{fmt_signed(ret_pct, '%')} 累计 · 起始 {initial / 10000:,.0f} 万",
            right_widget=eq_spark,
        )
        kpi_row.addWidget(k1, 1)

        unreal = float(paper.get("unrealized_pnl") or 0.0)
        mv = float(paper.get("market_value") or 0.0)
        unreal_pct = (unreal / (mv - unreal) * 100.0) if (mv - unreal) > 0 else 0.0
        pnl_spark = Sparkline(
            [0.0, unreal * 0.25, unreal * 0.15, unreal * 0.55, unreal * 0.72, unreal],
            UP if unreal >= 0 else DN,
        )
        k2 = KpiCard(
            "今日浮动盈亏",
            fmt_signed(unreal),
            f"{fmt_signed(unreal_pct, '%')} · 持仓 {len(positions)} 只",
            value_color=pnl_color(unreal),
            right_widget=pnl_spark,
        )
        kpi_row.addWidget(k2, 1)

        used_pct = (mv / equity * 100.0) if equity > 0 else 0.0
        planned_end_pct = float(plan.get("ending_gross_exposure_pct") or 0.0) * 100.0
        added_pct = max(0.0, planned_end_pct - used_pct)
        exp_bar = ProgressBar(used_pct, added_pct, primary_color=AMBER)
        k3 = KpiCard(
            "仓位使用",
            f"{used_pct:.1f}%",
            f"现金 {fmt_num(paper.get('cash'))} · + 计划 {added_pct:.1f}%",
            bottom_widget=exp_bar,
        )
        kpi_row.addWidget(k3, 1)

        online = bool(tdx.get("online"))
        lat = tdx.get("latency_ms")
        if lat is not None:
            try:
                self._latency_history.append(float(lat))
                self._latency_history = self._latency_history[-14:]
            except (TypeError, ValueError):
                pass
        lat_bars = LatencyBars(self._latency_history or ([float(lat)] if lat else [40.0]))
        k4 = KpiCard(
            "TDX 链路",
            "ONLINE" if online else "OFFLINE",
            f"{fmt_num(lat, '{:,.1f}')} ms · {tdx.get('url') or '未配置'}",
            value_color=DN if online else WARN,
            right_widget=lat_bars,
        )
        kpi_row.addWidget(k4, 1)
        self.body.addLayout(kpi_row)

        # ------------------------------------------------------------------
        # Row 2: Market Regime & Breadth / Route Strip
        # ------------------------------------------------------------------
        market_strip = self._build_market_strip(llm, tdx, summary)
        self.body.addWidget(market_strip)

        # ------------------------------------------------------------------
        # Row 3: Two-column workspace (Left: Signals + Positions, Right: Auto + LLM)
        # ------------------------------------------------------------------
        workspace = QHBoxLayout()
        workspace.setSpacing(14)

        left_col = QVBoxLayout()
        left_col.setSpacing(14)
        left_col.addWidget(self._build_signals_card(signals, summary, data_date, data.get("warnings") or [], llm), 3)
        left_col.addWidget(self._build_positions_card(positions, paper, llm), 1)
        workspace.addLayout(left_col, 1)

        right_col = QVBoxLayout()
        right_col.setSpacing(14)
        right_wrap = QWidget()
        right_wrap.setFixedWidth(332)
        right_wrap.setLayout(right_col)
        right_col.addWidget(self._build_auto_card())
        right_col.addWidget(self._build_llm_card(llm), 1)
        workspace.addWidget(right_wrap)

        self.body.addLayout(workspace, 1)

    def _build_market_strip(
        self,
        llm: dict[str, Any],
        tdx: dict[str, Any],
        summary: dict[str, Any],
    ) -> QFrame:
        strip = QFrame()
        strip.setObjectName("sectionCard")
        strip.setFixedHeight(54)
        lay = QHBoxLayout(strip)
        lay.setContentsMargins(16, 0, 16, 0)
        lay.setSpacing(14)

        regime = (llm.get("market_regime") or {}).get("label") or ""
        regime_map = {
            "risk_on": ("RISK ON", "up"),
            "neutral": ("NEUTRAL", "am"),
            "risk_off": ("RISK OFF", "dn"),
        }
        r_text, r_var = regime_map.get(regime, ("待研判", "mut"))
        lay.addWidget(Tag(r_text, r_var))
        lbl = QLabel("LLM 大盘")
        lbl.setStyleSheet(f"color:{T3}; font-size:11px;")
        lay.addWidget(lbl)

        sep1 = QFrame()
        sep1.setFixedWidth(1)
        sep1.setFixedHeight(26)
        sep1.setStyleSheet(f"background:{LINE};")
        lay.addWidget(sep1)

        summary_text = str((llm.get("market_regime") or {}).get("summary") or "").strip()
        if summary_text:
            msg = QLabel(summary_text)
            msg.setStyleSheet(f"color:{T2}; font-size:12px;")
            msg.setWordWrap(False)
            lay.addWidget(msg, 1)
        else:
            sample = tdx.get("sample") or {}
            route_lbl = QLabel(
                f"候选 {summary.get('candidates', 0)} / 价格信号 {summary.get('signal_passed', 0)} · "
                f"样本 {sample.get('code') or '—'} {fmt_num(sample.get('price'))} · "
                f"路由 {' → '.join(tdx.get('route') or ['tdx'])}"
            )
            route_lbl.setStyleSheet(f"color:{T2}; font-size:12px;")
            lay.addWidget(route_lbl, 1)

        return strip

    def _build_signals_card(
        self,
        signals: list[dict[str, Any]],
        summary: dict[str, Any],
        data_date: str,
        warnings: list[Any],
        llm: dict[str, Any],
    ) -> SectionCard:
        card = SectionCard(
            "信号带",
            f"{data_date} 收盘 · 价格信号 {summary.get('signal_passed', 0)} → 过滤后 {len(signals)}",
        )
        if warnings:
            warn_tag = Tag(f"⚠ {warnings[0]}", "warn")
            warn_tag.setToolTip("\n".join(str(w) for w in warnings))
            card.add_header_widget(warn_tag)
        if self._on_navigate:
            btn = QPushButton("全部信号 →")
            btn.setObjectName("ghost")
            btn.setFixedHeight(26)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda: self._on_navigate("signals"))
            card.add_header_widget(btn)

        if not signals:
            empty = QLabel("当前扫描日无通过过滤的正乖离信号。")
            empty.setStyleSheet(f"color:{T3}; padding:24px 0;")
            empty.setAlignment(Qt.AlignCenter)
            card.body.addWidget(empty)
            return card

        advice_map = llm.get("trade_advice") or {}
        table = QTableWidget(len(signals), 7)
        table.setHorizontalHeaderLabels(
            ["股票", "收盘", "MA20 乖离 · 8–25%", "MA60 乖离 · 5–20%", "量比", "智能判断", "买入上限"]
        )
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.setSelectionMode(QTableWidget.SingleSelection)
        table.verticalHeader().setVisible(False)
        table.setShowGrid(False)
        table.setFocusPolicy(Qt.NoFocus)

        table.setItemDelegateForColumn(0, StockNameDelegate(table))
        table.setItemDelegateForColumn(2, BiasBarDelegate(8.0, 25.0, 30.0, table))
        table.setItemDelegateForColumn(3, BiasBarDelegate(5.0, 20.0, 30.0, table))
        table.setItemDelegateForColumn(5, TagDelegate(table))

        mono = QFont("Menlo", 12)
        for row, item in enumerate(signals):
            table.setRowHeight(row, 48)
            metrics = (item.get("signal") or {}).get("metrics") or {}
            code = str(item.get("code") or "")
            name = str(item.get("name") or "")

            c0 = QTableWidgetItem(name)
            c0.setData(Qt.UserRole, (name, code))
            table.setItem(row, 0, c0)

            c1 = QTableWidgetItem(fmt_num(metrics.get("close")))
            c1.setFont(mono)
            c1.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            table.setItem(row, 1, c1)

            m20 = metrics.get("ma20_bias_pct")
            c2 = QTableWidgetItem(fmt_signed(m20, "%"))
            c2.setData(Qt.UserRole, m20)
            table.setItem(row, 2, c2)

            m60 = metrics.get("ma60_bias_pct")
            c3 = QTableWidgetItem(fmt_signed(m60, "%"))
            c3.setData(Qt.UserRole, m60)
            table.setItem(row, 3, c3)

            vr = metrics.get("amount_ratio")
            c4 = QTableWidgetItem(fmt_num(vr) + "×")
            c4.setFont(mono)
            c4.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            if vr is not None and float(vr) >= 2.0:
                c4.setForeground(QColor(AMBER_HI))
            table.setItem(row, 4, c4)

            adv = advice_map.get(code)
            c5 = QTableWidgetItem()
            c5.setData(Qt.UserRole, action_tag_spec(adv, "待分析"))
            c5.setToolTip(advice_tip(adv))
            table.setItem(row, 5, c5)

            c6 = QTableWidgetItem(fmt_num(item.get("max_entry_price")))
            c6.setFont(mono)
            c6.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            table.setItem(row, 6, c6)

        hdr = table.horizontalHeader()
        hdr.setHighlightSections(False)
        hdr.setSectionResizeMode(QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.Stretch)
        card.body.addWidget(table, 1)
        return card

    def _build_positions_card(
        self,
        positions: list[dict[str, Any]],
        paper: dict[str, Any],
        llm: dict[str, Any],
    ) -> SectionCard:
        unreal = float(paper.get("unrealized_pnl") or 0.0)
        card = SectionCard(
            "持仓速览",
            f"{len(positions)} 只 · 浮盈 {fmt_signed(unreal)}",
        )
        if self._on_navigate:
            btn = QPushButton("Paper 持仓 →")
            btn.setObjectName("ghost")
            btn.setFixedHeight(26)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda: self._on_navigate("positions"))
            card.add_header_widget(btn)

        if not positions:
            empty = QLabel("当前无 Paper 持仓。")
            empty.setStyleSheet(f"color:{T3}; padding:10px 0;")
            card.body.addWidget(empty)
            return card

        alerts = llm.get("position_alerts") or {}
        advice = llm.get("trade_advice") or {}
        row_l = QHBoxLayout()
        row_l.setSpacing(12)
        for item in positions[:3]:
            sub = QFrame()
            sub.setObjectName("subCard")
            sl = QHBoxLayout(sub)
            sl.setContentsMargins(14, 10, 14, 10)
            sl.setSpacing(12)

            code = str(item.get("code") or "")
            name = str(item.get("name") or code)
            name_col = QVBoxLayout()
            name_col.setSpacing(2)
            nl = QLabel(name)
            nl.setStyleSheet(f"color:{T1}; font-weight:600; font-size:13px;")
            cl = QLabel(code)
            cl.setStyleSheet(f"color:{T3}; font-family:{FONT_MONO}; font-size:11px;")
            name_col.addWidget(nl)
            name_col.addWidget(cl)
            sl.addLayout(name_col)

            sl.addStretch(1)

            pnl = float(item.get("pnl_amount") or 0.0)
            pct = float(item.get("pnl_pct") or 0.0)
            last = float(item.get("last_price") or 0.0)
            stop = float(item.get("stop_price") or 0.0)
            p_col = pnl_color(pnl)
            pnl_box = QVBoxLayout()
            pnl_box.setSpacing(1)
            pl = QLabel(fmt_signed(pnl))
            pl.setStyleSheet(f"color:{p_col}; font-family:{FONT_MONO}; font-size:14px; font-weight:600;")
            pl.setAlignment(Qt.AlignRight)
            ps = QLabel(f"{fmt_signed(pct, '%')} · 现价 {last:.2f}")
            ps.setStyleSheet(f"color:{p_col}; font-family:{FONT_MONO}; font-size:10px;")
            ps.setAlignment(Qt.AlignRight)
            pnl_box.addWidget(pl)
            pnl_box.addWidget(ps)
            sl.addLayout(pnl_box)

            gap_pct = ((last - stop) / last * 100.0) if (last > 0 and stop > 0) else 0.0
            gap_box = QVBoxLayout()
            gap_box.setSpacing(4)
            gw = QWidget()
            gw.setFixedWidth(84)
            gw.setLayout(gap_box)
            gh = QHBoxLayout()
            gh.setContentsMargins(0, 0, 0, 0)
            g1 = QLabel("距止损")
            g1.setStyleSheet(f"color:{T3}; font-size:10px;")
            g2 = QLabel(f"{gap_pct:.1f}%")
            g2.setStyleSheet(f"color:{WARN if gap_pct < 5 else T2}; font-family:{FONT_MONO}; font-size:10px;")
            gh.addWidget(g1)
            gh.addStretch(1)
            gh.addWidget(g2)
            gap_box.addLayout(gh)
            gap_box.addWidget(ProgressBar(min(100.0, max(0.0, gap_pct * 5.0)), primary_color=WARN if gap_pct < 5 else T3, height=5))
            sl.addWidget(gw)

            adv = alerts.get(code) or advice.get(code)
            t_lbl, t_var, _ = action_tag_spec(adv, "持有" if not item.get("exit_signal") else "出场预警")
            if "WARNING" in t_lbl or "CRITICAL" in t_lbl:
                t_lbl = "出场预警"
            if item.get("exit_signal") and not adv:
                t_var = "warn"
            sl.addWidget(Tag(t_lbl, t_var))
            row_l.addWidget(sub, 1)

        card.body.addLayout(row_l)
        return card

    def _build_auto_card(self) -> SectionCard:
        card = SectionCard("今日自动流程")
        enabled = bool(self._auto_page and self._auto_page.enabled.isChecked())
        card.add_header_widget(Tag("运行中" if enabled else "未开启", "dn" if enabled else "mut"))

        milestones = (
            self._auto_page.summary_milestones()
            if self._auto_page is not None and hasattr(self._auto_page, "summary_milestones")
            else [
                ("09:31", "开盘买入监控", "wait", ""),
                ("09:35–14:50", "出场监控 · 每 15 分钟", "wait", ""),
                ("盘中", "LLM 复核 ×4", "wait", ""),
                ("19:00", "收盘全市场扫描", "wait", ""),
                ("19:10", "生成次日计划", "wait", ""),
                ("19:20", "智能配仓", "wait", ""),
            ]
        )

        for idx, (tm, title, state, detail) in enumerate(milestones):
            row_w = QWidget()
            rl = QHBoxLayout(row_w)
            rl.setContentsMargins(0, 2, 0, 2)
            rl.setSpacing(10)

            dot_col = DN if state == "done" else AMBER if state == "run" else WARN if state == "error" else T4
            rl.addWidget(StatusDot(dot_col, size=7, glow=(state == "run")), 0, Qt.AlignTop)

            info = QVBoxLayout()
            info.setSpacing(2)
            top_line = QHBoxLayout()
            top_line.setSpacing(8)
            tl = QLabel(tm)
            tl.setFixedWidth(74)
            tl.setStyleSheet(f"color:{T3}; font-family:{FONT_MONO}; font-size:11px;")
            nl = QLabel(title)
            nl.setStyleSheet(f"color:{T3 if state == 'wait' else T1}; font-size:12px;")
            top_line.addWidget(tl)
            top_line.addWidget(nl, 1)
            b_text, b_var = {
                "done": ("完成", "dn"),
                "run": ("进行中", "am"),
                "error": ("异常", "warn"),
                "wait": ("待执行", "ol"),
            }.get(state, ("待执行", "ol"))
            top_line.addWidget(Tag(b_text, b_var))
            info.addLayout(top_line)

            if detail and state != "wait":
                dl = QLabel(detail)
                dl.setStyleSheet(f"color:{T3}; font-size:11px; padding-left:82px;")
                info.addWidget(dl)

            rl.addLayout(info, 1)
            card.body.addWidget(row_w)
        return card

    def _build_llm_card(self, llm: dict[str, Any]) -> SectionCard:
        gen = str(llm.get("generated_at") or "")
        short_time = gen[11:16] if len(gen) >= 16 else (gen or "—")
        card = SectionCard("LLM 研判摘要", short_time, icon_name="spark")

        overall = str(llm.get("overall") or (llm.get("market_regime") or {}).get("summary") or "").strip()
        if len(overall) > 92:
            overall = overall[:92].rstrip("，。；、 ") + "…"
        text = QLabel(overall or "尚无 LLM 研判。可在 LLM 智控页运行一次综合研判。")
        text.setWordWrap(True)
        text.setStyleSheet(f"color:{T2}; font-size:12px;")
        card.body.addWidget(text)

        counts = QHBoxLayout()
        counts.setSpacing(10)
        alerts_n = len(llm.get("position_alerts") or {})
        advice_n = len(llm.get("trade_advice") or {})
        for label, num, col in [("持仓告警", alerts_n, WARN if alerts_n else T1), ("交易建议", advice_n, T1)]:
            box = QFrame()
            box.setObjectName("subCard")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(12, 9, 12, 9)
            bl.setSpacing(2)
            l1 = QLabel(label)
            l1.setStyleSheet(f"color:{T3}; font-size:11px;")
            l2 = QLabel(str(num))
            l2.setStyleSheet(f"color:{col}; font-family:{FONT_MONO}; font-size:19px; font-weight:600;")
            bl.addWidget(l1)
            bl.addWidget(l2)
            counts.addWidget(box, 1)
        card.body.addStretch(1)
        card.body.addLayout(counts)
        return card
