"""Reusable native widgets for the positive-bias desktop panel."""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from panel.theme import AMBER, AMBER_BRIGHT, BG2, BORDER, FG, FG_DIM, FG_FAINT, GREEN, RED


def pnl_color(value: Any) -> str:
    try:
        number = float(str(value).replace(",", "").replace("%", "").replace("+", ""))
    except (TypeError, ValueError):
        return FG_DIM
    return RED if number > 0 else GREEN if number < 0 else FG_DIM


def fmt_num(value: Any, pattern: str = "{:,.2f}") -> str:
    try:
        return pattern.format(float(value))
    except (TypeError, ValueError):
        return "—"


def fmt_signed(value: Any, suffix: str = "") -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    return f"{number:+,.2f}{suffix}"


class Card(QFrame):
    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 12, 15, 12)
        layout.setSpacing(4)
        title_label = QLabel(title)
        title_label.setObjectName("cardTitle")
        self.value = QLabel("—")
        self.value.setObjectName("cardValue")
        self.sub = QLabel("")
        self.sub.setObjectName("cardSub")
        layout.addWidget(title_label)
        layout.addWidget(self.value)
        layout.addWidget(self.sub)

    def set(self, value: str, sub: str = "", color: str | None = None) -> None:
        self.value.setText(value)
        self.sub.setText(sub)
        self.value.setStyleSheet(f"color:{color or FG};")


class NavPanel(QWidget):
    def __init__(self, items: list[tuple[str, str]], on_select, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedWidth(190)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 18, 14, 16)
        layout.setSpacing(8)
        brand = QLabel("正乖离")
        brand.setObjectName("brandMark")
        sub = QLabel("POSITIVE BIAS · TDX")
        sub.setObjectName("brandSub")
        layout.addWidget(brand)
        layout.addWidget(sub)
        layout.addSpacing(16)
        self.list = QListWidget()
        self.list.setObjectName("nav")
        self.keys = [key for _, key in items]
        for label, _ in items:
            self.list.addItem(label)
        self.list.currentRowChanged.connect(lambda row: on_select(row, self.keys[row]))
        layout.addWidget(self.list, 1)

    def select(self, index: int) -> None:
        self.list.setCurrentRow(index)


def make_table(
    headers: list[str],
    rows: list[list[Any]],
    colors: dict[int, Callable[[Any], str]] | None = None,
    stretch: int | None = None,
    object_name: str = "",
) -> QTableWidget:
    table = QTableWidget(len(rows), len(headers))
    if object_name:
        table.setObjectName(object_name)
    table.setHorizontalHeaderLabels(headers)
    table.setEditTriggers(QTableWidget.NoEditTriggers)
    table.setSelectionBehavior(QTableWidget.SelectRows)
    table.setSelectionMode(QTableWidget.SingleSelection)
    table.setAlternatingRowColors(True)
    table.verticalHeader().setVisible(False)
    table.setShowGrid(False)
    for row_index, row in enumerate(rows):
        for column_index, value in enumerate(row):
            item = QTableWidgetItem(str(value))
            if colors and column_index in colors:
                item.setForeground(QColor(colors[column_index](value)))
            else:
                item.setForeground(QColor(FG))
            table.setItem(row_index, column_index, item)
    header = table.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeToContents)
    if stretch is not None and table.columnCount() > stretch:
        header.setSectionResizeMode(stretch, QHeaderView.Stretch)
    table.resizeRowsToContents()
    return table


class EquityCurve(QWidget):
    EMPTY = "暂无回测净值曲线"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(230)
        self.points: list[tuple[str, float]] = []

    def set_points(self, points: list[dict[str, Any]] | None) -> None:
        self.points = [
            (str(point.get("date") or ""), float(point.get("equity") or 0.0))
            for point in (points or [])
            if isinstance(point, dict)
        ]
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = self.rect()
        painter.fillRect(rect, QColor(BG2))
        if len(self.points) < 2:
            painter.setPen(QColor(FG_FAINT))
            painter.drawText(rect, Qt.AlignCenter, self.EMPTY)
            return
        left, right, top, bottom = 18, rect.width() - 72, 24, rect.height() - 28
        values = [value for _, value in self.points]
        low, high = min(values), max(values)
        span = (high - low) or 1.0
        step = (right - left) / (len(values) - 1)
        coords = [
            (
                left + index * step,
                top + (1.0 - (value - low) / span) * (bottom - top),
            )
            for index, value in enumerate(values)
        ]
        grid_pen = QPen(QColor(BORDER), 1)
        for index in range(4):
            y = top + index * (bottom - top) / 3
            painter.setPen(grid_pen)
            painter.drawLine(QPointF(left, y), QPointF(right, y))
            painter.setPen(QColor(FG_FAINT))
            painter.setFont(QFont("Menlo", 8))
            painter.drawText(
                QRectF(right + 7, y - 9, 60, 18),
                Qt.AlignLeft | Qt.AlignVCenter,
                f"{high - span * index / 3:,.0f}",
            )
        polygon = QPolygonF(
            [QPointF(left, bottom)]
            + [QPointF(x, y) for x, y in coords]
            + [QPointF(right, bottom)]
        )
        gradient = QLinearGradient(0, top, 0, bottom)
        color = QColor(AMBER)
        color.setAlpha(68)
        gradient.setColorAt(0, color)
        color_end = QColor(AMBER)
        color_end.setAlpha(0)
        gradient.setColorAt(1, color_end)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(gradient))
        painter.drawPolygon(polygon)
        painter.setPen(QPen(QColor(AMBER_BRIGHT), 2))
        painter.setBrush(Qt.NoBrush)
        painter.drawPolyline(QPolygonF([QPointF(x, y) for x, y in coords]))
        painter.setPen(QColor(FG_DIM))
        painter.setFont(QFont("Menlo", 8))
        painter.drawText(QRectF(left, bottom + 5, 100, 16), Qt.AlignLeft, self.points[0][0])
        painter.drawText(
            QRectF(right - 100, bottom + 5, 100, 16),
            Qt.AlignRight,
            self.points[-1][0],
        )


class Page(QWidget):
    def __init__(self, worker, title: str, subtitle: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.worker = worker
        self.own_kinds: set[str] = set()
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(22, 18, 22, 18)
        self.root.setSpacing(12)
        header = QHBoxLayout()
        title_box = QVBoxLayout()
        page_title = QLabel(title)
        page_title.setObjectName("pageTitle")
        page_sub = QLabel(subtitle)
        page_sub.setObjectName("pageSub")
        title_box.addWidget(page_title)
        title_box.addWidget(page_sub)
        self.hint = QLabel("")
        self.hint.setObjectName("hint")
        self.refresh_button = QPushButton("刷新")
        header.addLayout(title_box)
        header.addStretch(1)
        header.addWidget(self.hint)
        header.addWidget(self.refresh_button)
        self.root.addLayout(header)
        self.body = QVBoxLayout()
        self.body.setSpacing(10)
        self.root.addLayout(self.body, 1)
        self.refresh_button.clicked.connect(self.reload)
        worker.signals.done.connect(self._done)
        worker.signals.error.connect(self._error)

    def _done(self, kind: str, data: Any) -> None:
        if kind in self.own_kinds:
            self.hint.setText("")
            self.on_data(data)

    def _error(self, kind: str, message: str) -> None:
        if kind in self.own_kinds:
            self.hint.setText(f"ERROR · {message}")

    def reload(self) -> None:
        raise NotImplementedError

    def on_data(self, data: Any) -> None:
        raise NotImplementedError

    def set_row_button(
        self,
        table: QTableWidget,
        row: int,
        label: str,
        callback: Callable[[], None],
        *,
        enabled: bool = True,
        tooltip: str = "",
    ) -> QPushButton:
        button = QPushButton(label)
        button.setFixedWidth(86)
        button.setEnabled(enabled)
        if tooltip:
            button.setToolTip(tooltip)
        button.clicked.connect(lambda _checked=False: callback())
        table.setCellWidget(row, table.columnCount() - 1, button)
        return button
