"""Reusable native widgets, grouped NavPanel, and Page chrome."""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from panel.charts import EquityCurve  # noqa: F401 - re-exported for compatibility
from panel.components import Pill, StatusDot, market_session_info
from panel.icons import svg_icon, svg_pixmap
from panel.theme import (
    AMBER,
    AMBER_DARK,
    AMBER_HI,
    AMBER_LO,
    DN,
    FONT_MONO,
    FONT_SERIF,
    S1,
    S2,
    S3,
    T1,
    T2,
    T3,
    TAG_STYLES,
    UP,
    WARN,
)


def pnl_color(value: Any) -> str:
    try:
        number = float(str(value).replace(",", "").replace("%", "").replace("+", "").replace("−", "-"))
    except (TypeError, ValueError):
        return T2
    return UP if number > 0 else DN if number < 0 else T2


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
        layout.setContentsMargins(16, 13, 16, 13)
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
        self.value.setStyleSheet(
            f"font-family:{FONT_MONO}; font-size:22px; font-weight:600; color:{color or T1};"
        )


class _BrandSeal(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(36, 36)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        grad = QLinearGradient(0, 0, 36, 36)
        grad.setColorAt(0.0, QColor("#f2b552"))
        grad.setColorAt(1.0, QColor("#b8741f"))
        painter.setPen(QPen(QColor(255, 199, 102, 110), 1))
        painter.setBrush(grad)
        painter.drawRoundedRect(QRectF(0.5, 0.5, 35, 35), 9, 9)
        font = QFont("Songti SC", 19)
        font.setWeight(QFont.Bold)
        painter.setFont(font)
        painter.setPen(QColor(AMBER_DARK))
        painter.drawText(QRectF(0, 0, 36, 36), Qt.AlignCenter, "乖")


class _NavItemWidget(QFrame):
    def __init__(self, key: str, label: str, icon_name: str, on_click: Callable[[], None], parent=None) -> None:
        super().__init__(parent)
        self.key = key
        self.icon_name = icon_name
        self._active = False
        self._hovered = False
        self._on_click = on_click
        self.setFixedHeight(34)
        self.setCursor(Qt.PointingHandCursor)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 10, 0)
        layout.setSpacing(10)

        self.icon_label = QLabel()
        self.icon_label.setFixedSize(16, 16)
        layout.addWidget(self.icon_label)

        self.text_label = QLabel(label)
        layout.addWidget(self.text_label, 1)

        self.badge = QLabel("")
        self.badge.setAlignment(Qt.AlignCenter)
        self.badge.hide()
        layout.addWidget(self.badge)
        self._sync_style()

    def set_active(self, active: bool) -> None:
        if self._active == active:
            return
        self._active = active
        self._sync_style()
        self.update()

    def set_badge(self, text: str, variant: str = "mut") -> None:
        if not text:
            self.badge.hide()
            return
        fg, bg, _border = TAG_STYLES.get(variant, TAG_STYLES["mut"])
        self.badge.setText(text)
        self.badge.setStyleSheet(
            f"background:{bg}; color:{fg}; border-radius:9px; "
            f"padding:1px 7px; font-family:{FONT_MONO}; font-size:10px; font-weight:600;"
        )
        self.badge.show()

    def _sync_style(self) -> None:
        if self._active:
            self.icon_label.setPixmap(svg_pixmap(self.icon_name, AMBER_HI, 15))
            self.text_label.setStyleSheet(f"color:{AMBER_HI}; font-size:13px; font-weight:600;")
        elif self._hovered:
            self.icon_label.setPixmap(svg_pixmap(self.icon_name, T1, 15))
            self.text_label.setStyleSheet(f"color:{T1}; font-size:13px; font-weight:500;")
        else:
            self.icon_label.setPixmap(svg_pixmap(self.icon_name, T2, 15))
            self.text_label.setStyleSheet(f"color:{T2}; font-size:13px; font-weight:400;")

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        self._sync_style()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self._sync_style()
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._on_click()
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        if self._active:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(232, 163, 61, 36))
            painter.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 8, 8)
            painter.setBrush(QColor(AMBER))
            painter.drawRoundedRect(QRectF(0, 7, 3, self.height() - 14), 1.5, 1.5)
        elif self._hovered:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(S2))
            painter.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 8, 8)


class NavPanel(QFrame):
    GROUPS: list[tuple[str, list[str]]] = [
        ("监控", ["overview", "llm"]),
        ("交易", ["signals", "plan", "positions"]),
        ("研究", ["strategy", "backtest", "logs"]),
        ("系统", ["tdx", "actions", "auto"]),
    ]

    def __init__(self, items: list[tuple[str, str]], on_select, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("navPanel")
        self.setFixedWidth(224)
        self._on_select = on_select
        self.keys = [key for _, key in items]
        self._index_by_key = {key: idx for idx, (_, key) in enumerate(items)}
        self._label_by_key = {key: label for label, key in items}
        self._nav_items: dict[str, _NavItemWidget] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 18, 12, 12)
        layout.setSpacing(2)

        # Brand Header
        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(6, 0, 6, 14)
        brand_row.setSpacing(10)
        brand_row.addWidget(_BrandSeal())
        brand_text = QVBoxLayout()
        brand_text.setSpacing(1)
        brand = QLabel("正乖离")
        brand.setObjectName("brandMark")
        sub = QLabel("POSITIVE BIAS · TDX")
        sub.setObjectName("brandSub")
        brand_text.addWidget(brand)
        brand_text.addWidget(sub)
        brand_row.addLayout(brand_text, 1)
        layout.addLayout(brand_row)

        # Grouped Navigation Items
        placed: set[str] = set()
        for group_title, group_keys in self.GROUPS:
            present = [k for k in group_keys if k in self._index_by_key]
            if not present:
                continue
            grp_lbl = QLabel(group_title)
            grp_lbl.setObjectName("navGroup")
            layout.addWidget(grp_lbl)
            for key in present:
                placed.add(key)
                idx = self._index_by_key[key]
                item_w = _NavItemWidget(
                    key,
                    self._label_by_key[key],
                    key,
                    lambda i=idx, k=key: self._activate(i, k),
                )
                self._nav_items[key] = item_w
                layout.addWidget(item_w)

        for label, key in items:
            if key not in placed:
                idx = self._index_by_key[key]
                item_w = _NavItemWidget(
                    key,
                    label,
                    key,
                    lambda i=idx, k=key: self._activate(i, k),
                )
                self._nav_items[key] = item_w
                layout.addWidget(item_w)

        layout.addStretch(1)

        # Persistent Health Footer
        foot = QFrame()
        foot.setObjectName("navFoot")
        foot_l = QVBoxLayout(foot)
        foot_l.setContentsMargins(6, 12, 6, 2)
        foot_l.setSpacing(8)

        self.api_dot, self.api_val = self._foot_row(foot_l, "API 服务", "启动中", AMBER)
        self.tdx_dot, self.tdx_val = self._foot_row(foot_l, "TDX 行情", "—", T3)
        self.auto_dot, self.auto_val = self._foot_row(foot_l, "自动模式", "未开启", T3)

        paper = QLabel("PAPER ONLY · 不连券商")
        paper.setObjectName("paperBadge")
        paper.setAlignment(Qt.AlignCenter)
        foot_l.addSpacing(2)
        foot_l.addWidget(paper)
        layout.addWidget(foot)

    @staticmethod
    def _foot_row(parent_layout: QVBoxLayout, label: str, initial: str, dot_color: str) -> tuple[StatusDot, QLabel]:
        row = QHBoxLayout()
        row.setSpacing(7)
        dot = StatusDot(dot_color, size=7, glow=True)
        k_lbl = QLabel(label)
        k_lbl.setStyleSheet(f"color:{T3}; font-size:11px;")
        v_lbl = QLabel(initial)
        v_lbl.setStyleSheet(f"color:{T2}; font-family:{FONT_MONO}; font-size:11px;")
        row.addWidget(dot)
        row.addWidget(k_lbl)
        row.addStretch(1)
        row.addWidget(v_lbl)
        parent_layout.addLayout(row)
        return dot, v_lbl

    def _activate(self, index: int, key: str) -> None:
        for k, widget in self._nav_items.items():
            widget.set_active(k == key)
        self._on_select(index, key)

    def select(self, index: int) -> None:
        if 0 <= index < len(self.keys):
            self._activate(index, self.keys[index])

    def set_badge(self, key: str, text: str, variant: str = "mut") -> None:
        widget = self._nav_items.get(key)
        if widget is not None:
            widget.set_badge(text, variant)

    def set_api_state(self, text: str, color: str) -> None:
        self.api_val.setText(text)
        self.api_dot.set_color(color)

    def set_tdx_state(self, text: str, color: str) -> None:
        self.tdx_val.setText(text)
        self.tdx_dot.set_color(color)

    def set_auto_state(self, text: str, color: str) -> None:
        self.auto_val.setText(text)
        self.auto_dot.set_color(color)


def make_table(
    headers: list[str],
    rows: list[list[Any]],
    colors: dict[int, Callable[[Any], str]] | None = None,
    stretch: int | None = None,
    object_name: str = "",
    right_cols: set[int] | None = None,
    mono_cols: set[int] | None = None,
    row_height: int = 42,
) -> QTableWidget:
    table = QTableWidget(len(rows), len(headers))
    if object_name:
        table.setObjectName(object_name)
    table.setHorizontalHeaderLabels(headers)
    table.setEditTriggers(QTableWidget.NoEditTriggers)
    table.setSelectionBehavior(QTableWidget.SelectRows)
    table.setSelectionMode(QTableWidget.SingleSelection)
    table.setAlternatingRowColors(False)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(row_height)
    table.setShowGrid(False)
    table.setFocusPolicy(Qt.NoFocus)

    mono_font = QFont("Menlo", 12)
    right_set = right_cols or set()
    mono_set = mono_cols or set()

    for row_index, row in enumerate(rows):
        table.setRowHeight(row_index, row_height)
        for column_index, value in enumerate(row):
            item = QTableWidgetItem(str(value))
            if colors and column_index in colors:
                item.setForeground(QColor(colors[column_index](value)))
            else:
                item.setForeground(QColor(T1))
            if column_index in right_set:
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            else:
                item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            if column_index in mono_set:
                item.setFont(mono_font)
            table.setItem(row_index, column_index, item)

    header = table.horizontalHeader()
    header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    header.setHighlightSections(False)
    header.setSectionResizeMode(QHeaderView.ResizeToContents)
    if stretch is not None and table.columnCount() > stretch:
        header.setSectionResizeMode(stretch, QHeaderView.Stretch)
    return table


class Page(QWidget):
    def __init__(
        self,
        worker,
        title: str,
        subtitle: str = "",
        *,
        show_session: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.worker = worker
        self.own_kinds: set[str] = set()
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(0, 0, 0, 0)
        self.root.setSpacing(0)

        # Top Bar (68px)
        header_frame = QFrame()
        header_frame.setObjectName("pageHeader")
        header_frame.setFixedHeight(68)
        header = QHBoxLayout(header_frame)
        header.setContentsMargins(24, 0, 24, 0)
        header.setSpacing(10)

        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title_box.setAlignment(Qt.AlignVCenter)
        page_title = QLabel(title)
        page_title.setObjectName("pageTitle")
        page_sub = QLabel(subtitle)
        page_sub.setObjectName("pageSub")
        title_box.addWidget(page_title)
        title_box.addWidget(page_sub)
        header.addLayout(title_box)
        header.addStretch(1)

        self.hint = QLabel("")
        self.hint.setObjectName("hint")
        header.addWidget(self.hint)

        self.header_extras = QHBoxLayout()
        self.header_extras.setSpacing(8)
        header.addLayout(self.header_extras)

        self.session_pill: Pill | None = None
        if show_session:
            s_text, s_col = market_session_info()
            self.session_pill = Pill(s_text, dot_color=s_col)
            header.addWidget(self.session_pill)

        self.refresh_button = QPushButton("刷新")
        self.refresh_button.setObjectName("ghost")
        self.refresh_button.setIcon(svg_icon("refresh", T2, 13))
        self.refresh_button.setIconSize(QSize(13, 13))
        self.refresh_button.setCursor(Qt.PointingHandCursor)
        header.addWidget(self.refresh_button)

        self.header_primary = QHBoxLayout()
        self.header_primary.setSpacing(8)
        header.addLayout(self.header_primary)

        self.root.addWidget(header_frame)

        # Body area
        body_wrap = QWidget()
        self.body = QVBoxLayout(body_wrap)
        self.body.setContentsMargins(24, 18, 24, 16)
        self.body.setSpacing(14)
        self.root.addWidget(body_wrap, 1)

        self.refresh_button.clicked.connect(self.reload)
        worker.signals.done.connect(self._done)
        worker.signals.error.connect(self._error)

    def add_header_widget(self, widget: QWidget, *, primary: bool = False) -> None:
        if primary:
            self.header_primary.addWidget(widget)
        else:
            self.header_extras.addWidget(widget)

    def update_session_pill(self) -> None:
        if self.session_pill is not None:
            s_text, s_col = market_session_info()
            self.session_pill.set_text(s_text, dot_color=s_col)

    def _done(self, kind: str, data: Any) -> None:
        if kind in self.own_kinds:
            self.hint.setText("")
            self.update_session_pill()
            self.on_data(data)

    def _error(self, kind: str, message: str) -> None:
        if kind in self.own_kinds:
            self.hint.setText(f"ERROR · {message}")
            self.hint.setStyleSheet(f"color:{WARN}; font-size:12px;")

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
        object_name: str = "sm",
    ) -> QPushButton:
        button = QPushButton(label)
        button.setObjectName(object_name)
        button.setFixedWidth(84)
        button.setEnabled(enabled)
        button.setCursor(Qt.PointingHandCursor)
        if tooltip:
            button.setToolTip(tooltip)
        button.clicked.connect(lambda _checked=False: callback())
        table.setCellWidget(row, table.columnCount() - 1, button)
        return button
