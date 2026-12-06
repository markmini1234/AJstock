"""LLM Intelligence Control page: 1-row config bar, collapsible drawer, readable narrative, advice cards."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from panel.charts import ProgressBar
from panel.components import KpiCard, Pill, SectionCard, SegmentedControl, Tag, ToggleSwitch
from panel.icons import svg_icon, svg_pixmap
from panel.pages.common import clear_layout
from panel.theme import (
    AMBER,
    AMBER_DARK,
    AMBER_HI,
    DN,
    FONT_MONO,
    LINE,
    S2,
    T1,
    T2,
    T3,
    UP,
    WARN,
)
from panel.widgets import Page, fmt_num


class LlmPage(Page):
    def __init__(self, worker) -> None:
        super().__init__(
            worker,
            "LLM 智控",
            "盯盘 · 大盘监控 · Paper 交易建议（仅建议，不绕过风控）",
        )
        self.own_kinds = {"llm"}
        self._status: dict[str, Any] = {}
        self._model_ids: list[str] = []
        self._analysis_running = False
        self._syncing = False
        self._local_dirty = False
        self._pending_analysis_options: dict[str, Any] | None = None
        self._adv_filter = "all"

        # Header buttons
        self.save_button = QPushButton("保存配置")
        self.save_button.setObjectName("ghost")
        self.save_button.setCursor(Qt.PointingHandCursor)
        self.run_button = QPushButton("手动智能分析")
        self.run_button.setObjectName("primary")
        self.run_button.setIcon(svg_icon("spark", AMBER_DARK, 14))
        self.run_button.setIconSize(QSize(14, 14))
        self.run_button.setCursor(Qt.PointingHandCursor)
        self.run_button.setToolTip("立即按当前模型分析最新扫描、持仓和买入计划；未保存的配置会先自动保存")
        self.add_header_widget(self.save_button)
        self.add_header_widget(self.run_button, primary=True)

        # Compact 1-row Config Card
        cfg_card = QFrame()
        cfg_card.setObjectName("sectionCard")
        cfg_row = QHBoxLayout(cfg_card)
        cfg_row.setContentsMargins(12, 9, 12, 9)
        cfg_row.setSpacing(10)

        self.provider_seg = SegmentedControl(
            [("Magpie 路由", "magpie"), ("第三方兼容", "third_party")],
            current="magpie",
        )
        self.model_combo = QComboBox()
        self.model_combo.setMinimumWidth(250)
        self.model_combo.setFixedHeight(30)

        self.focus_seg = SegmentedControl(
            [("综合研判", "all"), ("持仓盯盘", "watch"), ("大盘监控", "market"), ("智能交易", "trade")],
            current="all",
        )
        self.auto_review = ToggleSwitch("自动复核")
        self.adv_btn = QPushButton("高级参数")
        self.adv_btn.setObjectName("ghost")
        self.adv_btn.setFixedHeight(30)
        self.adv_btn.setCheckable(True)
        self.adv_btn.setCursor(Qt.PointingHandCursor)

        cfg_row.addWidget(self.provider_seg)
        cfg_row.addWidget(self.model_combo, 1)
        cfg_row.addWidget(self.focus_seg)
        cfg_row.addWidget(self.auto_review)
        cfg_row.addWidget(self.adv_btn)
        self.body.addWidget(cfg_card)

        # Collapsible Advanced / Third-party Drawer
        self.drawer = QFrame()
        self.drawer.setObjectName("subCard")
        drawer_l = QVBoxLayout(self.drawer)
        drawer_l.setContentsMargins(16, 12, 16, 12)
        drawer_l.setSpacing(10)

        self.third_party_box = QWidget()
        self.third_party_box.setStyleSheet("background: transparent;")
        tp_grid = QGridLayout(self.third_party_box)
        tp_grid.setContentsMargins(0, 0, 0, 4)
        tp_grid.setHorizontalSpacing(16)
        tp_grid.setVerticalSpacing(10)

        self.base_url_input = QLineEdit()
        self.base_url_input.setPlaceholderText("https://api.example.com/v1")
        self.fallback_model_input = QLineEdit()
        self.fallback_model_input.setPlaceholderText("可选，主模型失败时尝试")
        self.api_key_env_input = QLineEdit()
        self.api_key_env_input.setPlaceholderText("可选，例如 THIRD_PARTY_API_KEY")
        self.api_key_input = QLineEdit()
        self.api_key_input.setEchoMode(QLineEdit.Password)
        self.api_key_input.setPlaceholderText("留空则保留已保存密钥")
        self.third_party_key_status = QLabel("密钥未配置")
        self.third_party_key_status.setObjectName("pageSub")

        def _lbl(text: str) -> QLabel:
            lbl = QLabel(text)
            lbl.setStyleSheet(f"color:{T2}; font-size:12px;")
            lbl.setFixedWidth(84)
            return lbl

        tp_grid.addWidget(_lbl("Base URL"), 0, 0)
        tp_grid.addWidget(self.base_url_input, 0, 1)
        tp_grid.addWidget(_lbl("备用模型"), 0, 2)
        tp_grid.addWidget(self.fallback_model_input, 0, 3)
        tp_grid.addWidget(_lbl("Key 环境变量"), 1, 0)
        tp_grid.addWidget(self.api_key_env_input, 1, 1)
        tp_grid.addWidget(_lbl("API Key"), 1, 2)
        tp_grid.addWidget(self.api_key_input, 1, 3)
        tp_grid.addWidget(_lbl("鉴权状态"), 2, 0)
        tp_grid.addWidget(self.third_party_key_status, 2, 1, 1, 3)
        tp_grid.setColumnStretch(1, 1)
        tp_grid.setColumnStretch(3, 1)
        self.third_party_box.hide()
        drawer_l.addWidget(self.third_party_box)

        limits = QHBoxLayout()
        limits.setSpacing(10)
        self.timeout_input = QDoubleSpinBox()
        self.timeout_input.setRange(1, 600)
        self.timeout_input.setDecimals(0)
        self.timeout_input.setSuffix(" 秒")
        self.timeout_input.setMinimumWidth(96)
        self.max_tokens_input = QSpinBox()
        self.max_tokens_input.setRange(256, 65536)
        self.max_tokens_input.setSingleStep(512)
        self.max_tokens_input.setMinimumWidth(104)
        self.temperature_input = QDoubleSpinBox()
        self.temperature_input.setRange(0.0, 2.0)
        self.temperature_input.setSingleStep(0.1)
        self.temperature_input.setDecimals(1)
        self.temperature_input.setMinimumWidth(84)
        t_lbl = _lbl("超时")
        limits.addWidget(t_lbl)
        limits.addWidget(self.timeout_input)
        limits.addSpacing(12)
        m_lbl = QLabel("Max tokens")
        m_lbl.setStyleSheet(f"color:{T2}; font-size:12px;")
        limits.addWidget(m_lbl)
        limits.addWidget(self.max_tokens_input)
        limits.addSpacing(12)
        temp_lbl = QLabel("Temperature")
        temp_lbl.setStyleSheet(f"color:{T2}; font-size:12px;")
        limits.addWidget(temp_lbl)
        limits.addWidget(self.temperature_input)
        limits.addStretch(1)
        drawer_l.addLayout(limits)
        self.drawer.hide()
        self.body.addWidget(self.drawer)

        # KPI row + Main 2-column content
        self.status_row = QHBoxLayout()
        self.status_row.setSpacing(14)
        self.body.addLayout(self.status_row)

        self.content = QHBoxLayout()
        self.content.setSpacing(14)
        self.body.addLayout(self.content, 1)

        # Wire signals
        self.save_button.clicked.connect(self._save)
        self.run_button.clicked.connect(self._run)
        self.adv_btn.toggled.connect(self.drawer.setVisible)
        self.provider_seg.changed.connect(self._provider_changed)
        self.model_combo.currentTextChanged.connect(self._mark_dirty)
        self.auto_review.toggled.connect(self._mark_dirty)
        for field in (self.base_url_input, self.fallback_model_input, self.api_key_env_input, self.api_key_input):
            field.textChanged.connect(self._mark_dirty)
        for field in (self.timeout_input, self.max_tokens_input, self.temperature_input):
            field.valueChanged.connect(self._mark_dirty)
        worker.signals.done.connect(self._llm_done)
        worker.signals.error.connect(self._llm_error)
        worker.signals.progress.connect(self._llm_progress)

    def reload(self) -> None:
        self.worker.submit("llm", self.worker.client.llm_status)

    def on_data(self, data: dict[str, Any]) -> None:
        self._status = data
        providers = data.get("providers") or {}
        active_provider = str(data.get("active_provider") or "magpie")
        if not self._local_dirty:
            self._syncing = True
            self.provider_seg.select(active_provider, emit=False)
            self._syncing = False
            self._apply_provider(active_provider, providers.get(active_provider) or {})
            self._syncing = True
            self.auto_review.setChecked(bool(data.get("auto_review")))
            self._syncing = False

        models = list(data.get("models") or [])
        clear_layout(self.status_row)
        clear_layout(self.content)

        models_error = str(data.get("models_error") or "")
        provider_config = (
            providers.get(active_provider)
            or providers.get(self.provider_seg.current_key())
            or {}
        )
        provider_label = str(data.get("provider_label") or active_provider)
        configured = bool(provider_config.get("base_url") and provider_config.get("model"))
        if not configured:
            provider_state, provider_color = "NEEDS CONFIG", WARN
        elif models_error:
            provider_state, provider_color = "READY", AMBER_HI
        else:
            provider_state, provider_color = "ONLINE", DN

        latest = data.get("latest") or {}
        analysis = latest.get("analysis") or {}
        market = analysis.get("market_regime") or {}
        regime = str(market.get("label") or "")
        regime_label, regime_color, regime_tag_var = {
            "risk_on": ("RISK ON", UP, "up"),
            "neutral": ("NEUTRAL", AMBER_HI, "am"),
            "risk_off": ("RISK OFF", DN, "dn"),
        }.get(regime, ("—", T2, "mut"))

        alerts = list(analysis.get("position_alerts") or [])
        recommendations = list(analysis.get("trade_recommendations") or [])

        # 4 KPI Cards
        self.status_row.addWidget(
            KpiCard(
                provider_label,
                provider_state,
                f"{len(models)} 个模型 · {provider_config.get('base_url') or '未配置'}"
                if models
                else f"手动模型 · {provider_config.get('base_url') or '未配置'}",
                value_color=provider_color,
                compact=True,
            ),
            1,
        )
        gen = str(latest.get("generated_at") or "尚无分析").replace("T", " ")[:16]
        self.status_row.addWidget(
            KpiCard("大盘状态", regime_label, gen, value_color=regime_color, compact=True),
            1,
        )
        warn_n = sum(1 for a in alerts if str(a.get("level") or "").upper() in {"CRITICAL", "WARNING"})
        info_n = len(alerts) - warn_n
        self.status_row.addWidget(
            KpiCard(
                "持仓告警",
                str(len(alerts)),
                f"{warn_n} WARNING · {info_n} INFO" if alerts else f"模型 {latest.get('model_used') or '—'}",
                value_color=WARN if warn_n else T1,
                compact=True,
            ),
            1,
        )
        self.status_row.addWidget(
            KpiCard("交易建议", str(len(recommendations)), "仅建议 · 不会自动下单", compact=True),
            1,
        )

        if not latest:
            empty_card = SectionCard("LLM 研判")
            lbl = QLabel("尚无 LLM 分析。选择 Provider、保存配置后点击右上角「手动智能分析」。")
            lbl.setStyleSheet(f"color:{T3}; padding:36px 0;")
            lbl.setAlignment(Qt.AlignCenter)
            empty_card.body.addWidget(lbl)
            self.content.addWidget(empty_card, 1)
            return

        # Left Column: Market Narrative + Data Gaps
        left_card = SectionCard(
            "大盘研判",
            f"{latest.get('model_used') or '—'} · {gen}",
            icon_name="spark",
        )
        left_card.header_layout.insertWidget(2, Tag(regime_label, regime_tag_var))

        browser = QTextBrowser()
        browser.setObjectName("narrative")
        browser.setOpenExternalLinks(False)
        paragraphs = [p.strip() for p in [str(market.get("summary") or ""), str(analysis.get("overall") or "")] if p.strip()]
        html_body = "".join(
            f'<p style="margin:0 0 12px 0; line-height:1.8; color:{T2}; font-size:13px;">{p}</p>'
            for p in paragraphs
        )
        browser.setHtml(html_body or f'<p style="color:{T3};">暂无文字研判。</p>')
        left_card.body.addWidget(browser, 1)

        # Data gaps & warnings bulleted box
        gaps: list[str] = []
        if models_error:
            gaps.append(
                f"第三方 /models 不可用（可手动填模型名）：{models_error}"
                if self.provider_seg.current_key() == "third_party"
                else models_error
            )
        gaps.extend(str(x) for x in (analysis.get("validation_warnings") or []) if x)
        raw_gaps = analysis.get("data_gaps") or (latest.get("context_summary") or {}).get("data_gaps") or []
        gaps.extend(str(x) for x in raw_gaps if x)

        if gaps:
            gap_box = QFrame()
            gap_box.setObjectName("warnBox")
            gl = QVBoxLayout(gap_box)
            gl.setContentsMargins(14, 10, 14, 10)
            gl.setSpacing(6)
            gh = QHBoxLayout()
            gh.setSpacing(6)
            ico = QLabel()
            ico.setPixmap(svg_pixmap("alert", WARN, 13))
            gt = QLabel(f"数据缺口 · {len(gaps)} 项")
            gt.setStyleSheet(f"color:{WARN}; font-size:12px; font-weight:600;")
            gr = QLabel("已在结论中降权")
            gr.setStyleSheet(f"color:{T3}; font-size:11px;")
            gh.addWidget(ico)
            gh.addWidget(gt)
            gh.addStretch(1)
            gh.addWidget(gr)
            gl.addLayout(gh)
            for item in gaps[:6]:
                il = QLabel(f"•  {item}")
                il.setWordWrap(True)
                il.setStyleSheet(f"color:{T2}; font-size:12px;")
                gl.addWidget(il)
            if len(gaps) > 6:
                more = QLabel(f"… 另有 {len(gaps) - 6} 项缺口")
                more.setStyleSheet(f"color:{T3}; font-size:11px;")
                gl.addWidget(more)
            left_card.body.addWidget(gap_box)

        self.content.addWidget(left_card, 1)

        # Right Column: Advice & Alerts Cards
        right_card = SectionCard("交易建议")
        right_card.setFixedWidth(470)
        right_card.header_layout.insertWidget(2, Tag("ADVISORY ONLY", "ol"))

        seg = SegmentedControl(
            [(f"全部 {len(recommendations)}", "all"), (f"告警 {len(alerts)}", "alerts")],
            current=self._adv_filter,
        )
        seg.setFixedHeight(26)
        right_card.add_header_widget(seg)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        cards_host = QWidget()
        cards_lay = QVBoxLayout(cards_host)
        cards_lay.setContentsMargins(0, 0, 4, 0)
        cards_lay.setSpacing(0)
        scroll.setWidget(cards_host)
        right_card.body.setContentsMargins(0, 0, 0, 8)
        right_card.body.addWidget(scroll, 1)

        def render_cards(mode: str) -> None:
            self._adv_filter = mode
            clear_layout(cards_lay)
            items = alerts if mode == "alerts" else recommendations
            if not items:
                el = QLabel("暂无持仓告警" if mode == "alerts" else "暂无交易建议")
                el.setStyleSheet(f"color:{T3}; padding:28px 0;")
                el.setAlignment(Qt.AlignCenter)
                cards_lay.addWidget(el)
                cards_lay.addStretch(1)
                return
            for entry in items:
                cards_lay.addWidget(self._build_advice_row(entry, is_alert=(mode == "alerts")))
            cards_lay.addStretch(1)

        seg.changed.connect(render_cards)
        render_cards(self._adv_filter)
        self.content.addWidget(right_card)

    def _build_advice_row(self, entry: dict[str, Any], *, is_alert: bool) -> QFrame:
        row = QFrame()
        row.setStyleSheet(f"QFrame {{ border-top: 1px solid {LINE}; background: transparent; }}")
        lay = QVBoxLayout(row)
        lay.setContentsMargins(16, 11, 16, 11)
        lay.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(8)
        action = str(entry.get("action") or "").upper() or ("ALERT" if is_alert else "WATCH")
        var = {
            "EXIT": "warn",
            "REDUCE": "am",
            "BUY": "up",
            "HOLD": "vi",
            "WATCH": "info",
        }.get(action, "warn" if is_alert else "mut")
        tag = Tag(action, var)
        tag.setFixedWidth(64)
        top.addWidget(tag)

        nm = QLabel(str(entry.get("name") or entry.get("code") or ""))
        nm.setStyleSheet(f"color:{T1}; font-weight:600; font-size:13px;")
        cd = QLabel(str(entry.get("code") or ""))
        cd.setStyleSheet(f"color:{T3}; font-family:{FONT_MONO}; font-size:11px;")
        top.addWidget(nm)
        top.addWidget(cd)
        top.addStretch(1)

        if is_alert:
            lvl = str(entry.get("level") or "INFO").upper()
            top.addWidget(Tag(lvl, "warn" if lvl in {"CRITICAL", "WARNING"} else "info"))
        else:
            urgency = str(entry.get("urgency") or "").lower()
            u_text = {"high": "高", "medium": "中", "low": "低"}.get(urgency, urgency or "—")
            u_col = WARN if urgency == "high" else T2
            ul = QLabel(f"紧迫 <span style='color:{u_col}'>{u_text}</span>")
            ul.setTextFormat(Qt.RichText)
            ul.setStyleSheet(f"color:{T3}; font-size:11px;")
            top.addWidget(ul)

            conf = entry.get("confidence")
            if conf is not None:
                try:
                    c_pct = float(conf) * 100.0 if float(conf) <= 1.0 else float(conf)
                except (TypeError, ValueError):
                    c_pct = 0.0
                bar = ProgressBar(c_pct, primary_color=T2, height=5)
                bar.setFixedWidth(48)
                top.addWidget(bar)
                cl = QLabel(f"{c_pct:.0f}%")
                cl.setStyleSheet(f"color:{T2}; font-family:{FONT_MONO}; font-size:11px;")
                top.addWidget(cl)
            ratio = entry.get("buy_ratio_pct")
            if ratio is not None and action == "BUY":
                top.addWidget(Tag(f"配仓 {float(ratio):.0f}%", "up"))
        lay.addLayout(top)

        reason = str(entry.get("message") or entry.get("reason") or "").strip()
        if reason:
            rl = QLabel(reason)
            rl.setWordWrap(True)
            rl.setStyleSheet(f"color:{T2}; font-size:12px; padding-left:72px;")
            lay.addWidget(rl)
        return row

    # ------------------------------------------------------------------
    # Config & Execution Logic (preserved verbatim from original LlmPage)
    # ------------------------------------------------------------------
    def _mark_dirty(self, *_args: Any) -> None:
        if not self._syncing:
            self._local_dirty = True

    def _apply_provider(self, provider: str, provider_config: dict[str, Any]) -> None:
        self._syncing = True
        self.model_combo.setEditable(provider == "third_party")
        if provider == "third_party" and self.model_combo.lineEdit() is not None:
            self.model_combo.lineEdit().setPlaceholderText("输入模型名，例如 gpt-4o / deepseek-chat")
        self.third_party_box.setVisible(provider == "third_party")
        if provider == "third_party" and not self.drawer.isVisible():
            self.adv_btn.setChecked(True)
        selected = str(provider_config.get("model") or "")
        models = (
            list(self._status.get("models") or [])
            if self._status.get("active_provider") == provider
            else []
        )
        if provider == "magpie" and not models and selected:
            models = [{"id": selected}]
        ids = [str(item.get("id")) for item in models]
        if ids != self._model_ids or provider == "third_party":
            self._model_ids = ids
            self.model_combo.clear()
            if provider == "magpie":
                for item in models:
                    label = f"{item.get('display_name') or item.get('id')} · {item.get('id')}"
                    self.model_combo.addItem(label, str(item.get("id")))
            index = self.model_combo.findData(selected)
            if index >= 0:
                self.model_combo.setCurrentIndex(index)
            elif selected:
                self.model_combo.setCurrentText(selected)
        if provider == "third_party":
            self.base_url_input.setText(str(provider_config.get("base_url") or ""))
            self.fallback_model_input.setText(str(provider_config.get("fallback_model") or ""))
            self.api_key_env_input.setText(str(provider_config.get("api_key_env") or ""))
            self.api_key_input.clear()
            key_source = str(provider_config.get("api_key_source") or "")
            if key_source == "environment":
                self.third_party_key_status.setText("已配置 · 环境变量优先")
            elif key_source == "config":
                self.third_party_key_status.setText("已配置 · 本机配置文件")
            else:
                self.third_party_key_status.setText("密钥未配置")
        self.timeout_input.setValue(float(provider_config.get("timeout_s") or 90))
        self.max_tokens_input.setValue(int(provider_config.get("max_tokens") or 16384))
        self.temperature_input.setValue(float(provider_config.get("temperature") or 0.0))
        self._syncing = False

    def _provider_changed(self, provider: str) -> None:
        if self._syncing:
            return
        config = (self._status.get("providers") or {}).get(provider) or {}
        self._local_dirty = True
        self._apply_provider(provider, config)

    def _config_body(self) -> dict[str, Any] | None:
        provider = self.provider_seg.current_key()
        model = (
            self.model_combo.currentText().strip()
            if provider == "third_party"
            else str(self.model_combo.currentData() or "")
        )
        if not model:
            self.hint.setText("ERROR · 没有可用模型")
            return None
        body: dict[str, Any] = {
            "provider": provider,
            "model": model,
            "auto_review": self.auto_review.isChecked(),
            "timeout_s": self.timeout_input.value(),
            "max_tokens": self.max_tokens_input.value(),
            "temperature": self.temperature_input.value(),
        }
        if provider == "third_party":
            body.update(
                {
                    "base_url": self.base_url_input.text().strip(),
                    "fallback_model": self.fallback_model_input.text().strip(),
                    "api_key_env": self.api_key_env_input.text().strip(),
                    "api_key": self.api_key_input.text().strip(),
                }
            )
        return body

    def _save(self) -> None:
        body = self._config_body()
        if body is None:
            return
        self.hint.setText("保存 LLM 配置中…")
        self.worker.submit("llm_save", lambda: self.worker.client.llm_save_config(body))

    def _run(self) -> None:
        if self._analysis_running:
            return
        provider = self.provider_seg.current_key()
        active_provider = str(self._status.get("active_provider") or "magpie")
        focus = self.focus_seg.current_key() or "all"
        if self._local_dirty or provider != active_provider:
            body = self._config_body()
            if body is None:
                return
            self._pending_analysis_options = {"model": str(body["model"]), "focus": focus}
            self.run_button.setEnabled(False)
            self.hint.setText("保存当前模型配置，随后开始手动智能分析…")
            self.worker.submit("llm_save", lambda: self.worker.client.llm_save_config(body))
            return
        model = (
            self.model_combo.currentText().strip()
            if provider == "third_party"
            else str(self.model_combo.currentData() or "")
        )
        if not model:
            self.hint.setText("ERROR · 没有可用模型")
            return
        self._launch_manual_analysis(model, focus)

    def _launch_manual_analysis(self, model: str, focus: str) -> None:
        self._analysis_running = True
        self.run_button.setEnabled(False)
        self.hint.setText("手动智能分析中…")
        self.worker.submit_action("llm_analyze", "llm-analyze", {"model": str(model), "focus": focus})

    def _llm_done(self, kind: str, data: Any) -> None:
        if kind == "llm_save":
            self._local_dirty = False
            self._syncing = True
            self.api_key_input.clear()
            self._syncing = False
            pending = self._pending_analysis_options
            self._pending_analysis_options = None
            if pending:
                self._status["active_provider"] = str(
                    (data or {}).get("provider") or self.provider_seg.current_key() or "magpie"
                )
                self.hint.setText("配置已保存，开始手动智能分析…")
                self._launch_manual_analysis(str(pending["model"]), str(pending.get("focus") or "all"))
            else:
                self.hint.setText("Provider 配置已保存")
                self.reload()
        elif kind == "llm_analyze":
            self._analysis_running = False
            self.run_button.setEnabled(True)
            self.hint.setText("分析完成")
            self.reload()

    def _llm_error(self, kind: str, message: str) -> None:
        if kind in {"llm_save", "llm_analyze"}:
            self._pending_analysis_options = None
            self._analysis_running = False
            self.run_button.setEnabled(True)
            self.hint.setText(f"ERROR · {message}")

    def _llm_progress(self, kind: str, message: str) -> None:
        if kind == "llm_analyze":
            self.hint.setText(message)
