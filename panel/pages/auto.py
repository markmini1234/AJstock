"""Auto Mode page: ToggleSwitch, collapsed Today's Timeline + expandable full schedule + log terminal."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from panel.components import Pill, SectionCard, SegmentedControl, StatusDot, Tag, ToggleSwitch
from panel.pages.common import clear_layout
from panel.theme import AMBER, DN, FONT_MONO, LINE, T1, T2, T3, T4, WARN
from panel.widgets import Page, make_table


class AutoPage(Page):
    state_changed = Signal(bool, str)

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
        super().__init__(
            worker,
            "自动模式",
            "面板进程内串行调度 · PAPER ONLY · 关闭窗口即停止",
            show_session=True,
        )
        self.own_kinds = set()
        self._day = ""
        self._status = ["待开启"] * len(self.SCHEDULE)
        self._executed: set[int] = set()
        self._missed: set[int] = set()
        self._queue: list[int] = []
        self._running = False
        self._current_index: int | None = None
        self._last_buy_check = ""
        self._suppress_toggle = False
        self._view_mode = "timeline"

        # Top control bar card
        ctrl_card = QFrame()
        ctrl_card.setObjectName("sectionCard")
        ctrl = QHBoxLayout(ctrl_card)
        ctrl.setContentsMargins(16, 11, 16, 11)
        ctrl.setSpacing(14)

        self.enabled = ToggleSwitch("开启自动模式")
        ctrl.addWidget(self.enabled)

        self.schedule_summary = QLabel(
            "09:31–10:00 买入 · 09:35–14:50 出场(15m) · 盘中 4 次 LLM · 19:00 扫描 · 19:10 计划 · 19:20 配仓"
        )
        self.schedule_summary.setStyleSheet(f"color:{T3}; font-size:11px;")
        ctrl.addWidget(self.schedule_summary, 1)

        self.view_seg = SegmentedControl(
            [("精简时间线", "timeline"), ("完整调度表", "table")],
            current="timeline",
        )
        self.view_seg.changed.connect(self._switch_view)
        ctrl.addWidget(self.view_seg)
        self.body.addWidget(ctrl_card)

        # Two-column workspace: Schedule (left) + Live Log (right)
        workspace = QHBoxLayout()
        workspace.setSpacing(14)

        self.sched_card = SectionCard("今日调度", "工作日 · Asia/Shanghai")
        self.status_tag = Tag("未开启", "mut")
        self.sched_card.add_header_widget(self.status_tag)

        self.timeline_host = QWidget()
        self.timeline_layout = QVBoxLayout(self.timeline_host)
        self.timeline_layout.setContentsMargins(2, 4, 2, 4)
        self.timeline_layout.setSpacing(8)
        self.sched_card.body.addWidget(self.timeline_host)

        self.rows = [[time, label, "待开启"] for time, label, _kind in self.SCHEDULE]
        self.status_table = make_table(
            ["时间", "任务", "状态"],
            self.rows,
            stretch=1,
            mono_cols={0},
            row_height=34,
        )
        self.status_table.hide()
        self.sched_card.body.addWidget(self.status_table, 1)
        workspace.addWidget(self.sched_card, 1)

        log_card = SectionCard("自动动作日志", "串行队列实时输出")
        log_card.setMinimumWidth(380)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setPlaceholderText("开启自动模式后，任务调度和执行记录将显示在这里…")
        log_card.body.addWidget(self.log, 1)
        workspace.addWidget(log_card, 1)

        self.body.addLayout(workspace, 1)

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
        self._render_timeline()

    def _switch_view(self, mode: str) -> None:
        self._view_mode = mode
        self.timeline_host.setVisible(mode == "timeline")
        self.status_table.setVisible(mode == "table")

    def summary_milestones(self) -> list[tuple[str, str, str, str]]:
        """Collapse 24+ schedule slots into 6 clear daily milestones."""
        buy_idx = [i for i, (_, _, k) in enumerate(self.SCHEDULE) if k == "buy_window"]
        exit_idx = [i for i, (_, _, k) in enumerate(self.SCHEDULE) if k == "exit"]
        intraday_llm = [i for i, (t, _, k) in enumerate(self.SCHEDULE) if k == "llm" and t != "19:20"]
        scan_idx = [i for i, (_, _, k) in enumerate(self.SCHEDULE) if k == "scan"]
        plan_idx = [i for i, (_, _, k) in enumerate(self.SCHEDULE) if k == "plan"]
        night_llm = [i for i, (t, _, k) in enumerate(self.SCHEDULE) if k == "llm" and t == "19:20"]

        def group_state(indices: list[int], total_label: str = "") -> tuple[str, str]:
            if not indices:
                return "wait", ""
            statuses = [self._status[i] for i in indices]
            if any("运行中" in s or "监控中" in s or "排队中" in s for s in statuses):
                done_n = sum(1 for i in indices if i in self._executed)
                nxt = next((self.SCHEDULE[i][0] for i in indices if i not in self._executed and i not in self._missed), "")
                detail = f"已执行 {done_n}/{len(indices)}" + (f" · 下一次 {nxt}" if nxt else "")
                return "run", detail if len(indices) > 1 else statuses[0]
            if any("失败" in s for s in statuses):
                return "error", "存在失败项，请查看日志"
            done_n = sum(1 for i in indices if i in self._executed)
            miss_n = sum(1 for i in indices if i in self._missed)
            if done_n == len(indices):
                return "done", f"已完成 {done_n}/{len(indices)}" if len(indices) > 1 else statuses[0]
            if done_n + miss_n == len(indices):
                return "done", f"完成 {done_n} · 跳过/结束 {miss_n}" if len(indices) > 1 else statuses[0]
            if done_n > 0:
                nxt = next((self.SCHEDULE[i][0] for i in indices if i not in self._executed and i not in self._missed), "")
                return "run", f"已完成 {done_n}/{len(indices)}" + (f" · 下一次 {nxt}" if nxt else "")
            return "wait", total_label

        return [
            ("09:31–10:00", "开盘买入监控", *group_state(buy_idx, "每分钟匹配买入计划")),
            ("09:35–14:50", "出场监控 · 每 15 分钟", *group_state(exit_idx, f"共 {len(exit_idx)} 次检查")),
            ("盘中", "LLM 复核 ×4", *group_state(intraday_llm, "10:05 / 11:05 / 13:35 / 14:50")),
            ("19:00", "收盘全市场扫描", *group_state(scan_idx, "强制刷新日 K")),
            ("19:10", "生成次日计划", *group_state(plan_idx, "计算仓位与买入上限")),
            ("19:20", "智能配仓复核", *group_state(night_llm, "LLM 给出次日买入比例")),
        ]

    def _render_timeline(self) -> None:
        clear_layout(self.timeline_layout)
        for tm, title, state, detail in self.summary_milestones():
            row = QFrame()
            row.setObjectName("subCard" if state == "run" else "")
            if state != "run":
                row.setStyleSheet(f"border-bottom:1px solid {LINE}; background:transparent;")
            rl = QHBoxLayout(row)
            rl.setContentsMargins(12, 10, 12, 10)
            rl.setSpacing(12)

            dot_col = DN if state == "done" else AMBER if state == "run" else WARN if state == "error" else T4
            rl.addWidget(StatusDot(dot_col, size=8, glow=(state == "run")), 0, Qt.AlignTop)

            mid = QVBoxLayout()
            mid.setSpacing(3)
            top_l = QHBoxLayout()
            tl = QLabel(tm)
            tl.setFixedWidth(92)
            tl.setStyleSheet(f"color:{T3}; font-family:{FONT_MONO}; font-size:11px;")
            nl = QLabel(title)
            nl.setStyleSheet(f"color:{T3 if state == 'wait' else T1}; font-size:13px; font-weight:500;")
            top_l.addWidget(tl)
            top_l.addWidget(nl, 1)
            b_text, b_var = {
                "done": ("完成", "dn"),
                "run": ("进行中", "am"),
                "error": ("异常", "warn"),
                "wait": ("待执行", "ol"),
            }.get(state, ("待执行", "ol"))
            top_l.addWidget(Tag(b_text, b_var))
            mid.addLayout(top_l)

            if detail:
                dl = QLabel(detail)
                dl.setStyleSheet(f"color:{T3}; font-size:11px; padding-left:92px;")
                mid.addWidget(dl)

            rl.addLayout(mid, 1)
            self.timeline_layout.addWidget(row)
        self.timeline_layout.addStretch(1)

    def _emit_state(self) -> None:
        enabled = self.enabled.isChecked()
        self.status_tag.setText("运行中" if enabled else "未开启")
        self.status_tag.set_variant("dn" if enabled else "mut")
        nxt = next(
            (self.SCHEDULE[i][0] for i in range(len(self.SCHEDULE)) if i not in self._executed and i not in self._missed),
            "今日完成",
        )
        self.state_changed.emit(enabled, f"下一步 {nxt}" if enabled else "未开启")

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
        self._emit_state()
        self._render_timeline()

    def _reset_day(self) -> None:
        self._day = datetime.now().strftime("%Y-%m-%d")
        self._executed.clear()
        self._missed.clear()
        self._queue.clear()
        self._last_buy_check = ""
        self._status = ["待执行" if datetime.now().weekday() < 5 else "非交易日"] * len(self.SCHEDULE)
        for index, text in enumerate(self._status):
            self._set_status(index, text)
        self._render_timeline()
        self._emit_state()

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
        self._render_timeline()
        self._emit_state()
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
        self._render_timeline()
        _hhmm, label, kind = self.SCHEDULE[index]
        self.log.appendPlainText(f"[{datetime.now():%H:%M:%S}] 启动 · {label}")
        if kind == "buy_window":
            self.worker.submit("auto_buy", self.worker.client.paper_auto_open)
        elif kind == "exit":
            self.worker.submit("auto_exit", self.worker.client.paper_auto_exit)
        elif kind == "llm":
            self.worker.submit_action("auto_llm", "llm-analyze", {"focus": "all", "automatic": True})
        elif kind == "scan":
            self.worker.submit_action("auto_scan", "scan", {"workers": 8, "cache_hours": 0})
        else:
            self.worker.submit_action("auto_plan", "plan", {})

    def _set_status(self, row: int, text: str) -> None:
        self._status[row] = text
        item = self.status_table.item(row, 2)
        if item is not None:
            item.setText(text)
            if text.startswith("✓"):
                item.setForeground(QColor(DN))
            elif "运行" in text or "监控" in text:
                item.setForeground(QColor(AMBER))
            elif "失败" in text or "✗" in text:
                item.setForeground(QColor(WARN))
            else:
                item.setForeground(QColor(T3))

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
                    self._set_status(index, f"✓ {now}" if executed_count else "无可执行计划")
                elif current_minutes > 10 * 60:
                    self._executed.add(index)
                    self._set_status(index, "买入窗口结束")
                else:
                    self._set_status(index, "监控中…")
            self._running = False
            self._current_index = None
            executed_count = len((data or {}).get("executed") or [])
            self.log.appendPlainText(f"[{now}] Paper 买入监控：成交 {executed_count}，待机会 {pending}")
            self._render_timeline()
            self._emit_state()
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
            if kind == "auto_exit":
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
        self._render_timeline()
        self._emit_state()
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
            self.log.appendPlainText(f"[{now:%H:%M:%S}] ✗ Paper 买入监控：{message}")
            self._render_timeline()
            self._emit_state()
            self._pump()
            return
        if index is not None:
            self._executed.add(index)
            self._set_status(index, "✗ 失败")
        self._running = False
        self._current_index = None
        if kind == "auto_scan":
            for idx, (_hhmm, _label, task_kind) in enumerate(self.SCHEDULE):
                if task_kind == "plan" and idx not in self._executed:
                    self._missed.add(idx)
                    self._set_status(idx, "扫描失败，跳过")
            self._queue = [idx for idx in self._queue if self.SCHEDULE[idx][2] != "plan"]
        self.log.appendPlainText(f"[{datetime.now():%H:%M:%S}] ✗ {kind}: {message}")
        self._render_timeline()
        self._emit_state()
        self._pump()
