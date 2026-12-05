"""Strategy Management page: profile library, contract lock guard, and full parameter editor."""

from __future__ import annotations

import copy
from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from panel.components import KpiCard, Pill, SectionCard, SegmentedControl, Tag, ToggleSwitch
from panel.icons import svg_icon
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
    WARN,
)
from panel.widgets import Page
from positive_bias.core.rule_contract import contract_drifts
from positive_bias.services.strategy import BUILTIN_CORE_ID, DEFAULT_STRATEGY_SNAPSHOT


_ENTRY_MODES = [
    ("next_open_cap", "次日开盘追价上限 (next_open_cap)"),
    ("next_open", "次日开盘价 (next_open)"),
    ("signal_close", "信号日收盘价 (signal_close)"),
]


class _ProfileDialog(QDialog):
    """Modal dialog for creating or cloning a named strategy profile."""

    def __init__(
        self,
        title: str,
        default_name: str = "",
        default_strategy_name: str = "",
        default_desc: str = "",
        default_apply: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(10)
        self.name_input = QLineEdit(default_name)
        self.name_input.setPlaceholderText("例如：放量强化实验版")
        self.strategy_name_input = QLineEdit(default_strategy_name)
        self.strategy_name_input.setPlaceholderText("例如：POSITIVE_BIAS_EXP_VOL15")
        self.desc_input = QLineEdit(default_desc)
        self.desc_input.setPlaceholderText("可选，记录该方案的核心改动或实验假设")
        self.apply_toggle = ToggleSwitch("保存后立即切换为当前生效策略")
        self.apply_toggle.setChecked(default_apply)

        form.addRow("方案名称", self.name_input)
        form.addRow("策略代号", self.strategy_name_input)
        form.addRow("方案说明", self.desc_input)
        form.addRow("", self.apply_toggle)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("保存方案")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _validate_and_accept(self) -> None:
        if not self.name_input.text().strip():
            QMessageBox.warning(self, "提示", "请输入策略方案名称。")
            return
        if not self.strategy_name_input.text().strip():
            QMessageBox.warning(self, "提示", "请输入策略代号 (strategy_name)。")
            return
        self.accept()

    def values(self) -> dict[str, Any]:
        return {
            "name": self.name_input.text().strip(),
            "strategy_name": self.strategy_name_input.text().strip(),
            "description": self.desc_input.text().strip(),
            "apply": self.apply_toggle.isChecked(),
        }


class StrategyPage(Page):
    def __init__(self, worker) -> None:
        super().__init__(
            worker,
            "策略管理",
            "管理策略方案、核心规则契约锁与选股 / 入场 / 出场 / 回测参数",
        )
        self.own_kinds = {
            "strategy",
            "strategy_save",
            "strategy_profile_save",
            "strategy_profile_activate",
            "strategy_profile_delete",
        }
        self._state: dict[str, Any] = {}
        self._selected_profile_id: str | None = None
        self._loaded_snapshot: dict[str, Any] = copy.deepcopy(DEFAULT_STRATEGY_SNAPSHOT)
        self._syncing = False
        self._dirty = False

        # Header controls
        self.contract_pill = Pill("契约锁 —", dot_color=DN)
        self.add_header_widget(self.contract_pill)

        self.reset_btn = QPushButton("恢复基准")
        self.reset_btn.setObjectName("ghost")
        self.reset_btn.setCursor(Qt.PointingHandCursor)
        self.reset_btn.setToolTip("将编辑区参数恢复为正乖离基准默认参数（不自动写入，需点击保存生效）")
        self.reset_btn.clicked.connect(self._reset_to_baseline)
        self.add_header_widget(self.reset_btn)

        self.save_as_btn = QPushButton("另存为方案")
        self.save_as_btn.setObjectName("ghost")
        self.save_as_btn.setCursor(Qt.PointingHandCursor)
        self.save_as_btn.clicked.connect(self._save_as_profile)
        self.add_header_widget(self.save_as_btn)

        self.save_btn = QPushButton("保存并生效")
        self.save_btn.setObjectName("primary")
        self.save_btn.setIcon(svg_icon("check", AMBER_DARK, 14))
        self.save_btn.setIconSize(QSize(14, 14))
        self.save_btn.setCursor(Qt.PointingHandCursor)
        self.save_btn.clicked.connect(self._save_active)
        self.add_header_widget(self.save_btn, primary=True)

        # Top compact KPI summary strip
        self.kpi_row = QHBoxLayout()
        self.kpi_row.setSpacing(12)
        self.kpi_bias = KpiCard("核心乖离带", "—", "MA20 / MA60 正乖离区间", compact=True)
        self.kpi_position = KpiCard("仓位上限", "—", "单票目标 / 组合总仓位", compact=True)
        self.kpi_exit = KpiCard("止损 / 止盈", "—", "硬止损 / 移动止盈触发", compact=True)
        self.kpi_contract = KpiCard("规则契约", "—", "CORE_CONTRACT 漂移检查", compact=True)
        for card in (self.kpi_bias, self.kpi_position, self.kpi_exit, self.kpi_contract):
            self.kpi_row.addWidget(card, 1)
        self.body.addLayout(self.kpi_row)

        # Main 2-column split: left profile library + right parameter editor
        split = QHBoxLayout()
        split.setSpacing(14)

        # --- Left column: Strategy Profiles ---
        self.profiles_card = SectionCard("策略方案库", "0 个方案", icon_name="strategy")
        self.profiles_card.setFixedWidth(308)
        new_btn = QPushButton("+ 新建方案")
        new_btn.setObjectName("sm")
        new_btn.setCursor(Qt.PointingHandCursor)
        new_btn.clicked.connect(self._new_experimental_profile)
        self.profiles_card.add_header_widget(new_btn)

        profiles_scroll = QScrollArea()
        profiles_scroll.setWidgetResizable(True)
        profiles_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.profiles_container = QWidget()
        self.profiles_layout = QVBoxLayout(self.profiles_container)
        self.profiles_layout.setContentsMargins(0, 2, 2, 4)
        self.profiles_layout.setSpacing(8)
        profiles_scroll.setWidget(self.profiles_container)
        self.profiles_card.body.addWidget(profiles_scroll, 1)
        split.addWidget(self.profiles_card)

        # --- Right column: Identity + Tabbed Parameter Editor ---
        right_col = QVBoxLayout()
        right_col.setSpacing(12)

        # Identity & Contract card
        ident_card = SectionCard("策略标识与规则契约")
        ident_grid = QGridLayout()
        ident_grid.setSpacing(10)

        lbl_name = QLabel("策略代号")
        lbl_name.setObjectName("cardTitle")
        self.strategy_name_input = QLineEdit()
        self.strategy_name_input.setStyleSheet(f"font-family:{FONT_MONO};")
        self.strategy_name_input.textChanged.connect(self._mark_dirty)

        self.lock_toggle = ToggleSwitch("锁定核心规则契约")
        self.lock_toggle.toggled.connect(self._on_lock_toggled)

        lbl_note = QLabel("策略备注")
        lbl_note.setObjectName("cardTitle")
        self.note_input = QLineEdit()
        self.note_input.setPlaceholderText("记录当前策略说明或实验背景")
        self.note_input.textChanged.connect(self._mark_dirty)

        ident_grid.addWidget(lbl_name, 0, 0)
        ident_grid.addWidget(self.strategy_name_input, 0, 1)
        ident_grid.addWidget(self.lock_toggle, 0, 2)
        ident_grid.addWidget(lbl_note, 1, 0)
        ident_grid.addWidget(self.note_input, 1, 1, 1, 2)
        ident_grid.setColumnStretch(1, 1)
        ident_card.body.addLayout(ident_grid)

        self.drift_banner = QFrame()
        self.drift_banner.setObjectName("warnBox")
        drift_l = QHBoxLayout(self.drift_banner)
        drift_l.setContentsMargins(12, 8, 12, 8)
        self.drift_label = QLabel("")
        self.drift_label.setWordWrap(True)
        self.drift_label.setStyleSheet(f"color:{WARN}; font-size:12px;")
        drift_l.addWidget(self.drift_label, 1)
        self.drift_banner.hide()
        ident_card.body.addWidget(self.drift_banner)
        right_col.addWidget(ident_card)

        # Category tabs
        tab_bar = QHBoxLayout()
        tab_bar.setSpacing(10)
        self.section_tabs = SegmentedControl(
            [
                ("核心信号", "signal"),
                ("入场仓位", "entry"),
                ("出场止损", "exit"),
                ("事件过滤", "filter"),
                ("股票池", "universe"),
                ("回测成本", "backtest"),
            ],
            current="signal",
        )
        self.section_tabs.changed.connect(self._switch_section)
        tab_bar.addWidget(self.section_tabs)
        tab_bar.addStretch(1)
        self.dirty_tag = Tag("未保存修改", "warn")
        self.dirty_tag.hide()
        tab_bar.addWidget(self.dirty_tag)
        right_col.addLayout(tab_bar)

        # Stacked parameter cards inside scroll area
        editor_scroll = QScrollArea()
        editor_scroll.setWidgetResizable(True)
        editor_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.section_stack = QStackedWidget()
        self._section_index: dict[str, int] = {}
        self._controls: dict[str, QWidget] = {}

        builders = [
            ("signal", self._build_signal_tab),
            ("entry", self._build_entry_tab),
            ("exit", self._build_exit_tab),
            ("filter", self._build_filter_tab),
            ("universe", self._build_universe_tab),
            ("backtest", self._build_backtest_tab),
        ]
        for idx, (key, builder) in enumerate(builders):
            self._section_index[key] = idx
            self.section_stack.addWidget(builder())

        editor_scroll.setWidget(self.section_stack)
        right_col.addWidget(editor_scroll, 1)

        split.addLayout(right_col, 1)
        self.body.addLayout(split, 1)

    # ------------------------------------------------------------------
    # Form builders
    # ------------------------------------------------------------------

    def _dspin(
        self,
        key: str,
        low: float,
        high: float,
        step: float = 0.5,
        decimals: int = 2,
        suffix: str = "",
        tooltip: str = "",
    ) -> QDoubleSpinBox:
        w = QDoubleSpinBox()
        w.setRange(low, high)
        w.setSingleStep(step)
        w.setDecimals(decimals)
        if suffix:
            w.setSuffix(suffix)
        if tooltip:
            w.setToolTip(tooltip)
        w.setMinimumWidth(140)
        w.valueChanged.connect(self._mark_dirty)
        self._controls[key] = w
        return w

    def _ispin(
        self,
        key: str,
        low: int,
        high: int,
        step: int = 1,
        suffix: str = "",
        tooltip: str = "",
    ) -> QSpinBox:
        w = QSpinBox()
        w.setRange(low, high)
        w.setSingleStep(step)
        if suffix:
            w.setSuffix(suffix)
        if tooltip:
            w.setToolTip(tooltip)
        w.setMinimumWidth(140)
        w.valueChanged.connect(self._mark_dirty)
        self._controls[key] = w
        return w

    def _toggle(self, key: str, label: str, tooltip: str = "") -> ToggleSwitch:
        w = ToggleSwitch(label)
        if tooltip:
            w.setToolTip(tooltip)
        w.toggled.connect(self._mark_dirty)
        self._controls[key] = w
        return w

    @staticmethod
    def _wrap_form(title: str, meta: str, rows: list[tuple[str, QWidget, str]]) -> SectionCard:
        card = SectionCard(title, meta)
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(12)
        for idx, (label, widget, hint) in enumerate(rows):
            r = idx // 2
            c_base = (idx % 2) * 3
            lbl = QLabel(label)
            lbl.setObjectName("cardTitle")
            grid.addWidget(lbl, r, c_base)
            grid.addWidget(widget, r, c_base + 1)
            hint_lbl = QLabel(hint)
            hint_lbl.setStyleSheet(f"color:{T3}; font-size:11px;")
            grid.addWidget(hint_lbl, r, c_base + 2)
        grid.setColumnStretch(2, 1)
        grid.setColumnStretch(5, 1)
        card.body.addLayout(grid)
        card.body.addStretch(1)
        return card

    def _build_signal_tab(self) -> QWidget:
        return self._wrap_form(
            "正乖离核心信号参数",
            "收盘确认趋势、双均线乖离带、量能放大与新高接近度",
            [
                ("快均线周期", self._ispin("signal.ma_fast", 2, 250, 1, " 日"), "基准 20 日"),
                ("慢均线周期", self._ispin("signal.ma_slow", 5, 500, 1, " 日"), "基准 60 日"),
                ("MA20 乖离下限", self._dspin("signal.ma20_bias_min_pct", -50, 100, 0.5, 1, " %"), "基准 8.0%"),
                ("MA20 乖离上限", self._dspin("signal.ma20_bias_max_pct", -50, 200, 0.5, 1, " %"), "基准 25.0%"),
                ("MA60 乖离下限", self._dspin("signal.ma60_bias_min_pct", -50, 100, 0.5, 1, " %"), "基准 5.0%"),
                ("MA60 乖离上限", self._dspin("signal.ma60_bias_max_pct", -50, 200, 0.5, 1, " %"), "基准 20.0%"),
                ("成交额量比下限", self._dspin("signal.volume_ratio_min", 0.1, 50, 0.1, 2, " ×"), "基准 ≥ 1.30×"),
                ("量比回看天数", self._ispin("signal.volume_lookback", 1, 120, 1, " 日"), "基准 5 日"),
                ("新高回看天数", self._ispin("signal.high_lookback", 2, 250, 1, " 日"), "基准 20 日"),
                ("新高接近度下限", self._dspin("signal.high_proximity_min", 0.5, 1.0, 0.01, 2), "基准 0.95"),
                ("趋势多头排列", self._toggle("signal.require_trend", "要求 Close > MA20 > MA60"), "基准开启"),
                ("接近阶段新高", self._toggle("signal.require_high_proximity", "要求接近 N 日新高"), "基准开启"),
            ],
        )

    def _build_entry_tab(self) -> QWidget:
        return self._wrap_form(
            "入场执行与组合仓位参数",
            "次日开盘追价保护、单票仓位与组合风险敞口",
            [
                ("次日最大追价上限", self._dspin("entry.max_chase_pct", 0.0, 20.0, 0.5, 1, " %"), "基准 2.0%"),
                ("开盘观察窗口", self._ispin("entry.window_minutes", 1, 240, 5, " 分钟"), "基准 30 分钟"),
                ("单票目标仓位", self._dspin("entry.position_pct_ui", 1.0, 100.0, 0.5, 1, " %"), "基准 7.5%"),
                ("总仓位上限", self._dspin("entry.max_gross_exposure_ui", 5.0, 100.0, 5.0, 1, " %"), "基准 80.0%"),
                ("最小单票仓位", self._dspin("entry.min_position_pct_ui", 1.0, 100.0, 0.5, 1, " %"), "基准 5.0%"),
                ("最大单票仓位", self._dspin("entry.max_position_pct_ui", 1.0, 100.0, 0.5, 1, " %"), "基准 8.0%"),
                ("最小持仓只数", self._ispin("entry.min_positions", 1, 100, 1, " 只"), "基准 5 只"),
                ("最大持仓只数", self._ispin("entry.max_positions", 1, 100, 1, " 只"), "基准 10 只"),
                ("挂单有效交易日", self._ispin("entry.max_pending_sessions", 1, 10, 1, " 日"), "基准 1 日"),
                ("收盘确认信号", self._toggle("entry.confirm_on_close", "仅在收盘后确认信号"), "基准开启"),
                ("次日执行买入", self._toggle("entry.buy_next_session", "T+1 次日开盘执行"), "基准开启"),
            ],
        )

    def _build_exit_tab(self) -> QWidget:
        return self._wrap_form(
            "出场规则与止盈止损链",
            "硬止损、趋势破位、乖离衰减、时间止损与移动止盈",
            [
                ("硬止损幅度", self._dspin("exit.hard_stop_pct", 0.5, 50.0, 0.5, 1, " %"), "基准 6.0%"),
                ("趋势出场均线", self._ispin("exit.trend_ma", 2, 250, 1, " 日"), "基准 20 日"),
                ("正乖离衰减出场", self._dspin("exit.bias_exit_below_pct", -20.0, 50.0, 0.5, 1, " %"), "基准 < 3.0%"),
                ("跌破趋势均线出场", self._toggle("exit.exit_below_ma", "收盘跌破趋势均线离场"), "基准开启"),
                ("时间止损天数", self._ispin("exit.time_stop_days", 1, 120, 1, " 日"), "基准 10 日"),
                ("时间止损最低盈利", self._dspin("exit.time_stop_min_profit_pct", -20.0, 50.0, 0.5, 1, " %"), "基准 1.0%"),
                ("移动止盈激活涨幅", self._dspin("exit.profit_activate_pct", 1.0, 200.0, 1.0, 1, " %"), "基准 12.0%"),
                ("移动止盈回撤幅度", self._dspin("exit.trailing_drawdown_pct", 0.5, 50.0, 0.5, 1, " %"), "基准 5.0%"),
            ],
        )

    def _build_filter_tab(self) -> QWidget:
        return self._wrap_form(
            "事件过滤与风控否决项",
            "财报黑窗、涨跌停过滤、除权除息、风险公告与题材过热",
            [
                ("财报前禁买天数", self._ispin("filter.financial_blackout_days_before", 0, 60, 1, " 日"), "基准 5 日"),
                ("财报后禁买天数", self._ispin("filter.financial_blackout_days_after", 0, 60, 1, " 日"), "基准 1 日"),
                ("除权除息窗口", self._ispin("filter.ex_dividend_window_days", 0, 30, 1, " 日"), "基准 2 日"),
                ("跌停回看天数", self._ispin("filter.limit_down_lookback_days", 0, 120, 1, " 日"), "基准 10 日"),
                ("风险公告回看天数", self._ispin("filter.risk_announcement_lookback_days", 0, 1095, 10, " 日"), "基准 365 日"),
                ("题材过热涨停阈值", self._ispin("filter.concept_limit_up_veto_count", 1, 100, 1, " 家"), "基准 3 家"),
                ("涨停过滤", self._toggle("filter.block_limit_up_same_or_prev_day", "过滤当日或前日涨停"), "基准开启"),
                ("题材过热否决", self._toggle("filter.concept_overheat_enabled", "启用题材涨停家数过热否决"), "基准关闭"),
                ("事件缺失保守拦截", self._toggle("filter.fail_closed_on_unknown_events", "事件拉取失败时拒绝通过"), "基准关闭"),
                ("题材缺失保守拦截", self._toggle("filter.fail_closed_on_unknown_concept", "题材缺失时拒绝通过"), "基准关闭"),
            ],
        )

    def _build_universe_tab(self) -> QWidget:
        return self._wrap_form(
            "股票池基础过滤条件",
            "价格、流动性、K线历史长度与板块排除规则",
            [
                ("最低股价", self._dspin("universe.min_price", 0.0, 10000.0, 0.5, 2, " 元"), "基准 ≥ 5.00 元"),
                ("20日日均成交额", self._dspin("universe.min_avg_amount_yi", 0.0, 1000.0, 0.5, 2, " 亿元"), "基准 ≥ 1.00 亿"),
                ("最少 K 线根数", self._ispin("universe.min_bars", 20, 2000, 5, " 根"), "基准 61 根"),
                ("排除 ST 股票", self._toggle("universe.exclude_st", "自动剔除 ST / *ST"), "基准开启"),
                ("排除特殊板块", self._toggle("universe.exclude_special_boards", "剔除科创/创业/北交所"), "基准开启"),
            ],
        )

    def _build_backtest_tab(self) -> QWidget:
        mode_combo = QComboBox()
        for value, label in _ENTRY_MODES:
            mode_combo.addItem(label, value)
        mode_combo.currentIndexChanged.connect(self._mark_dirty)
        self._controls["backtest.entry_mode"] = mode_combo

        return self._wrap_form(
            "回测引擎与交易成本参数",
            "控制样本回测的初始资金、历史窗口与滑点税费假设",
            [
                ("回测初始资金", self._dspin("backtest.initial_cash", 10000.0, 1e11, 100000.0, 0, " 元"), "基准 1,000,000"),
                ("历史 K 线根数", self._ispin("backtest.kline_count", 120, 3000, 50, " 根"), "基准 800 根"),
                ("入场撮合模式", mode_combo, "基准 next_open_cap"),
                ("双边佣金", self._dspin("backtest.fee_bps", 0.0, 100.0, 0.5, 1, " bps"), "基准 3.0 bps"),
                ("成交滑点", self._dspin("backtest.slippage_bps", 0.0, 200.0, 1.0, 1, " bps"), "基准 5.0 bps"),
                ("卖出印花税", self._dspin("backtest.stamp_tax_bps", 0.0, 100.0, 0.5, 1, " bps"), "基准 5.0 bps"),
            ],
        )

    # ------------------------------------------------------------------
    # Data loading & state sync
    # ------------------------------------------------------------------

    def reload(self) -> None:
        self.worker.submit("strategy", self.worker.client.strategy_state)

    def _done(self, kind: str, data: Any) -> None:
        if kind not in self.own_kinds:
            return
        self.hint.setText("")
        self.update_session_pill()
        if isinstance(data, dict):
            self.on_data(data)
            if kind == "strategy_save":
                self._set_notice("策略参数已保存并生效", DN)
            elif kind == "strategy_profile_save":
                self._set_notice("策略方案已保存", DN)
            elif kind == "strategy_profile_activate":
                self._set_notice("已切换当前生效策略", DN)
            elif kind == "strategy_profile_delete":
                self._set_notice("策略方案已删除", T2)

    def _set_notice(self, message: str, color: str) -> None:
        self.hint.setText(message)
        self.hint.setStyleSheet(f"color:{color}; font-size:12px;")

    def on_data(self, data: dict[str, Any]) -> None:
        self._state = data
        active = data.get("active") or copy.deepcopy(DEFAULT_STRATEGY_SNAPSHOT)
        saved_id = data.get("saved_profile_id")
        activated_id = data.get("activated_profile_id")
        if activated_id:
            self._selected_profile_id = str(activated_id)
        elif saved_id:
            self._selected_profile_id = str(saved_id)
        elif self._selected_profile_id is None:
            self._selected_profile_id = data.get("active_profile_id")

        self._render_profiles(list(data.get("profiles") or []))
        if not self._dirty or activated_id or saved_id or not self.strategy_name_input.text().strip():
            self._load_snapshot_into_form(active)
            self._set_dirty(False)
        else:
            self._refresh_live_summary()

    def _render_profiles(self, profiles: list[dict[str, Any]]) -> None:
        clear_layout(self.profiles_layout)
        self.profiles_card.meta_label.setText(f"{len(profiles)} 个方案")
        for profile in profiles:
            pid = str(profile.get("id") or "")
            is_active = bool(profile.get("is_active"))
            is_builtin = bool(profile.get("builtin"))
            is_selected = pid == self._selected_profile_id
            locked = bool(profile.get("locked", True))
            drift_count = int(profile.get("drift_count") or 0)

            card = QFrame()
            card.setObjectName("accentCard" if is_selected else "subCard")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(12, 10, 12, 10)
            cl.setSpacing(6)

            top = QHBoxLayout()
            top.setSpacing(6)
            name_lbl = QLabel(str(profile.get("name") or pid))
            name_lbl.setStyleSheet(f"color:{AMBER_HI if is_selected else T1}; font-size:13px; font-weight:600;")
            top.addWidget(name_lbl, 1)
            if is_active:
                top.addWidget(Tag("生效中", "dn"))
            elif is_builtin:
                top.addWidget(Tag("内置", "am"))
            cl.addLayout(top)

            code_lbl = QLabel(str(profile.get("strategy_name") or ""))
            code_lbl.setStyleSheet(f"color:{T3}; font-family:{FONT_MONO}; font-size:10px;")
            code_lbl.setWordWrap(True)
            cl.addWidget(code_lbl)

            desc = str(profile.get("description") or "").strip()
            if desc:
                desc_lbl = QLabel(desc)
                desc_lbl.setStyleSheet(f"color:{T2}; font-size:11px;")
                desc_lbl.setWordWrap(True)
                cl.addWidget(desc_lbl)

            meta_row = QHBoxLayout()
            meta_row.setSpacing(6)
            if locked:
                meta_row.addWidget(Tag("契约锁定", "mut"))
            else:
                meta_row.addWidget(Tag(f"实验 · 偏离{drift_count}项" if drift_count else "实验模式", "warn"))
            meta_row.addStretch(1)
            cl.addLayout(meta_row)

            btn_row = QHBoxLayout()
            btn_row.setSpacing(6)
            edit_btn = QPushButton("载入编辑")
            edit_btn.setObjectName("sm")
            edit_btn.setCursor(Qt.PointingHandCursor)
            edit_btn.clicked.connect(lambda _checked=False, p=profile: self._select_profile(p))
            btn_row.addWidget(edit_btn)

            if not is_active:
                act_btn = QPushButton("设为生效")
                act_btn.setObjectName("sm")
                act_btn.setCursor(Qt.PointingHandCursor)
                act_btn.clicked.connect(lambda _checked=False, profile_id=pid: self._activate_profile(profile_id))
                btn_row.addWidget(act_btn)

            if not is_builtin:
                del_btn = QPushButton("删除")
                del_btn.setObjectName("sm")
                del_btn.setCursor(Qt.PointingHandCursor)
                del_btn.clicked.connect(
                    lambda _checked=False, profile_id=pid, pname=str(profile.get("name") or pid): self._delete_profile(
                        profile_id, pname
                    )
                )
                btn_row.addWidget(del_btn)

            btn_row.addStretch(1)
            cl.addLayout(btn_row)
            self.profiles_layout.addWidget(card)

        self.profiles_layout.addStretch(1)

    def _select_profile(self, profile: dict[str, Any]) -> None:
        self._selected_profile_id = str(profile.get("id") or "")
        self._load_snapshot_into_form(profile)
        self._set_dirty(not bool(profile.get("is_active")))
        self._render_profiles(list(self._state.get("profiles") or []))
        self._set_notice(f"已载入方案「{profile.get('name')}」到编辑区", T2)

    def _load_snapshot_into_form(self, snap: dict[str, Any]) -> None:
        self._syncing = True
        try:
            self._loaded_snapshot = copy.deepcopy(snap)
            self.strategy_name_input.setText(str(snap.get("strategy_name") or ""))
            rc = snap.get("rule_contract") or {}
            self.lock_toggle.setChecked(bool(rc.get("enforce_locked_core_signal", True)))
            self.note_input.setText(str(rc.get("note") or ""))

            u = snap.get("universe") or {}
            s = snap.get("signal") or {}
            f = snap.get("filter") or {}
            e = snap.get("entry") or {}
            x = snap.get("exit") or {}
            b = snap.get("backtest") or {}

            values: dict[str, Any] = {
                "signal.ma_fast": int(s.get("ma_fast", 20)),
                "signal.ma_slow": int(s.get("ma_slow", 60)),
                "signal.ma20_bias_min_pct": float(s.get("ma20_bias_min_pct", 8.0)),
                "signal.ma20_bias_max_pct": float(s.get("ma20_bias_max_pct", 25.0)),
                "signal.ma60_bias_min_pct": float(s.get("ma60_bias_min_pct", 5.0)),
                "signal.ma60_bias_max_pct": float(s.get("ma60_bias_max_pct", 20.0)),
                "signal.volume_ratio_min": float(s.get("volume_ratio_min", 1.3)),
                "signal.volume_lookback": int(s.get("volume_lookback", 5)),
                "signal.high_lookback": int(s.get("high_lookback", 20)),
                "signal.high_proximity_min": float(s.get("high_proximity_min", 0.95)),
                "signal.require_trend": bool(s.get("require_trend", True)),
                "signal.require_high_proximity": bool(s.get("require_high_proximity", True)),
                "entry.max_chase_pct": float(e.get("max_chase_pct", 2.0)),
                "entry.window_minutes": int(e.get("window_minutes", 30)),
                "entry.position_pct_ui": float(e.get("position_pct", 0.075)) * 100.0,
                "entry.min_position_pct_ui": float(e.get("min_position_pct", 0.05)) * 100.0,
                "entry.max_position_pct_ui": float(e.get("max_position_pct", 0.08)) * 100.0,
                "entry.max_gross_exposure_ui": float(e.get("max_gross_exposure", 0.8)) * 100.0,
                "entry.min_positions": int(e.get("min_positions", 5)),
                "entry.max_positions": int(e.get("max_positions", 10)),
                "entry.max_pending_sessions": int(e.get("max_pending_sessions", 1)),
                "entry.confirm_on_close": bool(e.get("confirm_on_close", True)),
                "entry.buy_next_session": bool(e.get("buy_next_session", True)),
                "exit.hard_stop_pct": float(x.get("hard_stop_pct", 6.0)),
                "exit.trend_ma": int(x.get("trend_ma", 20)),
                "exit.bias_exit_below_pct": float(x.get("bias_exit_below_pct", 3.0)),
                "exit.exit_below_ma": bool(x.get("exit_below_ma", True)),
                "exit.time_stop_days": int(x.get("time_stop_days", 10)),
                "exit.time_stop_min_profit_pct": float(x.get("time_stop_min_profit_pct", 1.0)),
                "exit.profit_activate_pct": float(x.get("profit_activate_pct", 12.0)),
                "exit.trailing_drawdown_pct": float(x.get("trailing_drawdown_pct", 5.0)),
                "filter.financial_blackout_days_before": int(f.get("financial_blackout_days_before", 5)),
                "filter.financial_blackout_days_after": int(f.get("financial_blackout_days_after", 1)),
                "filter.ex_dividend_window_days": int(f.get("ex_dividend_window_days", 2)),
                "filter.limit_down_lookback_days": int(f.get("limit_down_lookback_days", 10)),
                "filter.risk_announcement_lookback_days": int(f.get("risk_announcement_lookback_days", 365)),
                "filter.concept_limit_up_veto_count": int(f.get("concept_limit_up_veto_count", 3)),
                "filter.block_limit_up_same_or_prev_day": bool(f.get("block_limit_up_same_or_prev_day", True)),
                "filter.concept_overheat_enabled": bool(f.get("concept_overheat_enabled", False)),
                "filter.fail_closed_on_unknown_events": bool(f.get("fail_closed_on_unknown_events", False)),
                "filter.fail_closed_on_unknown_concept": bool(f.get("fail_closed_on_unknown_concept", False)),
                "universe.min_price": float(u.get("min_price", 5.0)),
                "universe.min_avg_amount_yi": float(u.get("min_avg_amount_yi", 1.0)),
                "universe.min_bars": int(u.get("min_bars", 61)),
                "universe.exclude_st": bool(u.get("exclude_st", True)),
                "universe.exclude_special_boards": bool(u.get("exclude_special_boards", True)),
                "backtest.initial_cash": float(b.get("initial_cash", 1000000.0)),
                "backtest.kline_count": int(b.get("kline_count", 800)),
                "backtest.fee_bps": float(b.get("fee_bps", 3.0)),
                "backtest.slippage_bps": float(b.get("slippage_bps", 5.0)),
                "backtest.stamp_tax_bps": float(b.get("stamp_tax_bps", 5.0)),
            }
            for key, val in values.items():
                ctrl = self._controls.get(key)
                if isinstance(ctrl, (QSpinBox, QDoubleSpinBox)):
                    ctrl.setValue(val)
                elif isinstance(ctrl, ToggleSwitch):
                    ctrl.setChecked(bool(val))

            mode_ctrl = self._controls["backtest.entry_mode"]
            if isinstance(mode_ctrl, QComboBox):
                target = str(b.get("entry_mode") or "next_open_cap")
                idx = mode_ctrl.findData(target)
                mode_ctrl.setCurrentIndex(idx if idx >= 0 else 0)
        finally:
            self._syncing = False
        self._refresh_live_summary()

    def _collect_form_payload(self) -> dict[str, Any]:
        def val(key: str) -> Any:
            ctrl = self._controls[key]
            if isinstance(ctrl, (QSpinBox, QDoubleSpinBox)):
                return ctrl.value()
            if isinstance(ctrl, ToggleSwitch):
                return ctrl.isChecked()
            if isinstance(ctrl, QComboBox):
                return ctrl.currentData()
            return None

        return {
            "strategy_name": self.strategy_name_input.text().strip(),
            "rule_contract": {
                "enforce_locked_core_signal": self.lock_toggle.isChecked(),
                "note": self.note_input.text().strip(),
            },
            "universe": {
                "exclude_st": bool(val("universe.exclude_st")),
                "exclude_special_boards": bool(val("universe.exclude_special_boards")),
                "min_price": round(float(val("universe.min_price")), 4),
                "min_avg_amount_yi": round(float(val("universe.min_avg_amount_yi")), 4),
                "min_bars": int(val("universe.min_bars")),
            },
            "signal": {
                "ma_fast": int(val("signal.ma_fast")),
                "ma_slow": int(val("signal.ma_slow")),
                "ma20_bias_min_pct": round(float(val("signal.ma20_bias_min_pct")), 4),
                "ma20_bias_max_pct": round(float(val("signal.ma20_bias_max_pct")), 4),
                "ma60_bias_min_pct": round(float(val("signal.ma60_bias_min_pct")), 4),
                "ma60_bias_max_pct": round(float(val("signal.ma60_bias_max_pct")), 4),
                "volume_ratio_min": round(float(val("signal.volume_ratio_min")), 4),
                "volume_lookback": int(val("signal.volume_lookback")),
                "require_trend": bool(val("signal.require_trend")),
                "require_high_proximity": bool(val("signal.require_high_proximity")),
                "high_lookback": int(val("signal.high_lookback")),
                "high_proximity_min": round(float(val("signal.high_proximity_min")), 4),
            },
            "filter": {
                "financial_blackout_days_before": int(val("filter.financial_blackout_days_before")),
                "financial_blackout_days_after": int(val("filter.financial_blackout_days_after")),
                "block_limit_up_same_or_prev_day": bool(val("filter.block_limit_up_same_or_prev_day")),
                "ex_dividend_window_days": int(val("filter.ex_dividend_window_days")),
                "limit_down_lookback_days": int(val("filter.limit_down_lookback_days")),
                "concept_overheat_enabled": bool(val("filter.concept_overheat_enabled")),
                "concept_limit_up_veto_count": int(val("filter.concept_limit_up_veto_count")),
                "risk_announcement_lookback_days": int(val("filter.risk_announcement_lookback_days")),
                "fail_closed_on_unknown_events": bool(val("filter.fail_closed_on_unknown_events")),
                "fail_closed_on_unknown_concept": bool(val("filter.fail_closed_on_unknown_concept")),
            },
            "entry": {
                "confirm_on_close": bool(val("entry.confirm_on_close")),
                "buy_next_session": bool(val("entry.buy_next_session")),
                "max_chase_pct": round(float(val("entry.max_chase_pct")), 4),
                "window_minutes": int(val("entry.window_minutes")),
                "position_pct": round(float(val("entry.position_pct_ui")) / 100.0, 6),
                "min_position_pct": round(float(val("entry.min_position_pct_ui")) / 100.0, 6),
                "max_position_pct": round(float(val("entry.max_position_pct_ui")) / 100.0, 6),
                "min_positions": int(val("entry.min_positions")),
                "max_positions": int(val("entry.max_positions")),
                "max_gross_exposure": round(float(val("entry.max_gross_exposure_ui")) / 100.0, 6),
                "max_pending_sessions": int(val("entry.max_pending_sessions")),
            },
            "exit": {
                "hard_stop_pct": round(float(val("exit.hard_stop_pct")), 4),
                "trend_ma": int(val("exit.trend_ma")),
                "exit_below_ma": bool(val("exit.exit_below_ma")),
                "bias_exit_below_pct": round(float(val("exit.bias_exit_below_pct")), 4),
                "time_stop_days": int(val("exit.time_stop_days")),
                "time_stop_min_profit_pct": round(float(val("exit.time_stop_min_profit_pct")), 4),
                "profit_activate_pct": round(float(val("exit.profit_activate_pct")), 4),
                "trailing_drawdown_pct": round(float(val("exit.trailing_drawdown_pct")), 4),
            },
            "backtest": {
                "initial_cash": round(float(val("backtest.initial_cash")), 2),
                "kline_count": int(val("backtest.kline_count")),
                "entry_mode": str(val("backtest.entry_mode") or "next_open_cap"),
                "fee_bps": round(float(val("backtest.fee_bps")), 4),
                "slippage_bps": round(float(val("backtest.slippage_bps")), 4),
                "stamp_tax_bps": round(float(val("backtest.stamp_tax_bps")), 4),
            },
        }

    def _refresh_live_summary(self) -> None:
        payload = self._collect_form_payload()
        s = payload["signal"]
        e = payload["entry"]
        x = payload["exit"]
        locked = bool(payload["rule_contract"]["enforce_locked_core_signal"])
        drifts = contract_drifts(payload)

        self.kpi_bias.set_value(
            f"{s['ma20_bias_min_pct']:.0f}~{s['ma20_bias_max_pct']:.0f}%",
            f"MA60 {s['ma60_bias_min_pct']:.0f}~{s['ma60_bias_max_pct']:.0f}% · 量比 ≥ {s['volume_ratio_min']:.2f}×",
            compact=True,
        )
        self.kpi_position.set_value(
            f"{e['position_pct'] * 100:.1f}% / {e['max_gross_exposure'] * 100:.0f}%",
            f"持仓 {e['min_positions']}~{e['max_positions']} 只 · 追价 ≤ {e['max_chase_pct']:.1f}%",
            compact=True,
        )
        self.kpi_exit.set_value(
            f"-{x['hard_stop_pct']:.1f}% / +{x['profit_activate_pct']:.0f}%",
            f"回撤 {x['trailing_drawdown_pct']:.1f}% 止盈 · 时间止损 {x['time_stop_days']} 日",
            compact=True,
        )

        if locked and not drifts:
            self.kpi_contract.set_value("已锁定", "完全符合 CORE_CONTRACT", DN, compact=True)
            self.contract_pill.set_text("契约锁 · 已锁定", dot_color=DN)
            self.drift_banner.hide()
        elif locked and drifts:
            self.kpi_contract.set_value(f"冲突 {len(drifts)} 项", "锁定态禁止偏离核心参数", WARN, compact=True)
            self.contract_pill.set_text(f"契约冲突 · {len(drifts)} 项", dot_color=WARN)
            preview = "；".join(drifts[:3]) + ("…" if len(drifts) > 3 else "")
            self.drift_label.setText(
                f"当前处于「锁定核心规则契约」状态，检测到 {len(drifts)} 项核心参数偏离基准（{preview}）。"
                "如需保存实验参数，请先关闭契约锁并修改策略代号。"
            )
            self.drift_banner.show()
        else:
            self.kpi_contract.set_value(
                f"实验 · 偏离{len(drifts)}项" if drifts else "实验模式",
                "已解除核心规则契约锁",
                AMBER_HI,
                compact=True,
            )
            self.contract_pill.set_text(
                f"实验模式 · 偏离 {len(drifts)} 项" if drifts else "实验模式",
                dot_color=AMBER,
            )
            if drifts:
                preview = "；".join(drifts[:4]) + ("…" if len(drifts) > 4 else "")
                self.drift_label.setText(f"实验模式已开启，当前有 {len(drifts)} 项参数偏离生产基准：{preview}")
                self.drift_banner.show()
            else:
                self.drift_banner.hide()

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def _switch_section(self, key: str) -> None:
        idx = self._section_index.get(key)
        if idx is not None:
            self.section_stack.setCurrentIndex(idx)

    def _mark_dirty(self, *_args: Any) -> None:
        if self._syncing:
            return
        self._set_dirty(True)
        self._refresh_live_summary()

    def _on_lock_toggled(self, _checked: bool) -> None:
        if self._syncing:
            return
        self._set_dirty(True)
        self._refresh_live_summary()

    def _set_dirty(self, dirty: bool) -> None:
        self._dirty = dirty
        self.dirty_tag.setVisible(dirty)

    def _reset_to_baseline(self) -> None:
        self._load_snapshot_into_form(DEFAULT_STRATEGY_SNAPSHOT)
        self._set_dirty(True)
        self._set_notice("已恢复基准默认参数，点击「保存并生效」即可写入配置", AMBER_HI)

    def _save_active(self) -> None:
        payload = self._collect_form_payload()
        if payload["rule_contract"]["enforce_locked_core_signal"]:
            drifts = contract_drifts(payload)
            if drifts:
                QMessageBox.warning(
                    self,
                    "规则契约已锁定",
                    f"检测到 {len(drifts)} 项核心参数偏离正乖离生产基准。\n\n"
                    "请先关闭「锁定核心规则契约」开关（建议同时修改策略代号或另存为实验方案），再保存。",
                )
                return
        if self._selected_profile_id and self._selected_profile_id != BUILTIN_CORE_ID:
            payload["profile_id"] = self._selected_profile_id
            payload["sync_profile"] = True
        self._set_notice("正在保存策略配置…", AMBER)
        self.worker.submit("strategy_save", lambda p=payload: self.worker.client.strategy_save(p))

    def _save_as_profile(self) -> None:
        payload = self._collect_form_payload()
        default_code = payload["strategy_name"]
        if default_code == DEFAULT_STRATEGY_SNAPSHOT["strategy_name"]:
            default_code = "POSITIVE_BIAS_EXP_01"
        dlg = _ProfileDialog(
            "另存为策略方案",
            default_name="",
            default_strategy_name=default_code,
            default_desc=payload["rule_contract"].get("note", ""),
            default_apply=True,
            parent=self,
        )
        if dlg.exec() != QDialog.Accepted:
            return
        meta = dlg.values()
        payload["name"] = meta["name"]
        payload["strategy_name"] = meta["strategy_name"]
        payload["description"] = meta["description"]
        payload["apply"] = meta["apply"]
        if contract_drifts(payload) and payload["rule_contract"]["enforce_locked_core_signal"]:
            payload["rule_contract"]["enforce_locked_core_signal"] = False
        self._set_notice("正在保存策略方案…", AMBER)
        self.worker.submit(
            "strategy_profile_save",
            lambda p=payload: self.worker.client.strategy_profile_save(p),
        )

    def _new_experimental_profile(self) -> None:
        payload = self._collect_form_payload()
        payload["rule_contract"]["enforce_locked_core_signal"] = False
        dlg = _ProfileDialog(
            "新建实验策略方案",
            default_name="正乖离实验方案",
            default_strategy_name="POSITIVE_BIAS_EXP_01",
            default_desc="基于当前参数克隆的实验策略（已解除核心契约锁）",
            default_apply=False,
            parent=self,
        )
        if dlg.exec() != QDialog.Accepted:
            return
        meta = dlg.values()
        payload["name"] = meta["name"]
        payload["strategy_name"] = meta["strategy_name"]
        payload["description"] = meta["description"]
        payload["apply"] = meta["apply"]
        self._set_notice("正在创建策略方案…", AMBER)
        self.worker.submit(
            "strategy_profile_save",
            lambda p=payload: self.worker.client.strategy_profile_save(p),
        )

    def _activate_profile(self, profile_id: str) -> None:
        self._set_notice("正在切换生效策略…", AMBER)
        self.worker.submit(
            "strategy_profile_activate",
            lambda pid=profile_id: self.worker.client.strategy_profile_activate(pid),
        )

    def _delete_profile(self, profile_id: str, name: str) -> None:
        if (
            QMessageBox.question(
                self,
                "删除策略方案",
                f"确定删除策略方案「{name}」吗？\n（不会删除已生成的历史扫描与回测报告）",
                QMessageBox.Yes | QMessageBox.No,
            )
            != QMessageBox.Yes
        ):
            return
        self._set_notice("正在删除策略方案…", T2)
        self.worker.submit(
            "strategy_profile_delete",
            lambda pid=profile_id: self.worker.client.strategy_profile_delete(pid),
        )
