"""Small in-process background job registry for long dashboard actions."""

from __future__ import annotations

import threading
import uuid
from collections import OrderedDict
from datetime import datetime
from typing import Any, Callable


class JobManager:
    def __init__(self, max_jobs: int = 50) -> None:
        self._lock = threading.RLock()
        self._jobs: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._max_jobs = max_jobs

    def _trim(self) -> None:
        while len(self._jobs) > self._max_jobs:
            self._jobs.popitem(last=False)

    def start(
        self,
        name: str,
        target: Callable[[Callable[[str], None]], Any],
    ) -> dict[str, Any]:
        job_id = uuid.uuid4().hex[:12]
        job = {
            "id": job_id,
            "name": name,
            "status": "running",
            "message": "任务已启动",
            "started_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "finished_at": None,
            "result": None,
            "error": "",
            "logs": [],
        }
        with self._lock:
            self._jobs[job_id] = job
            self._trim()

        def progress(message: str) -> None:
            with self._lock:
                current = self._jobs.get(job_id)
                if not current:
                    return
                current["message"] = message
                current["logs"].append(message)
                current["logs"] = current["logs"][-30:]

        def runner() -> None:
            try:
                result = target(progress)
                with self._lock:
                    current = self._jobs[job_id]
                    current["status"] = "done"
                    current["message"] = "任务完成"
                    current["result"] = result
                    current["finished_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
            except Exception as exc:  # noqa: BLE001 - surfaced to UI
                progress(f"{type(exc).__name__}: {exc}")
                with self._lock:
                    current = self._jobs[job_id]
                    current["status"] = "error"
                    current["message"] = "任务失败"
                    current["error"] = f"{type(exc).__name__}: {exc}"
                    current["finished_at"] = datetime.now().astimezone().isoformat(timespec="seconds")

        threading.Thread(target=runner, name=f"panel-{name}-{job_id}", daemon=True).start()
        with self._lock:
            return dict(self._jobs[job_id])

    def get(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return dict(job) if job else None

    def list(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(job) for job in list(self._jobs.values())[-limit:]][::-1]
