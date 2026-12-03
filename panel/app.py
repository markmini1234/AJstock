#!/usr/bin/env python3
"""Native PySide6 desktop panel.

Usage:
  python3 -m panel.app
  python3 -m panel.app --port 8801
"""

from __future__ import annotations

import argparse
import os
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description="正乖离 TDX 桌面面板")
    parser.add_argument("--port", type=int, default=8800)
    parser.add_argument("--config", default=None)
    args = parser.parse_args()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if root not in sys.path:
        sys.path.insert(0, root)

    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication

    from panel.main_window import MainWindow
    from panel.theme import QSS

    app = QApplication(sys.argv[:1])
    app.setFont(QFont("Avenir Next", 13))
    app.setStyleSheet(QSS)
    app.setApplicationName("正乖离 TDX 管理面板")
    window = MainWindow(port=args.port, config_path=args.config)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
