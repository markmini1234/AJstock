"""Main window and API subprocess lifecycle for the native desktop panel."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from typing import Any

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QStackedWidget,
    QStatusBar,
    QWidget,
)

from panel.api_client import ApiClient, ApiWorker
from panel.pages import (
    ActionsPage,
    AutoPage,
    BacktestPage,
    LlmPage,
    LogsPage,
    OverviewPage,
    PlanPage,
    PositionsPage,
    SignalsPage,
    StrategyPage,
    TdxPage,
)
from panel.runtime import default_config_path, is_frozen, tdx_binary_path, tdx_work_dir
from panel.theme import AMBER, BG, DN, FONT_MONO, T2, T3, UP, WARN
from panel.widgets import NavPanel


PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PANEL_API_VERSION = 5
TDX_DEFAULT_URL = "http://127.0.0.1:8080"


def _tdx_healthy(url: str = TDX_DEFAULT_URL, timeout: float = 1.5) -> bool:
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/", timeout=timeout) as response:
            if response.status != 200:
                return False
            body = response.read().decode("utf-8", errors="ignore")
            return '"status":"running"' in body or '"status": "running"' in body or "running" in body
    except Exception:
        return False


class TdxServiceManager(QThread):
    ready = Signal(bool)
    failed = Signal(str)

    def __init__(self, url: str = TDX_DEFAULT_URL, parent=None) -> None:
        super().__init__(parent)
        self.url = url.rstrip("/")
        self.proc: subprocess.Popen | None = None
        self.external = False
        self._log_handle = None

    def run(self) -> None:
        if _tdx_healthy(self.url, timeout=1.5):
            self.external = True
            self.ready.emit(True)
            return
        binary = tdx_binary_path()
        if not binary:
            self.failed.emit("未找到本地 TDX 服务程序")
            return
        work_dir = tdx_work_dir()
        os.makedirs(work_dir, exist_ok=True)
        env = os.environ.copy()
        env.setdefault("TDX_POOL_SIZE", "6")
        popen_kwargs: dict[str, Any] = {}
        if sys.platform == "win32":
            popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        try:
            log_path = os.path.join(work_dir, "tdx_service.log")
            self._log_handle = open(log_path, "a", encoding="utf-8")
            self.proc = subprocess.Popen(
                [binary],
                cwd=work_dir,
                env=env,
                stdout=self._log_handle,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                **popen_kwargs,
            )
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"启动 TDX 8080 失败：{exc}")
            return
        for _ in range(30):
            if _tdx_healthy(self.url, timeout=1.0):
                self.ready.emit(False)
                return
            if self.proc.poll() is not None:
                self.failed.emit(f"TDX 8080 进程退出，代码 {self.proc.returncode}")
                return
            time.sleep(0.5)
        self.failed.emit("TDX 8080 15 秒内未就绪")

    def stop(self) -> None:
        if not self.external and self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=4)
            except Exception:
                self.proc.kill()
        if self._log_handle is not None:
            try:
                self._log_handle.close()
            except Exception:
                pass
            self._log_handle = None


def _health(port: int, timeout: float = 1.0) -> dict | None:
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/api/health",
            timeout=timeout,
        ) as response:
            if response.status != 200:
                return None
            value = json.loads(response.read())
            return value if isinstance(value, dict) else None
    except Exception:
        return None


def choose_api_port(start: int = 8800) -> int:
    """Reuse a compatible service or choose a free nearby port."""
    for port in range(start, start + 12):
        health = _health(port, timeout=0.45)
        if health is None:
            return port
        if int(health.get("panel_api") or 0) >= PANEL_API_VERSION:
            return port
    return start


class ServerManager(QThread):
    ready = Signal(bool)
    failed = Signal(str)

    def __init__(self, port: int, config_path: str, parent=None) -> None:
        super().__init__(parent)
        self.port = port
        self.config_path = config_path
        self.proc: subprocess.Popen | None = None
        self.external = False

    def _healthy(self) -> bool:
        health = _health(self.port, timeout=2.0)
        return bool(health and int(health.get("panel_api") or 0) >= PANEL_API_VERSION)

    def run(self) -> None:
        if self._healthy():
            self.external = True
            self.ready.emit(True)
            return
        if is_frozen():
            command = [
                sys.executable,
                "--serve",
                "--port",
                str(self.port),
                "--config",
                self.config_path,
            ]
            cwd = os.path.dirname(os.path.abspath(self.config_path))
        else:
            command = [
                sys.executable,
                "-m",
                "positive_bias.api.server",
                "--port",
                str(self.port),
                "--config",
                self.config_path,
            ]
            cwd = PROJECT_DIR
        popen_kwargs: dict[str, Any] = {}
        if sys.platform == "win32":
            popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        try:
            self.proc = subprocess.Popen(
                command,
                cwd=cwd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                **popen_kwargs,
            )
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"启动 API 服务失败：{exc}")
            return
        for _ in range(60):
            if self._healthy():
                self.ready.emit(False)
                return
            if self.proc.poll() is not None:
                self.failed.emit(f"API 服务进程退出，代码 {self.proc.returncode}")
                return
            time.sleep(0.5)
        self.failed.emit("API 服务 30 秒内未就绪")

    def stop(self) -> None:
        if self.external or not self.proc or self.proc.poll() is not None:
            return
        self.proc.terminate()
        try:
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()


class MainWindow(QMainWindow):
    def __init__(self, port: int = 8800, config_path: str | None = None) -> None:
        super().__init__()
        self.port = choose_api_port(port)
        self.config_path = config_path or default_config_path()
        self.setWindowTitle("正乖离趋势延续 · TDX 管理面板")
        self.resize(1380, 860)
        self.setMinimumSize(1040, 680)
        self.client = ApiClient(port=self.port)
        self.worker = ApiWorker(self.client)

        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.stack = QStackedWidget()

        self.auto_page = AutoPage(self.worker)
        self.page_specs = [
            ("数据概览", "overview", OverviewPage(self.worker, on_navigate=self.navigate_to, auto_page=self.auto_page)),
            ("LLM 智控", "llm", LlmPage(self.worker)),
            ("正乖离信号", "signals", SignalsPage(self.worker, on_navigate=self.navigate_to)),
            ("买入计划", "plan", PlanPage(self.worker)),
            ("Paper 持仓", "positions", PositionsPage(self.worker)),
            ("策略管理", "strategy", StrategyPage(self.worker)),
            ("策略回测", "backtest", BacktestPage(self.worker)),
            ("TDX 链路", "tdx", TdxPage(self.worker)),
            ("动作执行", "actions", ActionsPage(self.worker)),
            ("自动模式", "auto", self.auto_page),
            ("决策日志", "logs", LogsPage(self.worker)),
        ]
        self._key_to_row = {key: i for i, (_, key, _) in enumerate(self.page_specs)}
        for _, _, page in self.page_specs:
            self.stack.addWidget(page)
        self.nav = NavPanel(
            [(label, key) for label, key, _ in self.page_specs],
            self._navigate,
        )
        root.addWidget(self.nav)
        root.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        # Status bar
        status = QStatusBar()
        self.setStatusBar(status)
        self.status_label = QLabel("启动本地 API…")
        self.status_label.setStyleSheet(f"color:{T2}; padding-left:10px; font-size:11px;")
        self.status_route = QLabel("")
        self.status_route.setStyleSheet(f"color:{T3}; padding-left:14px; font-size:11px;")
        self.status_llm = QLabel("")
        self.status_llm.setStyleSheet(f"color:{T3}; padding-left:14px; font-size:11px;")
        self.status_right = QLabel("30s 自动刷新 · ⌘R 刷新 · ⌘1-9 切页")
        self.status_right.setStyleSheet(
            f"color:{T3}; padding-right:12px; font-family:{FONT_MONO}; font-size:11px;"
        )
        status.addWidget(self.status_label)
        status.addWidget(self.status_route)
        status.addWidget(self.status_llm, 1)
        status.addPermanentWidget(self.status_right)

        # Global shortcuts
        QShortcut(QKeySequence("Ctrl+R"), self, self._refresh_current)
        QShortcut(QKeySequence(Qt.Key_F5), self, self._refresh_current)
        for idx in range(min(9, len(self.page_specs))):
            QShortcut(
                QKeySequence(f"Ctrl+{idx + 1}"),
                self,
                lambda i=idx: self.nav.select(i),
            )

        self.worker.signals.done.connect(self._sync_global_state)
        self.auto_page.state_changed.connect(self._sync_auto_badge)

        self._ready = False
        self.nav.select(0)

        self.tdx_manager = TdxServiceManager(TDX_DEFAULT_URL, self)
        self.tdx_manager.ready.connect(self._tdx_ready)
        self.tdx_manager.failed.connect(self._tdx_failed)
        self.tdx_manager.start()

        self.server = ServerManager(self.port, self.config_path, self)
        self.server.ready.connect(self._server_ready)
        self.server.failed.connect(self._server_failed)
        self.server.start()

        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self._refresh_current)
        self.refresh_timer.start(30_000)

    def navigate_to(self, key: str) -> None:
        row = self._key_to_row.get(key)
        if row is not None:
            self.nav.select(row)

    def _navigate(self, row: int, key: str) -> None:
        del key
        self.stack.setCurrentIndex(row)
        if self._ready:
            self._refresh_current()

    def _refresh_current(self) -> None:
        page = self.stack.currentWidget()
        if page is not None:
            page.reload()

    def _sync_global_state(self, kind: str, data: Any) -> None:
        if not isinstance(data, dict):
            return
        if kind in {"overview", "signals", "plan", "positions", "backtest", "tdx", "logs"}:
            signals = data.get("signals") or []
            plans = (data.get("plan") or {}).get("plans") or []
            positions = (data.get("paper") or {}).get("positions") or []
            llm = data.get("llm") or {}
            alerts = llm.get("position_alerts") or {}
            tdx = data.get("tdx") or {}

            self.nav.set_badge("signals", str(len(signals)) if signals else "", "mut")
            self.nav.set_badge("plan", str(len(plans)) if plans else "", "mut")
            self.nav.set_badge("positions", str(len(positions)) if positions else "", "mut")
            self.nav.set_badge("llm", str(len(alerts)) if alerts else "", "warn")

            online = bool(tdx.get("online"))
            lat = tdx.get("latency_ms")
            if online and lat is not None:
                self.nav.set_badge("tdx", f"{float(lat):.0f}ms", "dn")
                self.nav.set_tdx_state(f"{float(lat):.0f} ms", DN)
            elif online:
                self.nav.set_badge("tdx", "在线", "dn")
                self.nav.set_tdx_state("ONLINE", DN)
            else:
                self.nav.set_badge("tdx", "离线", "warn")
                self.nav.set_tdx_state("OFFLINE", WARN)

            route = " → ".join(tdx.get("route") or [])
            if route:
                self.status_route.setText(f"路由 {route}")
            model = llm.get("model_used") or ""
            if model:
                self.status_llm.setText(f"LLM {model}")
            now_str = datetime.now().strftime("%H:%M:%S")
            self.status_right.setText(f"30s 自动刷新 · 上次 {now_str} · ⌘R 刷新 · ⌘1-9 切页")

    def _sync_auto_badge(self, enabled: bool, summary: str) -> None:
        if enabled:
            self.nav.set_badge("auto", "运行", "dn")
            self.nav.set_auto_state(summary or "运行中", AMBER)
        else:
            self.nav.set_badge("auto", "", "mut")
            self.nav.set_auto_state("未开启", T3)

    def _tdx_ready(self, external: bool) -> None:
        tag = "复用 8080" if external else "自启 8080"
        self.nav.set_tdx_state(tag, DN)
        if self._ready:
            self._refresh_current()

    def _tdx_failed(self, message: str) -> None:
        self.nav.set_tdx_state("离线", WARN)
        if self.status_route.text() == "":
            self.status_route.setText(message)

    def _server_ready(self, external: bool) -> None:
        self._ready = True
        source = "复用已有服务" if external else "自启子进程"
        self.status_label.setText(f"API 就绪 · 127.0.0.1:{self.port} · {source}")
        self.status_label.setStyleSheet(f"color:{DN}; padding-left:10px; font-size:11px;")
        self.nav.set_api_state(f":{self.port}", DN)
        self._refresh_current()

    def _server_failed(self, message: str) -> None:
        self.status_label.setText(message)
        self.status_label.setStyleSheet(f"color:{UP}; padding-left:10px; font-size:11px;")
        self.nav.set_api_state("失败", WARN)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Refresh:
            self._refresh_current()
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self.server.stop()
        self.tdx_manager.stop()
        super().closeEvent(event)
