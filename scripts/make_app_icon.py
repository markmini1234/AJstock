#!/usr/bin/env python3
"""Generate macOS AppIcon.icns with the warm-carbon amber '乖' seal."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QApplication


def render_icon(size: int) -> QImage:
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    painter = QPainter(img)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.TextAntialiasing, True)

    # macOS squircle-like outer padding (10%)
    pad = size * 0.08
    rect = QRectF(pad, pad, size - pad * 2, size - pad * 2)
    radius = rect.width() * 0.22

    # Warm carbon background tile
    bg_grad = QLinearGradient(0, rect.top(), 0, rect.bottom())
    bg_grad.setColorAt(0.0, QColor("#1c1712"))
    bg_grad.setColorAt(1.0, QColor("#0d0b09"))
    painter.setPen(QPen(QColor(232, 163, 61, 120), max(1.5, size * 0.012)))
    painter.setBrush(bg_grad)
    painter.drawRoundedRect(rect, radius, radius)

    # Inner amber seal
    in_pad = size * 0.19
    inner = QRectF(in_pad, in_pad, size - in_pad * 2, size - in_pad * 2)
    amber_grad = QLinearGradient(inner.topLeft(), inner.bottomRight())
    amber_grad.setColorAt(0.0, QColor("#f7c466"))
    amber_grad.setColorAt(1.0, QColor("#b8741f"))
    painter.setPen(QPen(QColor(255, 224, 150, 140), max(1.0, size * 0.008)))
    painter.setBrush(amber_grad)
    painter.drawRoundedRect(inner, inner.width() * 0.24, inner.width() * 0.24)

    # Serif '乖' glyph
    font = QFont("Songti SC")
    font.setPixelSize(int(size * 0.43))
    font.setWeight(QFont.Bold)
    painter.setFont(font)
    painter.setPen(QColor("#1b1106"))
    painter.drawText(inner.adjusted(0, -size * 0.01, 0, 0), Qt.AlignCenter, "乖")
    painter.end()
    return img


def main() -> int:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_dir = os.path.join(root, "packaging")
    iconset = os.path.join(out_dir, "AppIcon.iconset")
    icns_path = os.path.join(out_dir, "AppIcon.icns")
    os.makedirs(iconset, exist_ok=True)

    app = QApplication(sys.argv[:1])
    del app

    sizes = [16, 32, 128, 256, 512]
    for s in sizes:
        render_icon(s).save(os.path.join(iconset, f"icon_{s}x{s}.png"))
        render_icon(s * 2).save(os.path.join(iconset, f"icon_{s}x{s}@2x.png"))

    subprocess.run(["iconutil", "-c", "icns", iconset, "-o", icns_path], check=True)
    shutil.rmtree(iconset, ignore_errors=True)
    print(f"Generated {icns_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
