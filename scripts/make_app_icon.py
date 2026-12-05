#!/usr/bin/env python3
"""Generate macOS AppIcon.icns and Windows AppIcon.ico with the warm-carbon amber '乖' seal."""

from __future__ import annotations

import os
import shutil
import struct
import subprocess
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QApplication


def render_icon(size: int) -> QImage:
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    painter = QPainter(img)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.TextAntialiasing, True)

    pad = size * 0.08
    rect = QRectF(pad, pad, size - pad * 2, size - pad * 2)
    radius = rect.width() * 0.22

    bg_grad = QLinearGradient(0, rect.top(), 0, rect.bottom())
    bg_grad.setColorAt(0.0, QColor("#1c1712"))
    bg_grad.setColorAt(1.0, QColor("#0d0b09"))
    painter.setPen(QPen(QColor(232, 163, 61, 120), max(1.5, size * 0.012)))
    painter.setBrush(bg_grad)
    painter.drawRoundedRect(rect, radius, radius)

    in_pad = size * 0.19
    inner = QRectF(in_pad, in_pad, size - in_pad * 2, size - in_pad * 2)
    amber_grad = QLinearGradient(inner.topLeft(), inner.bottomRight())
    amber_grad.setColorAt(0.0, QColor("#f7c466"))
    amber_grad.setColorAt(1.0, QColor("#b8741f"))
    painter.setPen(QPen(QColor(255, 224, 150, 140), max(1.0, size * 0.008)))
    painter.setBrush(amber_grad)
    painter.drawRoundedRect(inner, inner.width() * 0.24, inner.width() * 0.24)

    font_name = "Songti SC" if sys.platform == "darwin" else "SimSun"
    font = QFont(font_name)
    font.setPixelSize(int(size * 0.43))
    font.setWeight(QFont.Bold)
    painter.setFont(font)
    painter.setPen(QColor("#1b1106"))
    painter.drawText(inner.adjusted(0, -size * 0.01, 0, 0), Qt.AlignCenter, "乖")
    painter.end()
    return img


def write_ico(path: str, sizes: list[int]) -> None:
    """Write a multi-resolution Windows .ico file containing PNG payloads (no Pillow needed)."""
    png_blobs: list[tuple[int, bytes]] = []
    for s in sizes:
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.WriteOnly)
        render_icon(s).save(buf, "PNG")
        buf.close()
        png_blobs.append((s, bytes(ba)))

    header = struct.pack("<HHH", 0, 1, len(png_blobs))
    offset = 6 + 16 * len(png_blobs)
    entries = []
    for s, blob in png_blobs:
        dim = 0 if s >= 256 else s
        entries.append(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(blob), offset))
        offset += len(blob)
    with open(path, "wb") as handle:
        handle.write(header)
        for entry in entries:
            handle.write(entry)
        for _, blob in png_blobs:
            handle.write(blob)


def main() -> int:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_dir = os.path.join(root, "packaging")
    os.makedirs(out_dir, exist_ok=True)

    app = QApplication(sys.argv[:1])
    del app

    ico_path = os.path.join(out_dir, "AppIcon.ico")
    write_ico(ico_path, [16, 32, 48, 64, 128, 256])
    print(f"Generated {ico_path}")

    if sys.platform == "darwin" and shutil.which("iconutil"):
        iconset = os.path.join(out_dir, "AppIcon.iconset")
        icns_path = os.path.join(out_dir, "AppIcon.icns")
        os.makedirs(iconset, exist_ok=True)
        for s in [16, 32, 128, 256, 512]:
            render_icon(s).save(os.path.join(iconset, f"icon_{s}x{s}.png"))
            render_icon(s * 2).save(os.path.join(iconset, f"icon_{s}x{s}@2x.png"))
        subprocess.run(["iconutil", "-c", "icns", iconset, "-o", icns_path], check=True)
        shutil.rmtree(iconset, ignore_errors=True)
        print(f"Generated {icns_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
