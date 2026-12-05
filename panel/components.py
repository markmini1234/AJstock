"""Reusable modern UI components (Tag, Pill, KpiCard, SectionCard, Segmented, Toggle)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from panel.icons import svg_pixmap
from panel.theme import (
    AMBER,
    AMBER_DARK,
    AMBER_HI,
    DN,
    FONT_MONO,
    LINE2,
    S3,
    T1,
    T2,
    T3,
    TAG_STYLES,
    UP,
    WARN,
)


class StatusDot(QWidget):
    def __init__(self, color: str = DN, size: int = 8, glow: bool = True, parent=None) -> None:
        super().__init__(parent)
        self._color = color
        self._size = size
        self._glow = glow
        dim = size + (6 if glow else 0)
        self.setFixedSize(dim, dim)

    def set_color(self, color: str) -> None:
        self._color = color
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        col = QColor(self._color)
        painter.setPen(Qt.NoPen)
        if self._glow:
            halo = QColor(col)
            halo.setAlpha(46)
            painter.setBrush(halo)
            r_out = self.width() / 2.0
            painter.drawEllipse(QRectF(cx - r_out, cy - r_out, r_out * 2, r_out * 2))
        painter.setBrush(col)
        r = self._size / 2.0
        painter.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))


class Tag(QLabel):
    def __init__(self, text: str, variant: str = "mut", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignCenter)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.set_variant(variant)

    def set_variant(self, variant: str) -> None:
        fg, bg, border = TAG_STYLES.get(variant, TAG_STYLES["mut"])
        self.setStyleSheet(
            f"background:{bg}; color:{fg}; border:1px solid {border}; "
            f"border-radius:5px; padding:2px 8px; font-size:11px; font-weight:600;"
        )


class Pill(QFrame):
    def __init__(
        self,
        text: str = "",
        dot_color: str | None = None,
        icon_name: str | None = None,
        icon_color: str = AMBER,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("pill")
        self.setFixedHeight(30)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(11, 0, 11, 0)
        layout.setSpacing(6)
        self.dot: StatusDot | None = None
        if dot_color:
            self.dot = StatusDot(dot_color, size=7, glow=True)
            layout.addWidget(self.dot)
        if icon_name:
            ico = QLabel()
            ico.setPixmap(svg_pixmap(icon_name, icon_color, 13))
            layout.addWidget(ico)
        self.label = QLabel(text)
        self.label.setStyleSheet(f"color:{T2}; font-size:12px;")
        layout.addWidget(self.label)

    def set_text(self, text: str, dot_color: str | None = None) -> None:
        self.label.setText(text)
        if dot_color and self.dot:
            self.dot.set_color(dot_color)


class KpiCard(QFrame):
    def __init__(
        self,
        title: str,
        value: str = "—",
        sub: str = "",
        value_color: str | None = None,
        right_widget: QWidget | None = None,
        bottom_widget: QWidget | None = None,
        compact: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("kpiCard")
        outer = QHBoxLayout(self)
        outer.setContentsMargins(16, 13 if compact else 15, 16, 12 if compact else 14)
        outer.setSpacing(10)

        left = QVBoxLayout()
        left.setSpacing(4 if compact else 6)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("cardTitle")
        self.value_label = QLabel()
        self.value_label.setObjectName("cardValue")
        self.sub_label = QLabel(sub)
        self.sub_label.setObjectName("cardSub")
        left.addWidget(self.title_label)
        left.addWidget(self.value_label)
        if bottom_widget is not None:
            left.addWidget(bottom_widget)
        left.addWidget(self.sub_label)
        left.addStretch(1)
        outer.addLayout(left, 1)

        if right_widget is not None:
            right_col = QVBoxLayout()
            right_col.addStretch(1)
            right_col.addWidget(right_widget, 0, Qt.AlignRight | Qt.AlignBottom)
            outer.addLayout(right_col)

        self.set_value(value, sub, value_color, compact=compact)

    def set_value(
        self,
        value: str,
        sub: str | None = None,
        color: str | None = None,
        *,
        compact: bool = False,
    ) -> None:
        col = color or T1
        size = 21 if compact else 25
        # Split decimal part visually for numeric strings like "1,011,163.91"
        if "." in value and not value.endswith(".") and all(c in "0123456789,+-.%−" for c in value):
            head, tail = value.rsplit(".", 1)
            suffix_col = col if col in (UP, DN, WARN) else T3
            self.value_label.setTextFormat(Qt.RichText)
            self.value_label.setText(
                f'<span style="font-family:{FONT_MONO};font-size:{size}px;font-weight:600;color:{col}">{head}</span>'
                f'<span style="font-family:{FONT_MONO};font-size:{max(13, size - 10)}px;font-weight:500;color:{suffix_col}">.{tail}</span>'
            )
        else:
            self.value_label.setTextFormat(Qt.PlainText)
            self.value_label.setText(value)
            self.value_label.setStyleSheet(
                f"font-family:{FONT_MONO}; font-size:{size}px; font-weight:600; color:{col};"
            )
        if sub is not None:
            self.sub_label.setText(sub)


class SectionCard(QFrame):
    def __init__(
        self,
        title: str = "",
        meta: str = "",
        icon_name: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("sectionCard")
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(0, 0, 0, 0)
        self.root.setSpacing(0)

        self.header_widget = QWidget()
        self.header_layout = QHBoxLayout(self.header_widget)
        self.header_layout.setContentsMargins(18, 13, 18, 10)
        self.header_layout.setSpacing(8)

        if icon_name:
            ico = QLabel()
            ico.setPixmap(svg_pixmap(icon_name, AMBER, 15))
            self.header_layout.addWidget(ico)

        self.title_label = QLabel(title)
        self.title_label.setObjectName("sectionTitle")
        self.header_layout.addWidget(self.title_label)

        self.meta_label = QLabel(meta)
        self.meta_label.setObjectName("sectionMeta")
        self.header_layout.addWidget(self.meta_label)
        self.header_layout.addStretch(1)

        if title or meta or icon_name:
            self.root.addWidget(self.header_widget)

        self.body_widget = QWidget()
        self.body = QVBoxLayout(self.body_widget)
        self.body.setContentsMargins(16, 0, 16, 14)
        self.body.setSpacing(10)
        self.root.addWidget(self.body_widget, 1)

    def add_header_widget(self, widget: QWidget) -> None:
        self.header_layout.addWidget(widget)


class SegmentedControl(QFrame):
    changed = Signal(str)

    def __init__(
        self,
        items: list[tuple[str, str]],
        current: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("segmented")
        self.setFixedHeight(30)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(2, 2, 2, 2)
        self._layout.setSpacing(2)
        self._buttons: dict[str, QPushButton] = {}
        self._current = ""
        self.set_items(items, current)

    def set_items(self, items: list[tuple[str, str]], current: str | None = None) -> None:
        while self._layout.count():
            child = self._layout.takeAt(0)
            w = child.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._buttons.clear()
        for label, key in items:
            btn = QPushButton(label)
            btn.setObjectName("segBtn")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, k=key: self.select(k, emit=True))
            self._layout.addWidget(btn)
            self._buttons[key] = btn
        target = current if current in self._buttons else (items[0][1] if items else "")
        if target:
            self.select(target, emit=False)

    def select(self, key: str, *, emit: bool = False) -> None:
        if key not in self._buttons:
            return
        self._current = key
        for k, btn in self._buttons.items():
            btn.setProperty("active", k == key)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if emit:
            self.changed.emit(key)

    def current_key(self) -> str:
        return self._current


class ToggleSwitch(QAbstractButton):
    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setText(text)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(22)

    def sizeHint(self) -> QSize:
        text_w = self.fontMetrics().horizontalAdvance(self.text()) + (10 if self.text() else 0)
        return QSize(36 + text_w, 22)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        tw, th = 32.0, 18.0
        ty = (self.height() - th) / 2.0
        checked = self.isChecked()
        painter.setPen(QPen(QColor(AMBER if checked else LINE2), 1.0))
        painter.setBrush(QColor(AMBER if checked else S3))
        painter.drawRoundedRect(QRectF(0.5, ty, tw, th), th / 2.0, th / 2.0)

        knob = 14.0
        kx = (tw - knob - 2.0) if checked else 2.5
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(AMBER_DARK if checked else T2))
        painter.drawEllipse(QRectF(kx, ty + 2.0, knob, knob))

        if self.text():
            painter.setPen(QColor(T1 if checked else T2))
            painter.drawText(
                QRectF(tw + 9.0, 0, self.width() - tw - 9.0, self.height()),
                Qt.AlignLeft | Qt.AlignVCenter,
                self.text(),
            )


def market_session_info() -> tuple[str, str]:
    """Return (label, dot_color) for current A-share session in Asia/Shanghai."""
    try:
        now = datetime.now(ZoneInfo("Asia/Shanghai"))
    except Exception:
        now = datetime.now()
    hhmm = now.strftime("%H:%M")
    if now.weekday() >= 5:
        return f"休市 · 周末 {hhmm}", T3
    mins = now.hour * 60 + now.minute
    if 9 * 60 + 15 <= mins < 9 * 60 + 30:
        return f"集合竞价 {hhmm}", AMBER
    if (9 * 60 + 30 <= mins <= 11 * 60 + 30) or (13 * 60 <= mins <= 15 * 60):
        return f"盘中 · 连续竞价 {hhmm}", UP
    if 11 * 60 + 30 < mins < 13 * 60:
        return f"午间休市 {hhmm}", AMBER
    if mins < 9 * 60 + 15:
        return f"盘前 {hhmm}", T3
    return f"已收盘 {hhmm}", DN
