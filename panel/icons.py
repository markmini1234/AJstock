"""Built-in linear SVG icons rendered via QSvgRenderer with dynamic tinting."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from panel.theme import T2


_PATHS: dict[str, str] = {
    "overview": (
        '<rect x="3" y="3" width="7" height="7" rx="1.5"/>'
        '<rect x="14" y="3" width="7" height="7" rx="1.5"/>'
        '<rect x="3" y="14" width="7" height="7" rx="1.5"/>'
        '<rect x="14" y="14" width="7" height="7" rx="1.5"/>'
    ),
    "llm": (
        '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/>'
        '<path d="M19 15l.7 1.8 1.8.7-1.8.7-.7 1.8-.7-1.8-1.8-.7 1.8-.7z"/>'
    ),
    "signals": (
        '<polyline points="3 17 9 11 13 15 21 7"/>'
        '<polyline points="15 7 21 7 21 13"/>'
    ),
    "plan": (
        '<rect x="5" y="4" width="14" height="17" rx="2"/>'
        '<path d="M9 3h6v3H9z"/>'
        '<path d="M9 12h6M9 16h4"/>'
    ),
    "positions": (
        '<rect x="3" y="7" width="18" height="13" rx="2"/>'
        '<path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>'
        '<path d="M3 13h18"/>'
    ),
    "strategy": (
        '<line x1="4" y1="7" x2="20" y2="7"/>'
        '<line x1="4" y1="12" x2="20" y2="12"/>'
        '<line x1="4" y1="17" x2="20" y2="17"/>'
        '<circle cx="9" cy="7" r="2"/>'
        '<circle cx="15" cy="12" r="2"/>'
        '<circle cx="10" cy="17" r="2"/>'
    ),
    "backtest": (
        '<path d="M3 3v18h18"/>'
        '<path d="M7 15l4-5 3 3 5-6"/>'
    ),
    "logs": (
        '<path d="M6 3h9l4 4v14H6z"/>'
        '<path d="M9 12h7M9 16h7M9 8h3"/>'
    ),
    "tdx": '<polyline points="3 12 7 12 10 5 14 19 17 12 21 12"/>',
    "actions": '<polygon points="7 4 19 12 7 20 7 4"/>',
    "auto": (
        '<circle cx="12" cy="12" r="9"/>'
        '<path d="M12 7v5l3 2"/>'
    ),
    "refresh": (
        '<path d="M21 12a9 9 0 1 1-2.6-6.4L21 8"/>'
        '<path d="M21 3v5h-5"/>'
    ),
    "search": (
        '<circle cx="11" cy="11" r="7"/>'
        '<path d="M20 20l-4-4"/>'
    ),
    "alert": (
        '<path d="M12 3l9.5 17h-19z"/>'
        '<path d="M12 10v4M12 17.5v.5"/>'
    ),
    "spark": '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/>',
    "check": '<polyline points="5 12 10 17 19 7"/>',
    "chev_down": '<polyline points="6 9 12 15 18 9"/>',
    "sliders": (
        '<line x1="4" y1="7" x2="20" y2="7"/>'
        '<line x1="4" y1="17" x2="20" y2="17"/>'
        '<circle cx="9" cy="7" r="2.2"/>'
        '<circle cx="15" cy="17" r="2.2"/>'
    ),
}


@lru_cache(maxsize=256)
def svg_pixmap(name: str, color: str = T2, size: int = 16, dpr: int = 2) -> QPixmap:
    inner = _PATHS.get(name, _PATHS["overview"])
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
        f'fill="none" stroke="{color}" stroke-width="1.8" '
        f'stroke-linecap="round" stroke-linejoin="round">{inner}</svg>'
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    px = size * dpr
    pixmap = QPixmap(px, px)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)
    renderer.render(painter, QRectF(0, 0, px, px))
    painter.end()
    pixmap.setDevicePixelRatio(float(dpr))
    return pixmap


def svg_icon(name: str, color: str = T2, size: int = 16) -> QIcon:
    return QIcon(svg_pixmap(name, color, size))
