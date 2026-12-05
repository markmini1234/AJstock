#!/usr/bin/env python3
"""Native PySide6 desktop panel (and frozen-app --serve entrypoint).

Usage:
  python3 -m panel.app
  python3 -m panel.app --port 8801
  python3 -m panel.app --serve --port 8800 --config config.json
"""

from __future__ import annotations

import argparse
import os
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description="正乖离 TDX 桌面面板")
    parser.add_argument("--port", type=int, default=8800)
    parser.add_argument("--config", default=None)
    parser.add_argument("--serve", action="store_true", help="仅运行本地 API 服务（供打包后子进程使用）")
    args = parser.parse_args()

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if root not in sys.path:
        sys.path.insert(0, root)

    from panel.runtime import default_config_path

    config_path = args.config or default_config_path()

    if args.serve:
        from positive_bias.api.server import run_server

        return run_server(config_path, port=args.port, open_browser=False)

    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication

    from panel.main_window import MainWindow
    from panel.theme import QSS

    app = QApplication(sys.argv[:1])
    app.setFont(QFont("PingFang SC", 13))
    app.setStyleSheet(QSS)
    app.setApplicationName("正乖离 TDX 管理面板")
    window = MainWindow(port=args.port, config_path=config_path)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
