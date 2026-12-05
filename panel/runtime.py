"""Runtime path resolution for source and frozen macOS .app executions."""

from __future__ import annotations

import json
import os
import sys
from typing import Any


PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def bundle_dir() -> str:
    if is_frozen():
        return str(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)))
    return PROJECT_DIR


def app_support_dir() -> str:
    if not is_frozen():
        return PROJECT_DIR
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        root = os.path.join(base, "PositiveBias")
    elif sys.platform == "darwin":
        root = os.path.expanduser("~/Library/Application Support/PositiveBias")
    else:
        root = os.path.expanduser("~/.local/share/PositiveBias")
    os.makedirs(root, exist_ok=True)
    return root


def default_config_path() -> str:
    if not is_frozen():
        return os.path.join(PROJECT_DIR, "config.json")
    root = app_support_dir()
    data_root = os.path.join(root, "data")
    os.makedirs(data_root, exist_ok=True)
    bundled_universe = os.path.join(bundle_dir(), "data", "universe_hs.json")
    target_universe = os.path.join(data_root, "universe_hs.json")
    if os.path.isfile(bundled_universe) and not os.path.exists(target_universe):
        import shutil

        shutil.copy2(bundled_universe, target_universe)
    target = os.path.join(root, "config.json")
    if not os.path.exists(target):
        template = os.path.join(bundle_dir(), "config.json")
        cfg: dict[str, Any] = {}
        if os.path.exists(template):
            with open(template, "r", encoding="utf-8") as handle:
                cfg = json.load(handle)
        cfg.setdefault("data", {})["data_dir"] = data_root
        with open(target, "w", encoding="utf-8") as handle:
            json.dump(cfg, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    return target


def tdx_binary_path() -> str | None:
    exe_name = "tdx_service.exe" if sys.platform == "win32" else "tdx_service"
    env_bin = os.environ.get("TDX_SERVICE_BIN", "").strip()
    candidates = [
        env_bin,
        os.path.join(bundle_dir(), "bin", exe_name),
        os.path.join(PROJECT_DIR, "packaging", "bin", exe_name),
        os.path.expanduser(f"~/Downloads/retire50/data/tdx_service/{exe_name}"),
    ]
    for path in candidates:
        if path and os.path.isfile(path) and (sys.platform == "win32" or os.access(path, os.X_OK)):
            return path
    return None


def tdx_work_dir() -> str:
    if is_frozen():
        path = os.path.join(app_support_dir(), "tdx")
        os.makedirs(path, exist_ok=True)
        return path
    downloads_tdx = os.path.expanduser("~/Downloads/tdx")
    if os.path.isdir(downloads_tdx):
        return downloads_tdx
    path = os.path.join(PROJECT_DIR, "data", "tdx_service")
    os.makedirs(path, exist_ok=True)
    return path
