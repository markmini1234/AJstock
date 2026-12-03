"""Main window and API subprocess lifecycle for the native desktop panel."""

from __future__ import annotations

import os
import json
import subprocess
import sys
import time
import urllib.request

from PySide6.QtCore import Qt, QThread, QTimer, Signal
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
    TdxPage,
)
from panel.theme import AMBER, BG, FG_DIM, GREEN, RED
from panel.widgets import NavPanel


PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PANEL_API_VERSION = 4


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
        command = [
            sys.executable,
            "-m",
            "positive_bias.api.server",
            "--port",
            str(self.port),
            "--config",
            self.config_path,
        ]
        try:
            self.proc = subprocess.Popen(
                command,
                cwd=PROJECT_DIR,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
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
        self.config_path = config_path or os.path.join(PROJECT_DIR, "config.json")
        self.setWindowTitle("正乖离趋势延续 · TDX 管理面板")
        self.resize(1240, 790)
        self.setMinimumSize(1040, 680)
        self.client = ApiClient(port=self.port)
        self.worker = ApiWorker(self.client)

        central = QWidget()
        central.setStyleSheet(f"background:{BG};")
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.stack = QStackedWidget()
        self.page_specs = [
            ("数据概览", "overview", OverviewPage(self.worker)),
            ("LLM 智控", "llm", LlmPage(self.worker)),
            ("正乖离信号", "signals", SignalsPage(self.worker)),
            ("买入计划", "plan", PlanPage(self.worker)),
            ("Paper 持仓", "positions", PositionsPage(self.worker)),
            ("策略回测", "backtest", BacktestPage(self.worker)),
            ("TDX 链路", "tdx", TdxPage(self.worker)),
            ("动作执行", "actions", ActionsPage(self.worker)),
            ("自动模式", "auto", AutoPage(self.worker)),
            ("决策日志", "logs", LogsPage(self.worker)),
        ]
        for _, _, page in self.page_specs:
            self.stack.addWidget(page)
        self.nav = NavPanel(
            [(label, key) for label, key, _ in self.page_specs],
            self._navigate,
        )
        root.addWidget(self.nav)
        root.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        status = QStatusBar()
        self.setStatusBar(status)
        self.status_label = QLabel("启动本地 API…")
        self.status_label.setStyleSheet(f"color:{FG_DIM};padding-left:8px;")
        self.status_right = QLabel("PAPER ONLY")
        self.status_right.setStyleSheet(f"color:{AMBER};padding-right:10px;")
        status.addWidget(self.status_label, 1)
        status.addPermanentWidget(self.status_right)

        self._ready = False
        self.nav.select(0)
        self.server = ServerManager(self.port, self.config_path, self)
        self.server.ready.connect(self._server_ready)
        self.server.failed.connect(self._server_failed)
        self.server.start()

        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self._refresh_current)
        self.refresh_timer.start(30_000)

    def _navigate(self, row: int, key: str) -> None:
        del key
        self.stack.setCurrentIndex(row)
        if self._ready:
            self._refresh_current()

    def _refresh_current(self) -> None:
        page = self.stack.currentWidget()
        if page is not None:
            page.reload()

    def _server_ready(self, external: bool) -> None:
        self._ready = True
        source = "复用已有服务" if external else "自启 API 子进程"
        self.status_label.setText(
            f"API 就绪 · 127.0.0.1:{self.port} · {source} · 数据源 TDX"
        )
        self.status_label.setStyleSheet(f"color:{GREEN};padding-left:8px;")
        self._refresh_current()

    def _server_failed(self, message: str) -> None:
        self.status_label.setText(message)
        self.status_label.setStyleSheet(f"color:{RED};padding-left:8px;")

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Refresh:
            self._refresh_current()
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        self.server.stop()
        super().closeEvent(event)
