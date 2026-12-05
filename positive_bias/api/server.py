"""Local HTTP server for the positive-bias desktop dashboard."""

from __future__ import annotations

import argparse
import json
import os
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

from positive_bias.services.actions import (
    backtest_action,
    paper_buy_action,
    paper_auto_exit_action,
    paper_auto_open_action,
    paper_reset_action,
    paper_sell_action,
    plan_action,
    scan_action,
)
from positive_bias.services.config import DEFAULT_CONFIG_PATH, load_config
from positive_bias.services.jobs import JobManager
from positive_bias.services.llm import (
    llm_analysis_action,
    llm_config_action,
    llm_model_action,
    llm_status,
)
from positive_bias.services.panel import render_panel
from positive_bias.services.panel_data import build_panel_data, load_cached_bars
from positive_bias.services.strategy import (
    activate_strategy_profile_action,
    delete_strategy_profile_action,
    save_active_strategy_action,
    save_strategy_profile_action,
    strategy_state,
)


JOB_ACTIONS = {
    "scan": scan_action,
    "plan": plan_action,
    "backtest": backtest_action,
    "llm-analyze": llm_analysis_action,
}
PAPER_ACTIONS = {
    "paper-buy": paper_buy_action,
    "paper-sell": paper_sell_action,
    "paper-reset": paper_reset_action,
    "paper-auto-open": paper_auto_open_action,
    "paper-auto-exit": paper_auto_exit_action,
}
LLM_ACTIONS = {
    "llm-config": llm_config_action,
    "llm-model": llm_model_action,
}
STRATEGY_ACTIONS = {
    "strategy-save": save_active_strategy_action,
    "strategy-profile-save": save_strategy_profile_action,
    "strategy-profile-activate": activate_strategy_profile_action,
    "strategy-profile-delete": delete_strategy_profile_action,
}

_PANEL_LOCK = threading.RLock()
_PANEL_CACHE: dict[str, Any] = {"at": 0.0, "config": "", "data": None}
PANEL_CACHE_SECONDS = 25.0


def _panel_data(config_path: str, *, force: bool = False) -> dict[str, Any]:
    now = time.monotonic()
    with _PANEL_LOCK:
        cached = _PANEL_CACHE.get("data")
        if (
            not force
            and cached is not None
            and _PANEL_CACHE.get("config") == config_path
            and now - float(_PANEL_CACHE.get("at") or 0.0) <= PANEL_CACHE_SECONDS
        ):
            return cached
        data = build_panel_data(load_config(config_path))
        _PANEL_CACHE.update({"at": now, "config": config_path, "data": data})
        return data


def _clear_panel_cache() -> None:
    with _PANEL_LOCK:
        _PANEL_CACHE.update({"at": 0.0, "config": "", "data": None})


def make_handler(config_path: str, jobs: JobManager):
    class PanelHandler(BaseHTTPRequestHandler):
        server_version = "PositiveBiasPanel/1.0"

        def _send(
            self,
            payload: Any,
            status: int = 200,
            content_type: str = "application/json; charset=utf-8",
        ) -> None:
            if isinstance(payload, (dict, list)):
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            elif isinstance(payload, bytes):
                body = payload
            else:
                body = str(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0:
                return {}
            value = json.loads(self.rfile.read(length))
            if not isinstance(value, dict):
                raise ValueError("request body must be a JSON object")
            return value

        def do_GET(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            try:
                if path in ("/", "/panel", "/index.html"):
                    data = _panel_data(config_path)
                    self._send(
                        render_panel(data, live=True),
                        content_type="text/html; charset=utf-8",
                    )
                    return
                if path == "/favicon.ico":
                    self._send(b"", 204, "image/x-icon")
                    return
                if path == "/api/panel":
                    self._send(_panel_data(config_path))
                    return
                if path == "/api/llm":
                    self._send(llm_status(load_config(config_path)))
                    return
                if path == "/api/strategy":
                    self._send(strategy_state(load_config(config_path)))
                    return
                if path.startswith("/api/bars/"):
                    code = path.rsplit("/", 1)[-1]
                    bars = load_cached_bars(load_config(config_path), code, limit=60)
                    self._send({"code": code, "bars": bars})
                    return
                if path == "/api/health":
                    data = _panel_data(config_path)
                    self._send(
                        {
                            "ok": True,
                            "panel_api": 5,
                            "capabilities": [
                                "panel",
                                "jobs",
                                "paper-auto-open",
                                "paper-auto-exit",
                                "llm",
                                "llm-config",
                                "llm-analyze",
                                "strategy",
                            ],
                            "tdx": data.get("tdx"),
                            "strategy_name": data.get("strategy_name"),
                            "generated_at": data.get("generated_at"),
                        }
                    )
                    return
                if path == "/api/jobs":
                    self._send({"jobs": jobs.list()})
                    return
                if path.startswith("/api/jobs/"):
                    job = jobs.get(path.rsplit("/", 1)[-1])
                    if not job:
                        self._send({"error": "job not found"}, 404)
                    else:
                        self._send(job)
                    return
                self._send({"error": f"unknown path: {path}"}, 404)
            except Exception as exc:  # noqa: BLE001 - API boundary
                self._send({"error": f"{type(exc).__name__}: {exc}"}, 500)

        def do_POST(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if not path.startswith("/api/actions/"):
                self._send({"error": f"unknown path: {path}"}, 404)
                return
            origin = self.headers.get("Origin")
            host = self.headers.get("Host", "").lower()
            port = getattr(self.server, "server_port", 8800)
            allowed_hosts = {
                f"127.0.0.1:{port}",
                f"localhost:{port}",
                f"[::1]:{port}",
                "127.0.0.1:8800",
                "localhost:8800",
                "[::1]:8800",
            }
            if host not in allowed_hosts:
                self._send({"error": "invalid local Host"}, 403)
                return
            if origin:
                parsed_origin = urlparse(origin)
                origin_host = (parsed_origin.netloc or "").lower()
                if parsed_origin.scheme not in {"http", "https"} or origin_host != host:
                    self._send({"error": "cross-origin action request rejected"}, 403)
                    return
            action = path.rsplit("/", 1)[-1]
            try:
                body = self._json_body()
                cfg = load_config(config_path)
                if action in PAPER_ACTIONS:
                    self._send(PAPER_ACTIONS[action](cfg, body))
                    _clear_panel_cache()
                    return
                if action in LLM_ACTIONS:
                    self._send(LLM_ACTIONS[action](cfg, body))
                    _clear_panel_cache()
                    return
                if action in STRATEGY_ACTIONS:
                    self._send(STRATEGY_ACTIONS[action](cfg, body))
                    _clear_panel_cache()
                    return
                if action in JOB_ACTIONS:
                    options = (
                        body.get("options")
                        if isinstance(body.get("options"), dict)
                        else {}
                    )
                    target = JOB_ACTIONS[action]

                    def run(progress):
                        result = target(load_config(config_path), options, progress)
                        _clear_panel_cache()
                        return result

                    self._send(jobs.start(action, run), 202)
                    return
                self._send({"error": f"unknown action: {action}"}, 404)
            except (ValueError, RuntimeError) as exc:
                self._send({"error": str(exc)}, 400)
            except Exception as exc:  # noqa: BLE001
                self._send({"error": f"{type(exc).__name__}: {exc}"}, 500)

        def log_message(self, fmt: str, *args: Any) -> None:
            del fmt, args

    return PanelHandler


def create_server(
    config_path: str,
    *,
    host: str = "127.0.0.1",
    port: int = 8800,
) -> ThreadingHTTPServer:
    jobs = JobManager()
    server = ThreadingHTTPServer((host, port), make_handler(config_path, jobs))
    server.jobs = jobs  # type: ignore[attr-defined]
    return server


def run_server(
    config_path: str,
    *,
    host: str = "127.0.0.1",
    port: int = 8800,
    open_browser: bool = False,
) -> int:
    server = create_server(config_path, host=host, port=port)
    url = f"http://{host}:{port}/"
    print(f"正乖离面板已启动: {url}")
    print("仅监听本机；所有买卖动作均为 paper，不会发送真实委托。")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n面板已停止")
    finally:
        server.server_close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="正乖离本地桌面面板")
    parser.add_argument("--config", default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8800)
    parser.add_argument("--open", action="store_true", help="启动后打开浏览器")
    args = parser.parse_args(argv)
    return run_server(
        args.config,
        host=args.host,
        port=args.port,
        open_browser=args.open,
    )


if __name__ == "__main__":
    raise SystemExit(main())
