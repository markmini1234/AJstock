"""Native PySide6 pages for the positive-bias trading terminal."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from positive_bias.core.primitives import floor_lot
from positive_bias.services.llm import buy_ratio_from_advice
from panel.theme import AMBER_BRIGHT, FG_DIM, GREEN, RED
from panel.widgets import Card, EquityCurve, Page, fmt_num, fmt_signed, make_table, pnl_color


ACTION_LABELS = {
    "buy": "买入",
    "hold": "持有",
    "reduce": "减仓",
    "exit": "出场",
    "watch": "观察",
}


def advice_text(advice: dict[str, Any] | None, fallback: str = "—") -> str:
    if not isinstance(advice, dict):
        return fallback
    action = str(advice.get("action") or "").lower()
    label = ACTION_LABELS.get(action, action.upper() or fallback)
    confidence = advice.get("confidence")
    if confidence is not None:
        try:
            label += f" · {float(confidence):.0%}"
        except (TypeError, ValueError):
            pass
    level = str(advice.get("level") or "").upper()
    if level:
        label = f"{label} · {level}"
    return label


def advice_tip(advice: dict[str, Any] | None) -> str:
    if not isinstance(advice, dict):
        return ""
    parts = [
        str(advice.get("message") or ""),
        str(advice.get("reason") or ""),
        str(advice.get("constraints") or ""),
    ]
    return "\n".join(part for part in parts if part)


def buy_execution(
    plan: dict[str, Any],
    advice: dict[str, Any] | None,
) -> tuple[float, int]:
    ratio = buy_ratio_from_advice(advice, default=0.0)
    planned_quantity = int(plan.get("quantity") or 0)
    return ratio, floor_lot(planned_quantity * ratio, 100)


def plan_execution_status(
    advice: dict[str, Any] | None,
    quantity: int,
) -> str:
    if not advice or advice.get("buy_ratio_pct") is None:
        return "待智能建议"
    if quantity <= 0:
        return "不建议买入"
    return "自动下单"


def clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()
        elif item.layout():
            clear_layout(item.layout())


def metric_card(title: str, value: str, sub: str = "", color: str | None = None) -> Card:
    card = Card(title)
    card.set(value, sub, color)
    return card


class OverviewPage(Page):
    def __init__(self, worker) -> None:
        super().__init__(worker, "数据概览", "信号、TDX 链路与 Paper 账户状态")
        self.own_kinds = {"overview"}

    def reload(self) -> None:
        self.worker.submit_panel("overview")

    def on_data(self, data: dict[str, Any]) -> None:
        clear_layout(self.body)
        summary = data.get("summary") or {}
        paper = data.get("paper") or {}
        tdx = data.get("tdx") or {}
        plan = data.get("plan") or {}
        cards = QHBoxLayout()
        cards.setSpacing(10)
        candidates = int(summary.get("candidates") or 0)
        cards.addWidget(metric_card("今日候选", str(candidates), f"价格信号 {summary.get('signal_passed', 0)}", AMBER_BRIGHT))
        cards.addWidget(metric_card("Paper 权益", fmt_num(paper.get("equity")), f"现金 {fmt_num(paper.get('cash'))}"))
        cards.addWidget(
            metric_card(
                "累计收益",
                fmt_signed(paper.get("total_return_pct"), "%"),
                f"浮盈 {fmt_signed(paper.get('unrealized_pnl'))}",
                pnl_color(paper.get("total_return_pct")),
            )
        )
        online = bool(tdx.get("online"))
        cards.addWidget(
            metric_card(
                "TDX 链路",
                "ONLINE" if online else "OFFLINE",
                f"{fmt_num(tdx.get('latency_ms'), '{:,.1f}')} ms · {tdx.get('url', '')}",
                GREEN if online else RED,
            )
        )
        self.body.addLayout(cards)
        warnings = data.get("warnings") or []
        if warnings:
            warning = QLabel(" · ".join(str(item) for item in warnings))
            warning.setObjectName("warning")
            self.body.addWidget(warning)
        title = QLabel(f"信号带 · {data.get('data_date') or '尚无扫描'}")
        title.setObjectName("pageSub")
        self.body.addWidget(title)
        rows = []
        for item in data.get("signals") or []:
            metrics = (item.get("signal") or {}).get("metrics") or {}
            rows.append(
                [
                    item.get("code", ""),
                    item.get("name", ""),
                    fmt_num(metrics.get("close")),
                    fmt_signed(metrics.get("ma20_bias_pct"), "%"),
                    fmt_signed(metrics.get("ma60_bias_pct"), "%"),
                    fmt_num(metrics.get("amount_ratio")) + "×",
                    fmt_num(metrics.get("avg_amount_20d_yi")) + "亿",
                    fmt_num(item.get("max_entry_price")),
                ]
            )
        table = make_table(
            ["代码", "名称", "收盘", "MA20乖离", "MA60乖离", "成交额量比", "20日均额", "买入上限"],
            rows,
            {
                3: pnl_color,
                4: pnl_color,
            },
            stretch=1,
        )
        self.body.addWidget(table, 1)
        status = QLabel(
            f"Provider: {tdx.get('provider', 'auto')} · "
            f"Route: {' → '.join(tdx.get('route') or [])} · "
            f"计划仓位: {fmt_num((plan.get('ending_gross_exposure_pct') or 0) * 100, '{:,.1f}')}%"
        )
        status.setObjectName("pageSub")
        self.body.addWidget(status)


class LlmPage(Page):
    def __init__(self, worker) -> None:
        super().__init__(
            worker,
            "LLM 智控",
            "Magpie 或第三方 OpenAI 兼容 · 盯盘 / 大盘监控 / Paper 交易建议",
        )
        self.own_kinds = {"llm"}
        self._status: dict[str, Any] = {}
        self._model_ids: list[str] = []
        self._analysis_running = False
        self._syncing = False
        self._local_dirty = False
        self._pending_analysis_options: dict[str, Any] | None = None
        controls = QHBoxLayout()
        self.provider_combo = QComboBox()
        self.provider_combo.setMinimumWidth(170)
        self.provider_combo.addItem("Magpie 路由", "magpie")
        self.provider_combo.addItem("第三方 OpenAI 兼容", "third_party")
        self.model_combo = QComboBox()
        self.model_combo.setMinimumWidth(280)
        self.focus_combo = QComboBox()
        for label, value in (
            ("综合研判", "all"),
            ("持仓盯盘", "watch"),
            ("大盘监控", "market"),
            ("智能交易", "trade"),
        ):
            self.focus_combo.addItem(label, value)
        self.auto_review = QCheckBox("自动复核")
        self.save_button = QPushButton("保存配置")
        self.run_button = QPushButton("手动智能分析")
        self.run_button.setObjectName("primary")
        self.run_button.setToolTip("立即按当前模型分析最新扫描、持仓和买入计划；未保存的配置会先自动保存")
        controls.addWidget(self.provider_combo)
        controls.addWidget(self.model_combo, 1)
        controls.addWidget(self.focus_combo)
        controls.addWidget(self.auto_review)
        controls.addWidget(self.save_button)
        controls.addWidget(self.run_button)
        self.body.addLayout(controls)
        self.third_party_box = QWidget()
        third_party_form = QFormLayout(self.third_party_box)
        third_party_form.setContentsMargins(0, 4, 0, 4)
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
        self.timeout_input = QDoubleSpinBox()
        self.timeout_input.setRange(1, 600)
        self.timeout_input.setDecimals(0)
        self.timeout_input.setSuffix(" 秒")
        self.max_tokens_input = QSpinBox()
        self.max_tokens_input.setRange(256, 65536)
        self.max_tokens_input.setSingleStep(512)
        self.temperature_input = QDoubleSpinBox()
        self.temperature_input.setRange(0.0, 2.0)
        self.temperature_input.setSingleStep(0.1)
        self.temperature_input.setDecimals(1)
        third_party_form.addRow("Base URL", self.base_url_input)
        third_party_form.addRow("备用模型", self.fallback_model_input)
        third_party_form.addRow("Key 环境变量", self.api_key_env_input)
        third_party_form.addRow("API Key", self.api_key_input)
        limits = QHBoxLayout()
        limits.addWidget(QLabel("分析参数"))
        limits.addSpacing(8)
        limits.addWidget(QLabel("超时"))
        limits.addWidget(self.timeout_input)
        limits.addSpacing(12)
        limits.addWidget(QLabel("Max tokens"))
        limits.addWidget(self.max_tokens_input)
        limits.addSpacing(12)
        limits.addWidget(QLabel("Temperature"))
        limits.addWidget(self.temperature_input)
        limits.addStretch(1)
        third_party_form.addRow("鉴权状态", self.third_party_key_status)
        self.third_party_box.hide()
        self.body.addWidget(self.third_party_box)
        self.body.addLayout(limits)
        self.status_row = QHBoxLayout()
        self.body.addLayout(self.status_row)
        self.warning = QLabel("")
        self.warning.setObjectName("warning")
        self.warning.setWordWrap(True)
        self.warning.hide()
        self.body.addWidget(self.warning)
        self.content = QVBoxLayout()
        self.body.addLayout(self.content, 1)
        self.save_button.clicked.connect(self._save)
        self.run_button.clicked.connect(self._run)
        self.provider_combo.currentIndexChanged.connect(self._provider_changed)
        self.model_combo.currentTextChanged.connect(self._mark_dirty)
        self.auto_review.toggled.connect(self._mark_dirty)
        for field in (
            self.base_url_input,
            self.fallback_model_input,
            self.api_key_env_input,
            self.api_key_input,
        ):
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
            self.provider_combo.setCurrentIndex(
                max(0, self.provider_combo.findData(active_provider))
            )
            self._syncing = False
            self._apply_provider(
                active_provider,
                providers.get(active_provider) or {},
            )
        models = list(data.get("models") or [])
        if not self._local_dirty:
            self._syncing = True
            self.auto_review.setChecked(bool(data.get("auto_review")))
            self._syncing = False
        clear_layout(self.status_row)
        clear_layout(self.content)
        models_error = str(data.get("models_error") or "")
        provider_config = (
            providers.get(active_provider)
            or providers.get(str(self.provider_combo.currentData()))
            or {}
        )
        provider_label = str(data.get("provider_label") or active_provider)
        configured = bool(
            provider_config.get("base_url") and provider_config.get("model")
        )
        if not configured:
            provider_state = "NEEDS CONFIG"
            provider_color = RED
        elif models_error:
            provider_state = "READY"
            provider_color = AMBER_BRIGHT
        else:
            provider_state = "ONLINE"
            provider_color = GREEN
        latest = data.get("latest") or {}
        analysis = latest.get("analysis") or {}
        regime = (analysis.get("market_regime") or {}).get("label") or "—"
        regime_label = {
            "risk_on": "RISK ON",
            "neutral": "NEUTRAL",
            "risk_off": "RISK OFF",
        }.get(regime, regime)
        self.status_row.addWidget(
            metric_card(
                provider_label,
                provider_state,
                (
                    f"{len(models)} 个可选模型 · {provider_config.get('base_url') or '未配置地址'}"
                    if models
                    else f"手动模型 · {provider_config.get('base_url') or '未配置地址'}"
                ),
                provider_color,
            )
        )
        self.status_row.addWidget(
            metric_card(
                "大盘状态",
                regime_label,
                str(latest.get("generated_at") or "尚无分析"),
                RED if regime == "risk_on" else GREEN if regime == "risk_off" else AMBER_BRIGHT,
            )
        )
        self.status_row.addWidget(
            metric_card(
                "持仓告警",
                str(len(analysis.get("position_alerts") or [])),
                f"模型 {latest.get('model_used') or '—'}",
            )
        )
        self.status_row.addWidget(
            metric_card(
                "交易建议",
                str(len(analysis.get("trade_recommendations") or [])),
                "仅建议 · 不会自动下单",
            )
        )
        if models_error and str(self.provider_combo.currentData()) == "third_party":
            warning_text = (
                "第三方 /models 不可用（模型名可手动填写，不影响调用）: "
                + models_error
            )
        else:
            warning_text = models_error
        warning_text = "; ".join(
            filter(None, [warning_text, *list(analysis.get("validation_warnings") or [])])
        )
        gaps = analysis.get("data_gaps") or (latest.get("context_summary") or {}).get("data_gaps") or []
        if gaps:
            warning_text = "; ".join(filter(None, [warning_text, *gaps]))
        self.warning.setText(warning_text)
        self.warning.setVisible(bool(warning_text))
        if not latest:
            empty = QLabel("尚无 LLM 分析。选择 Provider、保存配置后运行一次综合研判。")
            empty.setObjectName("pageSub")
            self.content.addWidget(empty)
            self.content.addStretch(1)
            return
        market = analysis.get("market_regime") or {}
        narrative = QPlainTextEdit()
        narrative.setReadOnly(True)
        narrative.setMaximumHeight(118)
        narrative.setPlainText(
            f"{market.get('summary') or ''}\n\n{analysis.get('overall') or ''}".strip()
        )
        self.content.addWidget(narrative)
        alerts = analysis.get("position_alerts") or []
        alerts_title = QLabel(f"持仓告警 · {len(alerts)}")
        alerts_title.setObjectName("cardTitle")
        self.content.addWidget(alerts_title)
        alert_table = make_table(
            ["级别", "代码", "名称", "动作", "说明"],
            [
                [
                    str(item.get("level") or "").upper(),
                    item.get("code", ""),
                    item.get("name", ""),
                    item.get("action", ""),
                    item.get("message", ""),
                ]
                for item in alerts
            ],
            {0: lambda value: RED if value == "CRITICAL" else AMBER_BRIGHT if value == "WARNING" else FG_DIM},
            stretch=4,
        )
        alert_table.setMaximumHeight(145)
        self.content.addWidget(alert_table)
        recommendations = analysis.get("trade_recommendations") or []
        recommendations_title = QLabel(f"智能交易建议 · {len(recommendations)} · ADVISORY ONLY")
        recommendations_title.setObjectName("cardTitle")
        self.content.addWidget(recommendations_title)
        recommendation_table = make_table(
            ["代码", "名称", "动作", "紧迫度", "置信度", "买入比例", "理由"],
            [
                [
                    item.get("code", ""),
                    item.get("name", ""),
                    str(item.get("action") or "").upper(),
                    item.get("urgency", ""),
                    fmt_num(item.get("confidence"), "{:.0%}") if item.get("confidence") is not None else "—",
                    fmt_num(item.get("buy_ratio_pct")) + "%"
                    if item.get("buy_ratio_pct") is not None
                    else "—",
                    item.get("reason", ""),
                ]
                for item in recommendations
            ],
            stretch=6,
        )
        recommendation_table.setMinimumHeight(190)
        self.content.addWidget(recommendation_table, 1)

    def _mark_dirty(self, *_args: Any) -> None:
        if not self._syncing:
            self._local_dirty = True

    def _apply_provider(
        self,
        provider: str,
        provider_config: dict[str, Any],
    ) -> None:
        self._syncing = True
        self.model_combo.setEditable(provider == "third_party")
        self.third_party_box.setVisible(provider == "third_party")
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
                    label = (
                        f"{item.get('display_name') or item.get('id')} · "
                        f"{item.get('id')}"
                    )
                    self.model_combo.addItem(label, str(item.get("id")))
            index = self.model_combo.findData(selected)
            if index >= 0:
                self.model_combo.setCurrentIndex(index)
            elif selected:
                self.model_combo.setCurrentText(selected)
        if provider == "third_party":
            self.base_url_input.setText(str(provider_config.get("base_url") or ""))
            self.fallback_model_input.setText(
                str(provider_config.get("fallback_model") or "")
            )
            self.api_key_env_input.setText(
                str(provider_config.get("api_key_env") or "")
            )
            self.api_key_input.clear()
            key_source = str(provider_config.get("api_key_source") or "")
            if key_source == "environment":
                self.third_party_key_status.setText("已配置 · 环境变量优先")
            elif key_source == "config":
                self.third_party_key_status.setText("已配置 · 本机配置文件")
            else:
                self.third_party_key_status.setText("密钥未配置")
        self.timeout_input.setValue(float(provider_config.get("timeout_s") or 90))
        self.max_tokens_input.setValue(
            int(provider_config.get("max_tokens") or 16384)
        )
        self.temperature_input.setValue(
            float(provider_config.get("temperature") or 0.0)
        )
        self._syncing = False

    def _provider_changed(self) -> None:
        if self._syncing:
            return
        provider = str(self.provider_combo.currentData() or "magpie")
        config = (
            (self._status.get("providers") or {}).get(provider) or {}
        )
        self._local_dirty = True
        self._apply_provider(provider, config)

    def _config_body(self) -> dict[str, Any] | None:
        provider = str(self.provider_combo.currentData() or "")
        model = (
            self.model_combo.currentText().strip()
            if provider == "third_party"
            else str(self.model_combo.currentData() or "")
        )
        if not model:
            self.hint.setText("ERROR · 没有可用模型")
            return None
        body = {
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
        self.worker.submit(
            "llm_save",
            lambda: self.worker.client.llm_save_config(body),
        )

    def _run(self) -> None:
        if self._analysis_running:
            return
        provider = str(self.provider_combo.currentData() or "")
        active_provider = str(self._status.get("active_provider") or "magpie")
        if self._local_dirty or provider != active_provider:
            body = self._config_body()
            if body is None:
                return
            self._pending_analysis_options = {
                "model": str(body["model"]),
                "focus": str(self.focus_combo.currentData() or "all"),
            }
            self.run_button.setEnabled(False)
            self.hint.setText("保存当前模型配置，随后开始手动智能分析…")
            self.worker.submit(
                "llm_save",
                lambda: self.worker.client.llm_save_config(body),
            )
            return
        model = (
            self.model_combo.currentText().strip()
            if provider == "third_party"
            else str(self.model_combo.currentData() or "")
        )
        if not model:
            self.hint.setText("ERROR · 没有可用模型")
            return
        self._launch_manual_analysis(
            model,
            str(self.focus_combo.currentData() or "all"),
        )

    def _launch_manual_analysis(self, model: str, focus: str) -> None:
        self._analysis_running = True
        self.run_button.setEnabled(False)
        self.hint.setText("手动智能分析中…")
        options = {
            "model": str(model),
            "focus": focus,
        }
        self.worker.submit_action("llm_analyze", "llm-analyze", options)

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
                    (data or {}).get("provider")
                    or self.provider_combo.currentData()
                    or "magpie"
                )
                self.hint.setText("配置已保存，开始手动智能分析…")
                self._launch_manual_analysis(
                    str(pending["model"]),
                    str(pending.get("focus") or "all"),
                )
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


class SignalsPage(Page):
    def __init__(self, worker) -> None:
        super().__init__(worker, "正乖离信号", "MA20/MA60、成交额量比、趋势与高位确认")
        self.own_kinds = {"signals"}
        self._signals: list[dict[str, Any]] = []
        self._plans_by_code: dict[str, dict[str, Any]] = {}
        self._held_codes: set[str] = set()
        self._advice: dict[str, dict[str, Any]] = {}

    def reload(self) -> None:
        self.worker.submit_panel("signals")

    def on_data(self, data: dict[str, Any]) -> None:
        clear_layout(self.body)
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
        self._advice = (data.get("llm") or {}).get("trade_advice") or {}
        rows = []
        for item in self._signals:
            signal = item.get("signal") or {}
            metrics = signal.get("metrics") or {}
            filters = item.get("filters") or {}
            code = str(item.get("code") or "")
            item_advice = self._advice.get(code)
            plan = self._plans_by_code.get(code)
            _ratio, quantity = buy_execution(plan or {}, item_advice)
            execution = (
                "已持有"
                if code in self._held_codes
                else plan_execution_status(item_advice, quantity)
                if plan
                else "无计划"
            )
            rows.append(
                [
                    code,
                    item.get("name", ""),
                    signal.get("signal_date", ""),
                    fmt_num(metrics.get("close")),
                    fmt_signed(metrics.get("ma20_bias_pct"), "%"),
                    fmt_signed(metrics.get("ma60_bias_pct"), "%"),
                    fmt_num(metrics.get("amount_ratio")) + "×",
                    fmt_num(metrics.get("avg_amount_20d_yi")) + "亿",
                    "通过" if filters.get("passed") else "否决",
                    "是" if metrics.get("fast_bias_signal") else "否",
                    "是" if metrics.get("slow_bias_signal") else "否",
                    advice_text(item_advice, "待分析"),
                    execution,
                ]
            )
        table = make_table(
            [
                "代码",
                "名称",
                "信号日",
                "收盘",
                "MA20",
                "MA60",
                "量比",
                "20日均额",
                "过滤",
                "MA20触发",
                "MA60触发",
                "智能判断",
                "执行方式",
            ],
            rows,
            {4: pnl_color, 5: pnl_color},
            stretch=1,
        )
        for row, item in enumerate(self._signals):
            code = str(item.get("code") or "")
            item_advice = self._advice.get(code)
            advice_item = table.item(row, 11)
            if advice_item is not None:
                advice_item.setToolTip(advice_tip(item_advice))
            plan = self._plans_by_code.get(code)
            ratio, quantity = buy_execution(plan or {}, item_advice)
            execution_item = table.item(row, 12)
            if execution_item is not None and plan:
                execution_item.setToolTip(
                    f"计划 {int(plan.get('quantity') or 0):,} 股 × "
                    f"买入比例 {ratio:.0%} = {quantity:,} 股"
                )
        self.body.addWidget(table, 1)
        llm = data.get("llm") or {}
        self.hint.setText(
            f"智能判断 {llm.get('model_used') or '未运行'} · "
            f"{llm.get('generated_at') or '尚无分析'}"
        )

class PlanPage(Page):
    def __init__(self, worker) -> None:
        super().__init__(
            worker,
            "次日自动执行",
            "智能配仓 · 下一交易日 09:31—10:00 自动提交 Paper 订单",
        )
        self.own_kinds = {"plan"}
        self._plans: list[dict[str, Any]] = []
        self._held_codes: set[str] = set()
        self._advice: dict[str, dict[str, Any]] = {}
        self._table = None
        self.worker.signals.done.connect(self._extra_done)

    def _extra_done(self, kind: str, data: Any) -> None:
        if kind in {"paper_buy", "auto_buy"}:
            self.reload()

    def reload(self) -> None:
        self.worker.submit_panel("plan")

    def on_data(self, data: dict[str, Any]) -> None:
        if self._table is not None:
            self._table.deleteLater()
        plan = data.get("plan") or {}
        self._plans = list(plan.get("plans") or [])
        self._held_codes = {
            str(item.get("code"))
            for item in ((data.get("paper") or {}).get("positions") or [])
            if isinstance(item, dict) and item.get("code")
        }
        self._advice = (data.get("llm") or {}).get("trade_advice") or {}
        rows = []
        for item in self._plans:
            code = str(item.get("code") or "")
            advice = self._advice.get(code)
            ratio, quantity = buy_execution(item, advice)
            position_pct = float(item.get("position_pct") or 0.0)
            held = code in self._held_codes
            rows.append(
                [
                    code,
                    item.get("name", ""),
                    fmt_num(item.get("signal_price")),
                    fmt_num(item.get("max_entry_price")),
                    fmt_num(item.get("quantity"), "{:,.0f}"),
                    fmt_num(position_pct * 100) + "%",
                    fmt_num(ratio * 100) + "%",
                    fmt_num(quantity, "{:,.0f}"),
                    fmt_num(position_pct * ratio * 100) + "%",
                    "已持有" if held else plan_execution_status(advice, quantity),
                ]
            )
        self._table = make_table(
            [
                "代码",
                "名称",
                "信号价",
                "最高买入",
                "计划数量",
                "单票计划",
                "买入比例",
                "本次数量",
                "实际仓位",
                "状态",
            ],
            rows,
            stretch=1,
        )
        for row, item in enumerate(self._plans):
            code = str(item.get("code") or "")
            advice = self._advice.get(code)
            advice_item = self._table.item(row, 6)
            if advice_item is not None:
                advice_item.setToolTip(advice_tip(advice))
        self.body.addWidget(self._table, 1)
        self.hint.setText(
            f"{len(rows)} 笔计划 · 计划后仓位 "
            f"{fmt_num((plan.get('ending_gross_exposure_pct') or 0) * 100, '{:,.1f}')}% · "
            f"LLM {(data.get('llm') or {}).get('model_used') or '未运行'}"
        )


class PositionsPage(Page):
    def __init__(self, worker) -> None:
        super().__init__(worker, "持仓 · 止损线", "成交、实时盈亏、持股天数与分层止损")
        self.own_kinds = {"positions"}
        self._positions: list[dict[str, Any]] = []
        self._closed: list[dict[str, Any]] = []
        self._alerts: dict[str, dict[str, Any]] = {}
        self._trade_advice: dict[str, dict[str, Any]] = {}
        self._table = None
        self.worker.signals.done.connect(self._extra_done)

    def _extra_done(self, kind: str, data: Any) -> None:
        if kind == "paper_sell":
            self.reload()

    def reload(self) -> None:
        self.worker.submit_panel("positions")

    def on_data(self, data: dict[str, Any]) -> None:
        clear_layout(self.body)
        self._positions = list((data.get("paper") or {}).get("positions") or [])
        self._closed = list((data.get("paper") or {}).get("closed") or [])
        llm = data.get("llm") or {}
        self._alerts = llm.get("position_alerts") or {}
        self._trade_advice = llm.get("trade_advice") or {}
        paper = data.get("paper") or {}
        actions = QHBoxLayout()
        self.sell_button = QPushButton("卖出选中持仓")
        self.sell_button.clicked.connect(self._sell)
        actions.addWidget(self.sell_button)
        actions.addStretch(1)
        self.body.addLayout(actions)
        floating = float(paper.get("unrealized_pnl") or 0.0)
        positions = len(self._positions)
        self.hint.setText(
            f"浮动盈亏 {floating:+,.2f} · 持仓 {positions} 只 · "
            f"现价来源：TDX 实时行情 · "
            f"LLM {(data.get('llm') or {}).get('model_used') or '未运行'}"
        )
        rows = []
        for item in self._positions:
            rows.append(
                [
                    item.get("code", ""),
                    item.get("name", ""),
                    fmt_num(item.get("quantity"), "{:,.0f}"),
                    fmt_num(item.get("entry_price")),
                    fmt_num(item.get("last_price")),
                    fmt_signed(item.get("pnl_amount")),
                    fmt_signed(item.get("pnl_pct"), "%"),
                    fmt_num(item.get("market_value")),
                    "正乖离",
                    f"{item.get('held_trading_days', '—')} / 10 日",
                    f"{fmt_num(item.get('stop_price'))} (-6%)",
                    item.get("entry_date", ""),
                    "持有",
                    self._position_advice(item),
                ]
            )
        for item in self._closed:
            rows.append(
                [
                    item.get("code", ""),
                    item.get("name", ""),
                    fmt_num(item.get("quantity"), "{:,.0f}"),
                    fmt_num(item.get("entry_price")),
                    fmt_num(item.get("exit_price")),
                    fmt_signed(item.get("pnl_amount")),
                    fmt_signed(item.get("pnl_pct"), "%"),
                    fmt_num(float(item.get("exit_price") or 0) * int(item.get("quantity") or 0)),
                    "—",
                    "—",
                    "—",
                    item.get("entry_date", ""),
                    "部分卖出"
                    if int(item.get("remaining_quantity") or 0) > 0
                    else "已平仓",
                    "—",
                ]
            )
        self._table = make_table(
            [
                "代码",
                "名称",
                "数量",
                "入场价",
                "现价/卖价",
                "浮动盈亏",
                "盈亏%",
                "市值",
                "类型",
                "持股天数",
                "止损线",
                "入场日",
                "状态",
                "智能判断",
                "执行",
            ],
            rows,
            {5: pnl_color, 6: pnl_color},
            stretch=1,
        )
        for row, item in enumerate(self._positions):
            code = str(item.get("code") or "")
            advice = self._alerts.get(code) or self._trade_advice.get(code)
            advice_item = self._table.item(row, 13)
            if advice_item is not None:
                advice_item.setToolTip(advice_tip(advice))
            action = str((advice or {}).get("action") or "").lower()
            self.set_row_button(
                self._table,
                row,
                "卖出",
                lambda code=code: self._sell_code(code),
                tooltip="按当前价记录 Paper 卖出，可选择 1/2、1/3、1/4 或全部",
            )
        self.body.addWidget(self._table, 3)
        stops_label = QLabel("止损线（正乖离策略：统一硬止损 -6%）")
        stops_label.setObjectName("pageSub")
        self.body.addWidget(stops_label)
        stop_rows = [
            [
                item.get("code", ""),
                item.get("name", ""),
                fmt_num(item.get("quantity"), "{:,.0f}"),
                fmt_num(item.get("entry_price")),
                fmt_num(item.get("stop_price")),
                "-6%",
            ]
            for item in self._positions
        ]
        stops_table = make_table(
            ["代码", "名称", "数量", "入场价", "止损价", "止损%"],
            stop_rows,
            stretch=1,
        )
        self.body.addWidget(stops_table, 1)

    def _sell(self) -> None:
        if self._table is None or not self._positions:
            QMessageBox.information(self, "Paper 卖出", "当前没有持仓")
            return
        row = self._table.currentRow()
        if row < 0 or row >= len(self._positions):
            QMessageBox.information(self, "Paper 卖出", "请先选中一条持仓")
            return
        self._sell_code(str(self._positions[row].get("code") or ""))

    def _sell_code(self, code: str) -> None:
        item = next(
            (value for value in self._positions if str(value.get("code") or "") == code),
            None,
        )
        if item is None:
            QMessageBox.information(self, "Paper 卖出", "当前没有这条持仓")
            return
        advice = self._alerts.get(code) or self._trade_advice.get(code) or {}
        default_ratio = "1/2" if str(advice.get("action") or "").lower() == "reduce" else "全部"
        held_quantity = int(item.get("quantity") or 0)
        lot_size = 100

        dialog = QDialog(self)
        dialog.setWindowTitle("记录 Paper 卖出")
        form = QFormLayout(dialog)
        form.addRow(
            QLabel(
                f"{item.get('name') or code} · 当前持仓 {held_quantity:,} 股"
            )
        )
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
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel,
            parent=dialog,
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("确认卖出")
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

    def _position_advice(self, item: dict[str, Any]) -> str:
        code = str(item.get("code") or "")
        advice = self._alerts.get(code) or self._trade_advice.get(code)
        if advice:
            return advice_text(advice, "待分析")
        if item.get("exit_signal"):
            return "出场 · 规则触发"
        return "持有 · 待分析"


class BacktestPage(Page):
    def __init__(self, worker) -> None:
        super().__init__(worker, "策略回测", "次日开盘追价上限、组合仓位与完整出场链")
        self.own_kinds = {"backtest"}
        self.curve = EquityCurve()
        self.metrics_row = QHBoxLayout()
        self.body.addLayout(self.metrics_row)
        self.body.addWidget(self.curve, 1)
        self.trades_host = QVBoxLayout()
        self.body.addLayout(self.trades_host)

    def reload(self) -> None:
        self.worker.submit_panel("backtest")

    def on_data(self, data: dict[str, Any]) -> None:
        clear_layout(self.metrics_row)
        clear_layout(self.trades_host)
        backtest = data.get("backtest") or {}
        metrics = backtest.get("metrics") or {}
        self.curve.set_points(backtest.get("equity_curve"))
        for title, value, color in [
            ("总收益", fmt_signed(metrics.get("total_return_pct"), "%"), pnl_color(metrics.get("total_return_pct"))),
            ("胜率", fmt_num(metrics.get("win_rate_pct")) + "%", None),
            ("盈亏比", fmt_num(metrics.get("profit_factor")), None),
            ("最大回撤", fmt_num(metrics.get("max_drawdown_pct")) + "%", RED),
            ("交易数", fmt_num(metrics.get("trades"), "{:,.0f}"), None),
        ]:
            self.metrics_row.addWidget(metric_card(title, value, color=color))
        rows = [
            [
                item.get("code", ""),
                item.get("name", ""),
                item.get("entry_date", ""),
                item.get("exit_date", ""),
                fmt_num(item.get("entry_price")),
                fmt_num(item.get("exit_price")),
                fmt_signed(item.get("net_pnl")),
                fmt_signed(item.get("net_return_pct"), "%"),
                item.get("reason", ""),
            ]
            for item in backtest.get("trades") or []
        ]
        table = make_table(
            ["代码", "名称", "入场", "出场", "买入价", "卖出价", "净盈亏", "收益%", "原因"],
            rows,
            {6: pnl_color, 7: pnl_color},
            stretch=1,
        )
        table.setMaximumHeight(220)
        self.trades_host.addWidget(table)


class TdxPage(Page):
    def __init__(self, worker) -> None:
        super().__init__(worker, "TDX 数据链路", "本地行情服务、前复权、实时报价与降级顺序")
        self.own_kinds = {"tdx"}

    def reload(self) -> None:
        self.worker.submit_panel("tdx")

    def on_data(self, data: dict[str, Any]) -> None:
        clear_layout(self.body)
        tdx = data.get("tdx") or {}
        sample = tdx.get("sample") or {}
        online = bool(tdx.get("online"))
        cards = QHBoxLayout()
        cards.addWidget(metric_card("服务状态", "ONLINE" if online else "OFFLINE", tdx.get("url", ""), GREEN if online else RED))
        cards.addWidget(metric_card("健康延迟", f"{fmt_num(tdx.get('latency_ms'), '{:,.1f}')} ms", "health + quote"))
        cards.addWidget(metric_card("报价样本", sample.get("code", "—"), f"{fmt_num(sample.get('price'), '{:,.3f}')} · {fmt_signed(sample.get('pct_change'), '%')}", pnl_color(sample.get("pct_change"))))
        cards.addWidget(metric_card("行情路由", " → ".join(tdx.get("route") or []), tdx.get("provider", "auto")))
        self.body.addLayout(cards)
        grid = QGridLayout()
        details = [
            ("Endpoint", tdx.get("url")),
            ("名称", sample.get("code")),
            ("现价", sample.get("price")),
            ("今开", sample.get("open")),
            ("最高", sample.get("high")),
            ("最低", sample.get("low")),
            ("昨收", sample.get("prev_close")),
            ("成交额(元)", sample.get("amount")),
            ("成交量(手)", sample.get("volume")),
            ("成交额口径", "TDX reported"),
            ("复权方式", "gbbq affine / qfq"),
            ("错误", tdx.get("error") or "无"),
        ]
        for index, (key, value) in enumerate(details):
            key_label = QLabel(key)
            key_label.setObjectName("cardTitle")
            value_label = QLabel("—" if value in (None, "") else str(value))
            grid.addWidget(key_label, index, 0)
            grid.addWidget(value_label, index, 1)
        grid.setColumnStretch(1, 1)
        self.body.addLayout(grid)
        self.body.addStretch(1)


class ActionsPage(Page):
    def __init__(self, worker) -> None:
        super().__init__(worker, "动作执行", "后台扫描、计划与样本回测；不会提交真实订单")
        self.own_kinds = {"action_scan", "action_plan", "action_backtest"}
        buttons = QHBoxLayout()
        scan = QPushButton("运行收盘扫描")
        scan.setObjectName("primary")
        plan = QPushButton("生成买入计划")
        backtest = QPushButton("运行样本回测")
        buttons.addWidget(scan)
        buttons.addWidget(plan)
        buttons.addWidget(backtest)
        buttons.addStretch(1)
        self.body.addLayout(buttons)
        self.log = QLabel("选择动作开始。")
        self.log.setObjectName("pageSub")
        self.log.setWordWrap(True)
        self.body.addWidget(self.log)
        self.body.addStretch(1)
        scan.clicked.connect(lambda: self._run("scan", {"workers": 8}))
        plan.clicked.connect(lambda: self._run("plan", {}))
        backtest.clicked.connect(lambda: self._run("backtest", {"sample": 30, "start": "2024-01-01"}))
        worker.signals.progress.connect(self._progress)
        worker.signals.done.connect(self._done)

    def reload(self) -> None:
        pass

    def _run(self, action: str, options: dict[str, Any]) -> None:
        self.log.setText(f"启动 {action}…")
        self.worker.submit_action(f"action_{action}", action, options)

    def _progress(self, kind: str, message: str) -> None:
        if kind.startswith("action_"):
            self.log.setText(message)

    def _done(self, kind: str, data: Any) -> None:
        if kind.startswith("action_"):
            self.log.setText(f"完成 · {data}")


class LogsPage(Page):
    def __init__(self, worker) -> None:
        super().__init__(worker, "决策日志", "通过、否决及其当时阈值和指标")
        self.own_kinds = {"logs"}

    def reload(self) -> None:
        self.worker.submit_panel("logs")

    def on_data(self, data: dict[str, Any]) -> None:
        clear_layout(self.body)
        rows = []
        for item in data.get("decisions") or []:
            metrics = item.get("metrics") or {}
            rows.append(
                [
                    str(item.get("ts") or "").replace("T", " ")[:19],
                    item.get("code", ""),
                    item.get("name", ""),
                    "通过" if item.get("passed") else "否决",
                    "; ".join(item.get("reasons") or []) or "—",
                    fmt_signed(metrics.get("ma20_bias_pct"), "%"),
                    fmt_num(metrics.get("amount_ratio")) + "×",
                ]
            )
        table = make_table(
            ["时间", "代码", "名称", "结果", "原因", "MA20乖离", "量比"],
            rows,
            stretch=4,
        )
        self.body.addWidget(table, 1)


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
        table = make_table(
            ["日期", "代码", "名称", "收盘", "MA20", "MA60", "量比", "20日均额", "状态", "原因"],
            rows,
            {4: pnl_color, 5: pnl_color},
            stretch=9,
        )
        self.body.addWidget(table, 1)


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
        pending_label = QLabel(f"自动下单计划 · {len(plans)}")
        pending_label.setObjectName("pageSub")
        self.body.addWidget(pending_label)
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
        self.body.addWidget(
            make_table(
                [
                    "信号日",
                    "代码",
                    "名称",
                    "方向",
                    "限价",
                    "计划数量",
                    "买入比例",
                    "本次数量",
                    "实际仓位",
                    "状态",
                ],
                pending_rows,
                stretch=2,
            ),
            2,
        )
        closed = (data.get("paper") or {}).get("closed") or []
        closed_label = QLabel(f"已成交/已平仓 · {len(closed)}")
        closed_label.setObjectName("pageSub")
        self.body.addWidget(closed_label)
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
        self.body.addWidget(
            make_table(
                ["日期", "代码", "名称", "方向", "成交价", "数量", "盈亏", "原因"],
                closed_rows,
                {6: pnl_color},
                stretch=2,
            ),
            1,
        )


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
                rows.append(
                    [event_date, item.get("code", ""), item.get("name", ""), "财报", "观察"]
                )
            for event_date in events.get("ex_dividend_dates") or []:
                rows.append(
                    [event_date, item.get("code", ""), item.get("name", ""), "除权除息", "观察"]
                )
            for event in events.get("risk_events") or []:
                rows.append(
                    [
                        event.get("date", ""),
                        item.get("code", ""),
                        item.get("name", ""),
                        "重大风险",
                        event.get("title", ""),
                    ]
                )
        rows.sort(key=lambda row: str(row[0]), reverse=True)
        table = make_table(
            ["日期", "代码", "名称", "类型", "内容"],
            rows,
            stretch=4,
        )
        self.body.addWidget(table, 1)


class AutoPage(Page):
    def _exit_windows() -> list[tuple[str, str, str]]:
        values = []
        for minutes in range(9 * 60 + 35, 14 * 60 + 51, 15):
            if 11 * 60 + 30 < minutes < 13 * 60:
                continue
            values.append(
                (
                    f"{minutes // 60:02d}:{minutes % 60:02d}",
                    "Paper 出场监控",
                    "exit",
                )
            )
        return values

    SCHEDULE = [
        ("09:31—10:00", "Paper 开盘买入监控（每分钟）", "buy_window"),
        *_exit_windows(),
        ("10:05", "LLM 盘中复核", "llm"),
        ("11:05", "LLM 盘中复核", "llm"),
        ("13:35", "LLM 盘中复核", "llm"),
        ("14:50", "LLM 收盘前复核", "llm"),
        ("19:00", "最终信号扫描（强制刷新）", "scan"),
        ("19:10", "生成次日买入计划", "plan"),
        ("19:20", "LLM 次日配仓复核", "llm"),
    ]

    def __init__(self, worker) -> None:
        super().__init__(worker, "自动模式", "面板进程内串行调度 · PAPER ONLY · 关闭窗口即停止")
        self.own_kinds = set()
        top = QHBoxLayout()
        self.enabled = QCheckBox("开启自动模式")
        self.trade_day_label = QLabel("交易日调度 · 工作日 / Asia/Shanghai")
        self.trade_day_label.setObjectName("pageSub")
        top.addWidget(self.enabled)
        top.addStretch(1)
        top.addWidget(self.trade_day_label)
        self.body.addLayout(top)
        self.hint.setText(
            "09:31—10:00 每分钟检查 Paper 买入；09:35—14:50 每 15 分钟检查出场；"
            "盘中 4 次 LLM 复核；19:00 最终扫描；19:10 生成计划；19:20 智能配仓"
        )
        self.rows = [
            [time, label, "待开启"] for time, label, _kind in self.SCHEDULE
        ]
        self.status_table = make_table(
            ["时间", "任务", "状态"],
            self.rows,
            stretch=1,
        )
        self.status_table.verticalHeader().setDefaultSectionSize(21)
        self.status_table.setFixedHeight(390)
        self.body.addWidget(self.status_table)
        log_label = QLabel("自动动作日志")
        log_label.setObjectName("cardTitle")
        self.body.addWidget(log_label)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setPlaceholderText("自动模式日志…")
        self.body.addWidget(self.log, 1)
        self._day = ""
        self._status = ["待开启"] * len(self.SCHEDULE)
        self._executed: set[int] = set()
        self._missed: set[int] = set()
        self._queue: list[int] = []
        self._running = False
        self._current_index: int | None = None
        self._last_buy_check = ""
        self._suppress_toggle = False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(20_000)
        self.enabled.toggled.connect(self._toggle)
        worker.signals.progress.connect(self._progress)
        worker.signals.done.connect(self._done)
        worker.signals.error.connect(self._error)
        self._reset_day()

    def reload(self) -> None:
        self._tick()

    def _toggle(self, checked: bool) -> None:
        if self._suppress_toggle:
            return
        if checked:
            answer = QMessageBox.question(
                self,
                "开启自动模式",
                "自动模式会在本面板进程内执行 Paper 买入、出场、扫描和计划。\n"
                "不会连接券商，关闭窗口后立即停止。确定开启？",
                QMessageBox.Yes | QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                self._suppress_toggle = True
                self.enabled.setChecked(False)
                self._suppress_toggle = False
                return
            self.log.appendPlainText(f"[{datetime.now():%H:%M:%S}] 自动模式已开启")
            self._tick()
        else:
            self._queue.clear()
            self.log.appendPlainText(f"[{datetime.now():%H:%M:%S}] 自动模式已关闭")
            for index in range(len(self._status)):
                if self._status[index] == "排队中…":
                    self._set_status(index, "待开启")

    def _reset_day(self) -> None:
        self._day = datetime.now().strftime("%Y-%m-%d")
        self._executed.clear()
        self._missed.clear()
        self._queue.clear()
        self._last_buy_check = ""
        self._status = ["待执行" if datetime.now().weekday() < 5 else "非交易日"] * len(self.SCHEDULE)
        for index, text in enumerate(self._status):
            self._set_status(index, text)

    def _tick(self) -> None:
        now = datetime.now()
        day = now.strftime("%Y-%m-%d")
        if day != self._day:
            self._reset_day()
        if not self.enabled.isChecked() or now.weekday() >= 5:
            return
        current_minutes = now.hour * 60 + now.minute
        buy_index = next(
            index for index, (_hhmm, _label, kind) in enumerate(self.SCHEDULE)
            if kind == "buy_window"
        )
        if buy_index not in self._executed and buy_index not in self._missed:
            if current_minutes > 10 * 60:
                self._missed.add(buy_index)
                self._set_status(buy_index, "买入窗口结束")
            elif current_minutes >= 9 * 60 + 31:
                minute_key = now.strftime("%Y-%m-%d %H:%M")
                if (
                    not self._running
                    and buy_index not in self._queue
                    and minute_key != self._last_buy_check
                ):
                    self._last_buy_check = minute_key
                    self._queue.append(buy_index)
                    self._set_status(buy_index, "监控中…")
        for index, (hhmm, _label, kind) in enumerate(self.SCHEDULE):
            if kind == "buy_window":
                continue
            if index in self._executed or index in self._missed:
                continue
            due_minutes = self._minutes(hhmm)
            if current_minutes < due_minutes:
                continue
            if kind == "exit" and current_minutes > min(due_minutes + 10, 15 * 60):
                self._missed.add(index)
                self._set_status(index, "已错过")
                continue
            if index not in self._queue and self._status[index] not in {"运行中…", "排队中…"}:
                self._queue.append(index)
                self._set_status(index, "排队中…")
        self._pump()

    @staticmethod
    def _minutes(hhmm: str) -> int:
        hour, minute = (int(part) for part in hhmm.split(":", 1))
        return hour * 60 + minute

    def _pump(self) -> None:
        if self._running or not self._queue or not self.enabled.isChecked():
            return
        index = self._queue.pop(0)
        self._running = True
        self._current_index = index
        self._set_status(index, "运行中…")
        _hhmm, label, kind = self.SCHEDULE[index]
        self.log.appendPlainText(f"[{datetime.now():%H:%M:%S}] 启动 · {label}")
        if kind == "buy_window":
            self.worker.submit("auto_buy", self.worker.client.paper_auto_open)
        elif kind == "exit":
            self.worker.submit("auto_exit", self.worker.client.paper_auto_exit)
        elif kind == "llm":
            self.worker.submit_action(
                "auto_llm",
                "llm-analyze",
                {"focus": "all", "automatic": True},
            )
        elif kind == "scan":
            self.worker.submit_action(
                "auto_scan",
                "scan",
                {"workers": 8, "cache_hours": 0},
            )
        else:
            self.worker.submit_action("auto_plan", "plan", {})

    def _set_status(self, row: int, text: str) -> None:
        self._status[row] = text
        self.status_table.item(row, 2).setText(text)

    def _progress(self, kind: str, message: str) -> None:
        if kind.startswith("auto_"):
            self.log.appendPlainText(message)

    def _done(self, kind: str, data: Any) -> None:
        now = datetime.now().strftime("%H:%M:%S")
        mapping = {
            "auto_buy": "Paper 买入",
            "auto_exit": "Paper 出场监控",
            "auto_llm": "LLM 盘中复核",
            "auto_scan": "收盘扫描",
            "auto_plan": "生成计划",
        }
        if kind not in mapping:
            return
        index = self._current_index
        if kind == "auto_buy":
            pending = int((data or {}).get("pending_remaining") or 0)
            retryable = bool((data or {}).get("retryable", pending > 0))
            current_minutes = datetime.now().hour * 60 + datetime.now().minute
            if index is not None:
                if pending <= 0 or not retryable:
                    self._executed.add(index)
                    executed_count = len((data or {}).get("executed") or [])
                    self._set_status(
                        index,
                        f"✓ {now}" if executed_count else "无可执行计划",
                    )
                elif current_minutes > 10 * 60:
                    self._executed.add(index)
                    self._set_status(index, "买入窗口结束")
                else:
                    self._set_status(index, "监控中…")
            self._running = False
            self._current_index = None
            executed_count = len((data or {}).get("executed") or [])
            self.log.appendPlainText(
                f"[{now}] Paper 买入监控：成交 {executed_count}，"
                f"待机会 {pending}"
            )
            self._pump()
            return
        if index is not None:
            self._executed.add(index)
            skipped = isinstance(data, dict) and data.get("skipped")
            self._set_status(index, "跳过 · 未开启自动复核" if skipped else f"✓ {now}")
        self._running = False
        self._current_index = None
        summary = ""
        if isinstance(data, dict):
            if kind == "auto_buy":
                summary = f"成交 {len(data.get('executed') or [])}"
            elif kind == "auto_exit":
                summary = f"卖出 {len(data.get('sold') or [])}"
            elif kind == "auto_llm":
                summary = (
                    "跳过 · 自动复核未开启"
                    if data.get("skipped")
                    else f"告警 {data.get('alerts', 0)} · 建议 {data.get('recommendations', 0)}"
                )
            elif kind == "auto_scan":
                summary = f"候选 {data.get('candidates', 0)}"
            elif kind == "auto_plan":
                summary = f"计划 {data.get('plans', 0)}"
        self.log.appendPlainText(f"[{now}] ✓ {mapping[kind]} {summary}")
        self._pump()

    def _error(self, kind: str, message: str) -> None:
        if not kind.startswith("auto_"):
            return
        index = self._current_index
        if kind == "auto_buy":
            now = datetime.now()
            if index is not None:
                if 9 * 60 + 31 <= now.hour * 60 + now.minute <= 10 * 60:
                    self._set_status(index, "监控中（等待重试）")
                else:
                    self._executed.add(index)
                    self._set_status(index, "买入窗口结束")
            self._running = False
            self._current_index = None
            self.log.appendPlainText(
                f"[{now:%H:%M:%S}] ✗ Paper 买入监控：{message}"
            )
            self._pump()
            return
        if index is not None:
            self._executed.add(index)
            self._set_status(index, "✗ 失败")
        self._running = False
        self._current_index = None
        if kind == "auto_scan":
            for index, (_hhmm, _label, task_kind) in enumerate(self.SCHEDULE):
                if task_kind == "plan" and index not in self._executed:
                    self._missed.add(index)
                    self._set_status(index, "扫描失败，跳过")
            self._queue = [
                index
                for index in self._queue
                if self.SCHEDULE[index][2] != "plan"
            ]
        self.log.appendPlainText(f"[{datetime.now():%H:%M:%S}] ✗ {kind}: {message}")
        self._pump()


class SettingsPage(Page):
    def __init__(self, worker) -> None:
        super().__init__(worker, "仓位设置", "策略规则与本地 Paper 账户")
        self.own_kinds = {"settings"}
        self.worker.signals.done.connect(self._extra_done)
        self.reset_button = QPushButton("重置 Paper 账户")
        self.reset_button.clicked.connect(self._reset)
        self.body.addWidget(self.reset_button, 0, Qt.AlignLeft)
        self.detail = QGridLayout()
        self.body.addLayout(self.detail)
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
