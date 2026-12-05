"""Custom QPainter charts and table delegates for the positive-bias panel."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem, QWidget

from panel.theme import (
    AMBER,
    AMBER_HI,
    BG,
    DN,
    INFO,
    LINE,
    LINE2,
    S1,
    S2,
    S3,
    T1,
    T2,
    T3,
    T4,
    TAG_STYLES,
    UP,
    WARN,
)


def _qcolor(css: str) -> QColor:
    if css == "transparent":
        return QColor(0, 0, 0, 0)
    if css.startswith("rgba(") and css.endswith(")"):
        parts = [p.strip() for p in css[5:-1].split(",")]
        if len(parts) == 4:
            r, g, b = int(float(parts[0])), int(float(parts[1])), int(float(parts[2]))
            a = float(parts[3])
            alpha = int(a * 255) if a <= 1.0 else int(a)
            return QColor(r, g, b, max(0, min(255, alpha)))
    return QColor(css)


# ---------------------------------------------------------------------------
# Mini Sparkline & Latency Bars (for KPI cards)
# ---------------------------------------------------------------------------


class Sparkline(QWidget):
    def __init__(
        self,
        points: list[float] | None = None,
        color: str = UP,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._points: list[float] = list(points or [])
        self._color = color
        self.setFixedSize(96, 34)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def set_data(self, points: list[float], color: str | None = None) -> None:
        self._points = list(points)
        if color:
            self._color = color
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if len(self._points) < 2:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        mn, mx = min(self._points), max(self._points)
        span = (mx - mn) or 1.0
        step = w / (len(self._points) - 1)
        pts = [
            QPointF(i * step, h - 3.0 - (val - mn) / span * (h - 6.0))
            for i, val in enumerate(self._points)
        ]
        poly = QPolygonF([QPointF(0.0, h)] + pts + [QPointF(w, h)])
        col = _qcolor(self._color)
        grad = QLinearGradient(0, 0, 0, h)
        top_c = QColor(col)
        top_c.setAlpha(72)
        bot_c = QColor(col)
        bot_c.setAlpha(0)
        grad.setColorAt(0.0, top_c)
        grad.setColorAt(1.0, bot_c)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(grad))
        painter.drawPolygon(poly)
        painter.setPen(QPen(col, 1.6))
        painter.setBrush(Qt.NoBrush)
        painter.drawPolyline(QPolygonF(pts))


class LatencyBars(QWidget):
    def __init__(self, values: list[float] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._values: list[float] = list(values or [])
        self.setFixedSize(112, 34)

    def set_values(self, values: list[float]) -> None:
        self._values = list(values[-14:])
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self._values:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        vmax = max(max(self._values), 100.0)
        count = len(self._values)
        bar_w = 5.0
        gap = 3.0
        total_w = count * bar_w + max(0, count - 1) * gap
        start_x = max(0.0, w - total_w)
        painter.setPen(Qt.NoPen)
        for i, val in enumerate(self._values):
            bh = max(4.0, min(h - 2.0, (val / vmax) * (h - 2.0)))
            col = _qcolor(DN if val < 250 else WARN)
            col.setAlpha(int(115 + (i / max(1, count - 1)) * 135))
            painter.setBrush(col)
            painter.drawRoundedRect(
                QRectF(start_x + i * (bar_w + gap), h - bh, bar_w, bh), 1.5, 1.5
            )


class ProgressBar(QWidget):
    """Slim 5-6px horizontal bar supporting primary + optional secondary segment."""

    def __init__(
        self,
        primary_pct: float = 0.0,
        secondary_pct: float = 0.0,
        primary_color: str = AMBER,
        secondary_color: str = "rgba(232,163,61,0.24)",
        height: int = 6,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._p1 = max(0.0, min(100.0, primary_pct))
        self._p2 = max(0.0, min(100.0 - self._p1, secondary_pct))
        self._c1 = primary_color
        self._c2 = secondary_color
        self.setFixedHeight(height)

    def set_values(
        self,
        primary_pct: float,
        secondary_pct: float = 0.0,
        primary_color: str | None = None,
    ) -> None:
        self._p1 = max(0.0, min(100.0, primary_pct))
        self._p2 = max(0.0, min(100.0 - self._p1, secondary_pct))
        if primary_color:
            self._c1 = primary_color
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        r = h / 2.0
        painter.setPen(Qt.NoPen)
        painter.setBrush(_qcolor(S3))
        painter.drawRoundedRect(QRectF(0, 0, w, h), r, r)
        if self._p1 > 0:
            w1 = max(h, w * self._p1 / 100.0)
            painter.setBrush(_qcolor(self._c1))
            painter.drawRoundedRect(QRectF(0, 0, min(w, w1), h), r, r)
        if self._p2 > 0:
            x2 = w * self._p1 / 100.0
            w2 = min(w - x2, w * self._p2 / 100.0)
            if w2 > 1.0:
                painter.setBrush(_qcolor(self._c2))
                painter.drawRoundedRect(QRectF(x2, 0, w2, h), r, r)


# ---------------------------------------------------------------------------
# Table Delegates (Zero extra QWidgets per cell!)
# ---------------------------------------------------------------------------


class StockNameDelegate(QStyledItemDelegate):
    """Paints Stock Name (bold T1) on line 1 and Stock Code (mono T3) on line 2."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(option.rect, QColor(232, 163, 61, 22))
            painter.fillRect(QRectF(option.rect.left(), option.rect.top(), 3, option.rect.height()), _qcolor(AMBER))
        data = index.data(Qt.UserRole)
        if isinstance(data, tuple) and len(data) == 2:
            name, code = str(data[0]), str(data[1])
        else:
            name, code = str(index.data() or ""), ""
        rect = option.rect.adjusted(10, 4, -8, -4)
        name_font = QFont(option.font)
        name_font.setPointSize(13)
        name_font.setWeight(QFont.DemiBold)
        painter.setFont(name_font)
        painter.setPen(_qcolor(T1))
        if code:
            top_rect = QRectF(rect.left(), rect.top(), rect.width(), rect.height() * 0.56)
            bot_rect = QRectF(rect.left(), rect.top() + rect.height() * 0.54, rect.width(), rect.height() * 0.46)
            painter.drawText(top_rect, Qt.AlignLeft | Qt.AlignVCenter, name)
            code_font = QFont("Menlo", 10)
            painter.setFont(code_font)
            painter.setPen(_qcolor(T3))
            painter.drawText(bot_rect, Qt.AlignLeft | Qt.AlignVCenter, code)
        else:
            painter.drawText(rect, Qt.AlignLeft | Qt.AlignVCenter, name)
        # subtle bottom divider
        painter.setPen(QPen(_qcolor(LINE), 1))
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())
        painter.restore()

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        return QSize(128, 48)


class BiasBarDelegate(QStyledItemDelegate):
    """Paints signed percentage + rule-window range bar (red zone + marker)."""

    def __init__(self, low: float = 8.0, high: float = 25.0, vmax: float = 30.0, parent=None) -> None:
        super().__init__(parent)
        self.low = low
        self.high = high
        self.vmax = vmax

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setClipRect(option.rect)
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(option.rect, QColor(232, 163, 61, 22))
        val = index.data(Qt.UserRole)
        text = str(index.data() or "—")
        rect = option.rect.adjusted(6, 0, -8, 0)

        mono = QFont("Menlo", 11)
        painter.setFont(mono)
        try:
            num = float(val) if val is not None else None
        except (TypeError, ValueError):
            num = None
        color = UP if (num is not None and num > 0) else DN if (num is not None and num < 0) else T3
        painter.setPen(_qcolor(color))
        text_w = 64
        painter.drawText(
            QRectF(rect.left(), rect.top(), text_w, rect.height()),
            Qt.AlignRight | Qt.AlignVCenter,
            text,
        )

        bar_x = rect.left() + text_w + 8
        bar_w = rect.right() - bar_x
        if bar_w >= 26.0:
            bar_h = 6.0
            bar_y = rect.center().y() - bar_h / 2.0
            painter.setPen(Qt.NoPen)
            painter.setBrush(_qcolor(S3))
            painter.drawRoundedRect(QRectF(bar_x, bar_y, bar_w, bar_h), 3.0, 3.0)

            zl = max(0.0, min(1.0, self.low / self.vmax))
            zw = max(0.0, min(1.0 - zl, (self.high - self.low) / self.vmax))
            painter.setBrush(QColor(240, 88, 75, 58))
            painter.drawRoundedRect(QRectF(bar_x + bar_w * zl, bar_y, bar_w * zw, bar_h), 3.0, 3.0)

            if num is not None:
                mk = max(0.0, min(0.99, num / self.vmax))
                in_zone = self.low <= num <= self.high
                mk_x = bar_x + bar_w * mk
                painter.setBrush(_qcolor(BG))
                painter.drawRoundedRect(QRectF(mk_x - 2.5, bar_y - 4.0, 6.0, bar_h + 8.0), 2.5, 2.5)
                painter.setBrush(_qcolor(UP if in_zone else WARN))
                painter.drawRoundedRect(QRectF(mk_x - 1.5, bar_y - 3.0, 3.0, bar_h + 6.0), 1.5, 1.5)

        painter.setPen(QPen(_qcolor(LINE), 1))
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())
        painter.restore()

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        return QSize(134, 48)


class ConditionDotsDelegate(QStyledItemDelegate):
    """Paints 5 crisp condition squares: 趋 量 高 20 60."""

    LABELS = ("趋", "量", "高", "20", "60")

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(option.rect, QColor(232, 163, 61, 22))
        flags = index.data(Qt.UserRole)
        if not isinstance(flags, (list, tuple)) or len(flags) != 5:
            flags = [False] * 5
        box = 18.0
        gap = 4.0
        x = option.rect.left() + 8.0
        y = option.rect.center().y() - box / 2.0
        font = QFont(option.font)
        font.setPointSize(9)
        font.setWeight(QFont.Bold)
        painter.setFont(font)
        for ok, label in zip(flags, self.LABELS):
            r = QRectF(x, y, box, box)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(45, 181, 122, 42) if ok else _qcolor(S3))
            painter.drawRoundedRect(r, 4.0, 4.0)
            painter.setPen(_qcolor(DN if ok else T4))
            painter.drawText(r, Qt.AlignCenter, label)
            x += box + gap
        painter.setPen(QPen(_qcolor(LINE), 1))
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())
        painter.restore()

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        return QSize(124, 48)


class TagDelegate(QStyledItemDelegate):
    """Paints a semantic pill tag + optional muted subtext (e.g. confidence %)."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(option.rect, QColor(232, 163, 61, 22))
        payload = index.data(Qt.UserRole)
        if isinstance(payload, tuple):
            text = str(payload[0])
            variant = str(payload[1]) if len(payload) > 1 else "mut"
            extra = str(payload[2]) if len(payload) > 2 else ""
        else:
            text = str(index.data() or "—")
            variant = "mut"
            extra = ""

        fg, bg, border = TAG_STYLES.get(variant, TAG_STYLES["mut"])
        tag_font = QFont(option.font)
        tag_font.setPointSize(11)
        tag_font.setWeight(QFont.DemiBold)
        painter.setFont(tag_font)
        fm = QFontMetrics(tag_font)
        tw = fm.horizontalAdvance(text) + 16
        th = 22.0
        x = option.rect.left() + 8.0
        y = option.rect.center().y() - th / 2.0
        tag_rect = QRectF(x, y, tw, th)
        painter.setPen(QPen(_qcolor(border), 1.0))
        painter.setBrush(_qcolor(bg))
        painter.drawRoundedRect(tag_rect, 5.0, 5.0)
        painter.setPen(_qcolor(fg))
        painter.drawText(tag_rect, Qt.AlignCenter, text)

        if extra:
            mono = QFont("Menlo", 10)
            painter.setFont(mono)
            painter.setPen(_qcolor(T3))
            painter.drawText(
                QRectF(x + tw + 6.0, option.rect.top(), option.rect.right() - (x + tw + 10.0), option.rect.height()),
                Qt.AlignLeft | Qt.AlignVCenter,
                extra,
            )

        painter.setPen(QPen(_qcolor(LINE), 1))
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())
        painter.restore()

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        return QSize(124, 48)


# ---------------------------------------------------------------------------
# StopLadder (for Position Cards)
# ---------------------------------------------------------------------------


class StopLadder(QWidget):
    """Visualizes Stop — Entry — Current — Peak on a horizontal price rail."""

    def __init__(
        self,
        stop: float,
        entry: float,
        current: float,
        peak: float,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.stop = stop
        self.entry = entry
        self.current = current
        self.peak = max(peak, entry, current)
        self.setFixedHeight(78)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        vals = [v for v in (self.stop, self.entry, self.current, self.peak) if v > 0]
        if len(vals) < 2:
            return
        vmin, vmax = min(vals), max(vals)
        pad = max((vmax - vmin) * 0.14, vmin * 0.015, 0.05)
        lo, hi = vmin - pad, vmax + pad
        span = (hi - lo) or 1.0

        margin_x = 26.0
        rail_w = max(40.0, float(self.width()) - margin_x * 2)
        rail_y = 32.0
        rail_h = 6.0

        def px(val: float) -> float:
            return margin_x + max(0.0, min(1.0, (val - lo) / span)) * rail_w

        x_stop = px(self.stop)
        x_entry = px(self.entry)
        x_cur = px(self.current)
        x_peak = px(self.peak)

        # Base rail
        painter.setPen(Qt.NoPen)
        painter.setBrush(_qcolor(S3))
        painter.drawRoundedRect(QRectF(margin_x, rail_y, rail_w, rail_h), 3.0, 3.0)

        # Danger zone (left of stop)
        if x_stop > margin_x:
            painter.setBrush(QColor(255, 159, 67, 64))
            painter.drawRoundedRect(QRectF(margin_x, rail_y, x_stop - margin_x, rail_h), 3.0, 3.0)

        # PnL segment between entry and current
        is_up = self.current >= self.entry
        pnl_col = _qcolor(UP if is_up else DN)
        seg_l, seg_r = min(x_entry, x_cur), max(x_entry, x_cur)
        seg_col = QColor(pnl_col)
        seg_col.setAlpha(200)
        painter.setBrush(seg_col)
        painter.drawRect(QRectF(seg_l, rail_y, max(2.0, seg_r - seg_l), rail_h))

        # Ticks: Stop, Entry, Peak
        painter.setBrush(_qcolor(WARN))
        painter.drawRect(QRectF(x_stop - 1.0, rail_y - 5.0, 2.0, rail_h + 10.0))
        painter.setBrush(_qcolor(T2))
        painter.drawRect(QRectF(x_entry - 1.0, rail_y - 4.0, 2.0, rail_h + 8.0))

        show_peak = abs(x_peak - x_entry) > 48.0
        if show_peak:
            painter.setBrush(_qcolor(T4))
            painter.drawRect(QRectF(x_peak - 1.0, rail_y - 3.0, 2.0, rail_h + 6.0))

        # Current price dot
        painter.setBrush(_qcolor(S1))
        painter.drawEllipse(QPointF(x_cur, rail_y + rail_h / 2.0), 8.5, 8.5)
        painter.setBrush(pnl_col)
        painter.drawEllipse(QPointF(x_cur, rail_y + rail_h / 2.0), 5.5, 5.5)

        # Current price label above
        cur_font = QFont("PingFang SC", 11)
        cur_font.setWeight(QFont.DemiBold)
        painter.setFont(cur_font)
        painter.setPen(pnl_col)
        cur_text = f"现价 {self.current:.2f}"
        cur_x = max(margin_x, min(self.width() - margin_x - 76.0, x_cur - 38.0))
        painter.drawText(QRectF(cur_x, 4.0, 76.0, 18.0), Qt.AlignCenter, cur_text)

        # Bottom labels
        lbl_font = QFont("PingFang SC", 10)
        val_font = QFont("Menlo", 10)

        def draw_below(x: float, label: str, val: float, color: str) -> None:
            bx = max(2.0, min(self.width() - 78.0, x - 38.0))
            painter.setFont(lbl_font)
            painter.setPen(_qcolor(color))
            painter.drawText(QRectF(bx, rail_y + 14.0, 76.0, 14.0), Qt.AlignCenter, label)
            painter.setFont(val_font)
            painter.drawText(QRectF(bx, rail_y + 28.0, 76.0, 14.0), Qt.AlignCenter, f"{val:.2f}")

        draw_below(x_stop, "止损", self.stop, WARN)
        draw_below(x_entry, "入场" if show_peak else "入场=峰值", self.entry, T2)
        if show_peak:
            draw_below(x_peak, "峰值", self.peak, T3)


# ---------------------------------------------------------------------------
# MiniKlineChart (for Signal Detail Panel)
# ---------------------------------------------------------------------------


class MiniKlineChart(QWidget):
    """Compact candlestick chart with MA20, MA60, and max_entry_price cap line."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._bars: list[dict[str, Any]] = []
        self._cap_price: float | None = None
        self._empty_text = "选择信号查看近 60 日 K 线"
        self.setMinimumHeight(148)
        self.setMaximumHeight(168)

    def set_data(
        self,
        bars: list[dict[str, Any]],
        cap_price: float | None = None,
        empty_text: str = "暂无本地缓存 K 线",
    ) -> None:
        self._bars = list(bars[-45:])
        self._cap_price = cap_price
        self._empty_text = empty_text
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = self.rect()
        painter.fillRect(rect, _qcolor(S1))
        if len(self._bars) < 2:
            painter.setPen(_qcolor(T3))
            painter.setFont(QFont("PingFang SC", 11))
            painter.drawText(rect, Qt.AlignCenter, self._empty_text)
            return

        left, right, top, bottom = 6.0, float(rect.width()) - 6.0, 10.0, float(rect.height()) - 14.0
        prices: list[float] = []
        for b in self._bars:
            prices.extend([float(b["high"]), float(b["low"])])
            if b.get("ma20"):
                prices.append(float(b["ma20"]))
            if b.get("ma60"):
                prices.append(float(b["ma60"]))
        if self._cap_price and self._cap_price > 0:
            prices.append(float(self._cap_price))
        lo, hi = min(prices), max(prices)
        pad = (hi - lo) * 0.08 or 0.1
        lo -= pad
        hi += pad
        span = (hi - lo) or 1.0

        def py(val: float) -> float:
            return top + (1.0 - (val - lo) / span) * (bottom - top)

        n = len(self._bars)
        step = (right - left) / max(1, n)
        body_w = max(2.4, min(7.0, step * 0.62))

        # Horizontal faint grid
        painter.setPen(QPen(_qcolor(LINE), 1, Qt.DotLine))
        for i in range(3):
            gy = top + i * (bottom - top) / 2.0
            painter.drawLine(QPointF(left, gy), QPointF(right, gy))

        # Cap line
        if self._cap_price and self._cap_price > 0:
            cy = py(self._cap_price)
            pen = QPen(_qcolor(AMBER), 1.0, Qt.DashLine)
            painter.setPen(pen)
            painter.drawLine(QPointF(left, cy), QPointF(right, cy))

        # Candles
        ma20_pts: list[QPointF] = []
        ma60_pts: list[QPointF] = []
        for i, b in enumerate(self._bars):
            cx = left + (i + 0.5) * step
            o, h, l, c = float(b["open"]), float(b["high"]), float(b["low"]), float(b["close"])
            col = _qcolor(UP if c >= o else DN)
            painter.setPen(QPen(col, 1.0))
            painter.drawLine(QPointF(cx, py(h)), QPointF(cx, py(l)))
            y1, y2 = py(max(o, c)), py(min(o, c))
            painter.setBrush(col)
            painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(QRectF(cx - body_w / 2.0, y1, body_w, max(1.4, y2 - y1)), 0.8, 0.8)
            if b.get("ma20"):
                ma20_pts.append(QPointF(cx, py(float(b["ma20"]))))
            if b.get("ma60"):
                ma60_pts.append(QPointF(cx, py(float(b["ma60"]))))

        # MA60 & MA20 polylines
        painter.setBrush(Qt.NoBrush)
        if len(ma60_pts) >= 2:
            painter.setPen(QPen(_qcolor(INFO), 1.4))
            painter.drawPolyline(QPolygonF(ma60_pts))
        if len(ma20_pts) >= 2:
            painter.setPen(QPen(_qcolor(AMBER), 1.5))
            painter.drawPolyline(QPolygonF(ma20_pts))


# ---------------------------------------------------------------------------
# Equity + Underwater Drawdown Chart (Upgraded EquityCurve)
# ---------------------------------------------------------------------------


class EquityCurve(QWidget):
    EMPTY = "暂无回测净值曲线"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(250)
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
        painter.setPen(QPen(_qcolor(LINE), 1))
        painter.setBrush(_qcolor(S1))
        painter.drawRoundedRect(rect.adjusted(0, 0, -1, -1), 12, 12)

        if len(self.points) < 2:
            painter.setPen(_qcolor(T3))
            painter.drawText(rect, Qt.AlignCenter, self.EMPTY)
            return

        left, right = 18.0, float(rect.width()) - 78.0
        eq_top, eq_bot = 22.0, float(rect.height()) * 0.68
        dd_top, dd_bot = eq_bot + 16.0, float(rect.height()) - 26.0

        values = [v for _, v in self.points]
        low, high = min(values), max(values)
        span = (high - low) or 1.0
        step = (right - left) / (len(values) - 1)

        # Drawdown series
        peak = values[0]
        drawdowns: list[float] = []
        for v in values:
            peak = max(peak, v)
            dd = (v / peak - 1.0) * 100.0 if peak > 0 else 0.0
            drawdowns.append(dd)
        min_dd = min(min(drawdowns), -1.0)

        # Equity grid
        for i in range(4):
            y = eq_top + i * (eq_bot - eq_top) / 3.0
            painter.setPen(QPen(_qcolor(LINE), 1))
            painter.drawLine(QPointF(left, y), QPointF(right, y))
            painter.setPen(_qcolor(T3))
            painter.setFont(QFont("Menlo", 9))
            painter.drawText(
                QRectF(right + 8, y - 8, 66, 16),
                Qt.AlignLeft | Qt.AlignVCenter,
                f"{high - span * i / 3:,.0f}",
            )

        coords = [
            QPointF(left + i * step, eq_top + (1.0 - (v - low) / span) * (eq_bot - eq_top))
            for i, v in enumerate(values)
        ]
        poly = QPolygonF([QPointF(left, eq_bot)] + coords + [QPointF(right, eq_bot)])
        grad = QLinearGradient(0, eq_top, 0, eq_bot)
        c0 = _qcolor(AMBER)
        c0.setAlpha(64)
        c1 = _qcolor(AMBER)
        c1.setAlpha(0)
        grad.setColorAt(0.0, c0)
        grad.setColorAt(1.0, c1)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(grad))
        painter.drawPolygon(poly)

        painter.setPen(QPen(_qcolor(AMBER_HI), 1.9))
        painter.setBrush(Qt.NoBrush)
        painter.drawPolyline(QPolygonF(coords))

        # Underwater drawdown panel
        painter.setPen(QPen(_qcolor(LINE2), 1))
        painter.drawLine(QPointF(left, dd_top), QPointF(right, dd_top))
        dd_pts = [
            QPointF(left + i * step, dd_top + (dd / min_dd) * (dd_bot - dd_top))
            for i, dd in enumerate(drawdowns)
        ]
        dd_poly = QPolygonF([QPointF(left, dd_top)] + dd_pts + [QPointF(right, dd_top)])
        dd_col = _qcolor(DN)
        dd_col.setAlpha(46)
        painter.setPen(Qt.NoPen)
        painter.setBrush(dd_col)
        painter.drawPolygon(dd_poly)
        painter.setPen(QPen(_qcolor(DN), 1.3))
        painter.setBrush(Qt.NoBrush)
        painter.drawPolyline(QPolygonF(dd_pts))

        painter.setPen(_qcolor(T3))
        painter.setFont(QFont("Menlo", 9))
        painter.drawText(QRectF(right + 8, dd_top - 6, 66, 14), Qt.AlignLeft, "0%")
        painter.drawText(QRectF(right + 8, dd_bot - 10, 66, 14), Qt.AlignLeft, f"{min_dd:.1f}%")

        # X-axis dates
        painter.drawText(QRectF(left, dd_bot + 4, 110, 16), Qt.AlignLeft, self.points[0][0])
        mid = len(self.points) // 2
        painter.drawText(QRectF(left + (right - left) / 2 - 55, dd_bot + 4, 110, 16), Qt.AlignCenter, self.points[mid][0])
        painter.drawText(QRectF(right - 110, dd_bot + 4, 110, 16), Qt.AlignRight, self.points[-1][0])
