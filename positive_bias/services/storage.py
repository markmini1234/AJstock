"""Runtime artifacts and append-only decision journal."""

from __future__ import annotations

import json
import os
from datetime import datetime
from typing import Any

from .config import resolve_path


def data_dir(cfg: dict[str, Any]) -> str:
    return resolve_path(cfg.get("data", {}).get("data_dir", "data")) or "data"


def ensure_data_dirs(cfg: dict[str, Any]) -> None:
    root = data_dir(cfg)
    for child in ("", "cache", "events"):
        os.makedirs(os.path.join(root, child), exist_ok=True)


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def write_json_artifact(cfg: dict[str, Any], name: str, value: Any) -> str:
    ensure_data_dirs(cfg)
    path = os.path.join(data_dir(cfg), name)
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(temp, path)
    return path


def read_json_artifact(cfg: dict[str, Any], name: str, default: Any = None) -> Any:
    path = os.path.join(data_dir(cfg), name)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return default


def load_json(path: str, default: Any = None) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return default


def save_json(path: str, value: Any) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(temp, path)


def append_decision_log(cfg: dict[str, Any], records: list[dict[str, Any]]) -> str:
    ensure_data_dirs(cfg)
    path = os.path.join(data_dir(cfg), "decision_log.jsonl")
    with open(path, "a", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
    return path
