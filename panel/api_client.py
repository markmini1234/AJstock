"""urllib API client and Qt thread-pool wrappers for the native panel."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


DEFAULT_PORT = 8800


class ApiClient:
    def __init__(self, port: int = DEFAULT_PORT) -> None:
        self.base = f"http://127.0.0.1:{port}"

    def _open(self, method: str, path: str, body: dict[str, Any] | None = None, timeout: int = 60) -> Any:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            self.base + path,
            data=data,
            method=method,
            headers={"Content-Type": "application/json", "User-Agent": "positive-bias-panel/1"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as exc:
            try:
                message = json.loads(exc.read()).get("error", "")
            except Exception:
                message = ""
            raise RuntimeError(f"HTTP {exc.code}: {message or exc.reason}") from exc

    def panel(self) -> dict[str, Any]:
        return self._open("GET", "/api/panel")

    def start_action(self, action: str, options: dict[str, Any] | None = None) -> dict[str, Any]:
        return self._open("POST", f"/api/actions/{action}", {"options": options or {}})

    def job(self, job_id: str) -> dict[str, Any]:
        return self._open("GET", f"/api/jobs/{job_id}")

    def wait_job(self, job_id: str, progress: Callable[[str], None] | None = None) -> dict[str, Any]:
        last = ""
        while True:
            job = self.job(job_id)
            message = str(job.get("message") or "")
            if progress and message != last:
                progress(message)
                last = message
            if job.get("status") == "error":
                raise RuntimeError(
                    str(job.get("error") or job.get("message") or "后台任务失败")
                )
            if job.get("status") == "done":
                return job
            time.sleep(0.6)

    def paper_buy(self, body: dict[str, Any]) -> dict[str, Any]:
        return self._open("POST", "/api/actions/paper-buy", body)

    def paper_sell(self, body: dict[str, Any]) -> dict[str, Any]:
        return self._open("POST", "/api/actions/paper-sell", body)

    def paper_reset(self) -> dict[str, Any]:
        return self._open("POST", "/api/actions/paper-reset", {"confirm": True})

    def paper_auto_open(self) -> dict[str, Any]:
        return self._open("POST", "/api/actions/paper-auto-open", {})

    def paper_auto_exit(self) -> dict[str, Any]:
        return self._open("POST", "/api/actions/paper-auto-exit", {})

    def llm_status(self) -> dict[str, Any]:
        return self._open("GET", "/api/llm")

    def llm_save_model(self, body: dict[str, Any]) -> dict[str, Any]:
        return self._open("POST", "/api/actions/llm-model", body)

    def llm_save_config(self, body: dict[str, Any]) -> dict[str, Any]:
        return self._open("POST", "/api/actions/llm-config", body)

    def bars(self, code: str) -> dict[str, Any]:
        return self._open("GET", f"/api/bars/{code}")

    def strategy_state(self) -> dict[str, Any]:
        return self._open("GET", "/api/strategy")

    def strategy_save(self, body: dict[str, Any]) -> dict[str, Any]:
        return self._open("POST", "/api/actions/strategy-save", body)

    def strategy_profile_save(self, body: dict[str, Any]) -> dict[str, Any]:
        return self._open("POST", "/api/actions/strategy-profile-save", body)

    def strategy_profile_activate(self, profile_id: str) -> dict[str, Any]:
        return self._open("POST", "/api/actions/strategy-profile-activate", {"id": profile_id})

    def strategy_profile_delete(self, profile_id: str) -> dict[str, Any]:
        return self._open("POST", "/api/actions/strategy-profile-delete", {"id": profile_id})


class _Signals(QObject):
    done = Signal(str, object)
    error = Signal(str, str)
    progress = Signal(str, str)


class _Task(QRunnable):
    def __init__(self, signals: _Signals, kind: str, fn: Callable[[], Any]) -> None:
        super().__init__()
        self.signals = signals
        self.kind = kind
        self.fn = fn

    def run(self) -> None:
        try:
            self.signals.done.emit(self.kind, self.fn())
        except Exception as exc:  # noqa: BLE001 - UI boundary
            self.signals.error.emit(self.kind, str(exc))


class ApiWorker:
    def __init__(self, client: ApiClient) -> None:
        self.client = client
        self.signals = _Signals()
        self.pool = QThreadPool.globalInstance()
        # PySide may garbage-collect a QRunnable wrapper while Qt still owns the
        # C++ task. Keep recent tasks alive so repeated page refreshes are stable.
        self._tasks: list[_Task] = []

    def submit(self, kind: str, fn: Callable[[], Any]) -> None:
        task = _Task(self.signals, kind, fn)
        self._tasks.append(task)
        self._tasks = self._tasks[-128:]
        self.pool.start(task)

    def submit_panel(self, kind: str = "panel") -> None:
        self.submit(kind, self.client.panel)

    def submit_action(self, kind: str, action: str, options: dict[str, Any] | None = None) -> None:
        def run() -> dict[str, Any]:
            job = self.client.start_action(action, options)
            return self.client.wait_job(
                str(job["id"]),
                progress=lambda text: self.signals.progress.emit(kind, text),
            )

        self.submit(kind, run)
