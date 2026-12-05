"""Actions Execution page: 3 structured job cards + live monospace output terminal."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from panel.components import SectionCard, Tag
from panel.theme import AMBER, DN, FONT_MONO, T1, T2, T3, WARN
from panel.widgets import Page


class ActionsPage(Page):
    def __init__(self, worker) -> None:
        super().__init__(worker, "动作执行", "后台扫描、计划与样本回测；不会提交真实订单")
        self.own_kinds = {"action_scan", "action_plan", "action_backtest"}
        self._buttons: dict[str, QPushButton] = {}
        self._tags: dict[str, Tag] = {}

        cards_row = QHBoxLayout()
        cards_row.setSpacing(14)
        specs = [
            (
                "scan",
                "收盘全市场扫描",
                "拉取最新日 K，计算 MA20 / MA60 正乖离、量比、趋势与事件过滤，生成候选信号池。",
                "参数：workers=8",
                "运行收盘扫描",
                True,
                {"workers": 8},
            ),
            (
                "plan",
                "生成次日买入计划",
                "根据最新待购池与 Paper 可用资金，计算单票限价、数量与组合总仓位上限。",
                "参数：按 config.json 规则",
                "生成买入计划",
                False,
                {},
            ),
            (
                "backtest",
                "运行样本回测",
                "在样本股票池上模拟次日开盘追价上限、组合仓位与完整出场链，更新净值曲线。",
                "参数：sample=30 · start=2024-01-01",
                "运行样本回测",
                False,
                {"sample": 30, "start": "2024-01-01"},
            ),
        ]
        for action, title, desc, meta, btn_text, is_primary, options in specs:
            card = SectionCard(title)
            tag = Tag("就绪", "mut")
            self._tags[action] = tag
            card.add_header_widget(tag)

            d_lbl = QLabel(desc)
            d_lbl.setWordWrap(True)
            d_lbl.setStyleSheet(f"color:{T2}; font-size:12px;")
            card.body.addWidget(d_lbl)

            m_lbl = QLabel(meta)
            m_lbl.setStyleSheet(f"color:{T3}; font-family:{FONT_MONO}; font-size:11px;")
            card.body.addWidget(m_lbl)
            card.body.addStretch(1)

            btn = QPushButton(btn_text)
            if is_primary:
                btn.setObjectName("primary")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, a=action, o=options: self._run(a, o))
            self._buttons[action] = btn
            card.body.addWidget(btn)
            cards_row.addWidget(card, 1)

        self.body.addLayout(cards_row)

        # Live execution log terminal
        log_card = SectionCard("后台任务日志", "实时轮询任务进度")
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setPlaceholderText("选择上方动作启动后台任务…")
        log_card.body.addWidget(self.log, 1)
        self.body.addWidget(log_card, 1)

        worker.signals.progress.connect(self._progress)
        worker.signals.done.connect(self._done)
        worker.signals.error.connect(self._act_error)

    def reload(self) -> None:
        pass

    def _run(self, action: str, options: dict[str, Any]) -> None:
        now = datetime.now().strftime("%H:%M:%S")
        if action in self._buttons:
            self._buttons[action].setEnabled(False)
        if action in self._tags:
            self._tags[action].setText("运行中")
            self._tags[action].set_variant("am")
        self.log.appendPlainText(f"[{now}] 启动 {action} · {options}")
        self.worker.submit_action(f"action_{action}", action, options)

    def _progress(self, kind: str, message: str) -> None:
        if kind.startswith("action_"):
            now = datetime.now().strftime("%H:%M:%S")
            self.log.appendPlainText(f"[{now}] {message}")

    def _done(self, kind: str, data: Any) -> None:
        if kind.startswith("action_"):
            action = kind.split("_", 1)[1]
            if action in self._buttons:
                self._buttons[action].setEnabled(True)
            if action in self._tags:
                self._tags[action].setText("完成")
                self._tags[action].set_variant("dn")
            now = datetime.now().strftime("%H:%M:%S")
            self.log.appendPlainText(f"[{now}] ✓ 完成 · {data}")

    def _act_error(self, kind: str, message: str) -> None:
        if kind.startswith("action_"):
            action = kind.split("_", 1)[1]
            if action in self._buttons:
                self._buttons[action].setEnabled(True)
            if action in self._tags:
                self._tags[action].setText("失败")
                self._tags[action].set_variant("warn")
            now = datetime.now().strftime("%H:%M:%S")
            self.log.appendPlainText(f"[{now}] ✗ 失败 · {message}")
