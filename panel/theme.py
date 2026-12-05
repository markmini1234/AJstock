"""Warm-carbon refined amber design tokens and QSS for the native Qt panel."""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Design Tokens (Warp warm-carbon surfaces + Linear density + A-share semantics)
# ---------------------------------------------------------------------------

# 4-level surface elevation
BG = "#0d0b09"
S1 = "#14110e"
S2 = "#1b1713"
S3 = "#241f19"
S4 = "#2e2720"

# Borders
LINE = "#2a241d"
LINE2 = "#3a3128"

# 4-level text hierarchy
T1 = "#f3ece0"
T2 = "#b8ab98"
T3 = "#7f7465"
T4 = "#5a5146"

# Brand (restrained: brand mark, primary CTA, active nav, in-progress)
AMBER = "#e8a33d"
AMBER_HI = "#ffc766"
AMBER_LO = "rgba(232, 163, 61, 0.14)"
AMBER_LINE = "rgba(232, 163, 61, 0.38)"
AMBER_DARK = "#1b1106"

# Semantic (A-share: Red = Up, Green = Down, Orange = Risk/Alert/Stop)
UP = "#f0584b"
UP_LO = "rgba(240, 88, 75, 0.14)"
DN = "#2db57a"
DN_LO = "rgba(45, 181, 122, 0.14)"
WARN = "#ff9f43"
WARN_LO = "rgba(255, 159, 67, 0.14)"
INFO = "#6ea7c8"
INFO_LO = "rgba(110, 167, 200, 0.14)"
VIOLET = "#a991e8"
VIOLET_LO = "rgba(169, 145, 232, 0.14)"

# Legacy aliases for backwards compatibility
BG2 = S1
BG3 = S2
BG4 = S3
FG = T1
FG_DIM = T2
FG_FAINT = T3
AMBER_BRIGHT = AMBER_HI
AMBER_DIM = "#6e4e21"
RED = UP
GREEN = DN
BLUE = INFO
BORDER = LINE

FONT_SANS = '"PingFang SC", "Avenir Next", "Hiragino Sans GB", "Microsoft YaHei", sans-serif'
FONT_SERIF = '"Songti SC", "STSong", "Noto Serif CJK SC", serif'
FONT_MONO = '"Menlo", "Monaco", monospace'


TAG_STYLES: dict[str, tuple[str, str, str]] = {
    # variant: (fg, bg, border)
    "up": (UP, UP_LO, "rgba(240, 88, 75, 0.28)"),
    "dn": (DN, DN_LO, "rgba(45, 181, 122, 0.28)"),
    "am": (AMBER_HI, AMBER_LO, "rgba(232, 163, 61, 0.32)"),
    "warn": (WARN, WARN_LO, "rgba(255, 159, 67, 0.34)"),
    "info": (INFO, INFO_LO, "rgba(110, 167, 200, 0.28)"),
    "vi": (VIOLET, VIOLET_LO, "rgba(169, 145, 232, 0.28)"),
    "mut": (T2, S3, LINE),
    "ol": (T2, "transparent", LINE2),
}


QSS = f"""
QWidget {{
    background: {BG};
    color: {T1};
    font-family: {FONT_SANS};
    font-size: 13px;
}}
QMainWindow, QDialog {{
    background: {BG};
}}
QLabel {{
    background: transparent;
}}
QScrollArea {{
    background: transparent;
    border: none;
}}
QScrollArea > QWidget > QWidget {{
    background: transparent;
}}

/* ---------------- Sidebar ---------------- */
QFrame#navPanel {{
    background: {S1};
    border: none;
    border-right: 1px solid {LINE};
}}
QLabel#brandMark {{
    color: {T1};
    font-family: {FONT_SERIF};
    font-size: 20px;
    font-weight: 600;
}}
QLabel#brandSub {{
    color: {T3};
    font-size: 10px;
    letter-spacing: 1.4px;
}}
QLabel#navGroup {{
    color: {T4};
    font-size: 11px;
    font-weight: 600;
    padding: 10px 10px 4px 10px;
}}
QPushButton#navItem {{
    background: transparent;
    border: none;
    border-radius: 8px;
    color: {T2};
    text-align: left;
    padding: 0 10px;
    min-height: 34px;
    font-size: 13px;
}}
QPushButton#navItem:hover {{
    background: {S2};
    color: {T1};
}}
QPushButton#navItem[active="true"] {{
    background: {AMBER_LO};
    color: {AMBER_HI};
    font-weight: 600;
}}
QFrame#navFoot {{
    background: transparent;
    border: none;
    border-top: 1px solid {LINE};
}}
QLabel#paperBadge {{
    background: transparent;
    border: 1px dashed {AMBER_LINE};
    border-radius: 6px;
    color: {AMBER};
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 1.4px;
    padding: 4px 8px;
}}

/* ---------------- Page Header ---------------- */
QFrame#pageHeader {{
    background: {BG};
    border: none;
    border-bottom: 1px solid {LINE};
}}
QLabel#pageTitle {{
    color: {T1};
    font-family: {FONT_SERIF};
    font-size: 23px;
    font-weight: 600;
}}
QLabel#pageSub {{
    color: {T3};
    font-size: 12px;
}}
QLabel#hint {{
    color: {T2};
    font-size: 12px;
}}

/* ---------------- Cards & Surfaces ---------------- */
QFrame#card, QFrame#sectionCard, QFrame#kpiCard {{
    background: {S1};
    border: 1px solid {LINE};
    border-radius: 12px;
}}
QFrame#subCard {{
    background: {S2};
    border: 1px solid {LINE};
    border-radius: 10px;
}}
QFrame#accentCard {{
    background: {S2};
    border: 1px solid {AMBER_LINE};
    border-radius: 12px;
}}
QFrame#warnBox {{
    background: rgba(255, 159, 67, 0.06);
    border: 1px solid rgba(255, 159, 67, 0.28);
    border-radius: 10px;
}}
QLabel#cardTitle {{
    color: {T2};
    font-size: 12px;
    font-weight: 500;
}}
QLabel#sectionTitle {{
    color: {T1};
    font-size: 13px;
    font-weight: 600;
}}
QLabel#sectionMeta {{
    color: {T3};
    font-size: 11px;
}}
QLabel#cardValue {{
    color: {T1};
    font-family: {FONT_MONO};
    font-size: 24px;
    font-weight: 600;
}}
QLabel#cardSub {{
    color: {T3};
    font-size: 11px;
}}
QLabel#warning {{
    color: {WARN};
    background: {WARN_LO};
    border: 1px solid rgba(255, 159, 67, 0.34);
    border-radius: 8px;
    padding: 8px 12px;
    font-size: 12px;
}}

/* ---------------- Pills & Segmented ---------------- */
QFrame#pill {{
    background: {S2};
    border: 1px solid {LINE};
    border-radius: 15px;
}}
QFrame#segmented {{
    background: {S2};
    border: 1px solid {LINE};
    border-radius: 8px;
}}
QPushButton#segBtn {{
    background: transparent;
    border: none;
    border-radius: 6px;
    color: {T2};
    padding: 4px 12px;
    font-size: 12px;
    font-weight: 500;
}}
QPushButton#segBtn:hover {{
    color: {T1};
}}
QPushButton#segBtn[active="true"] {{
    background: {S4};
    color: {T1};
    font-weight: 600;
}}

/* ---------------- Buttons ---------------- */
QPushButton {{
    background-color: {S3};
    border: 1px solid {LINE2};
    border-radius: 8px;
    color: {T1};
    padding: 6px 14px;
    font-size: 12px;
    font-weight: 500;
}}
QPushButton:hover {{
    border-color: {AMBER_LINE};
    color: {AMBER_HI};
    background-color: {S4};
}}
QPushButton:pressed {{
    background-color: {S2};
}}
QPushButton:disabled {{
    color: {T4};
    border-color: {LINE};
    background-color: {S1};
}}
QPushButton#primary {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #f0b24e, stop:1 {AMBER});
    border: 1px solid {AMBER};
    color: {AMBER_DARK};
    font-weight: 700;
}}
QPushButton#primary:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffd27d, stop:1 {AMBER_HI});
    border-color: {AMBER_HI};
    color: {AMBER_DARK};
}}
QPushButton#primary:disabled {{
    background-color: {S2};
    border-color: {LINE};
    color: {T4};
}}
QPushButton#ghost {{
    background-color: transparent;
    border: 1px solid {LINE2};
    color: {T2};
}}
QPushButton#ghost:hover {{
    background-color: {S2};
    border-color: {LINE2};
    color: {T1};
}}
QPushButton#danger {{
    background-color: {WARN_LO};
    border: 1px solid rgba(255, 159, 67, 0.38);
    color: {WARN};
    font-weight: 600;
}}
QPushButton#danger:hover {{
    background-color: rgba(255, 159, 67, 0.24);
    border-color: {WARN};
    color: {T1};
}}
QPushButton#sm {{
    padding: 4px 10px;
    border-radius: 6px;
    font-size: 11px;
}}

/* ---------------- Tables ---------------- */
QTableWidget, QTableView {{
    background: transparent;
    alternate-background-color: rgba(27, 23, 19, 0.45);
    gridline-color: {LINE};
    border: none;
    color: {T1};
    selection-background-color: rgba(232, 163, 61, 0.12);
    selection-color: {T1};
    outline: none;
}}
QTableWidget::item, QTableView::item {{
    padding: 6px 10px;
    border-bottom: 1px solid {LINE};
}}
QTableWidget::item:selected, QTableView::item:selected {{
    background: rgba(232, 163, 61, 0.10);
    color: {T1};
}}
QHeaderView {{
    background: transparent;
}}
QHeaderView::section {{
    background: {S1};
    color: {T3};
    border: none;
    border-bottom: 1px solid {LINE};
    padding: 8px 10px;
    font-size: 11px;
    font-weight: 600;
}}

/* ---------------- Inputs ---------------- */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: {S2};
    border: 1px solid {LINE2};
    border-radius: 8px;
    color: {T1};
    padding: 6px 10px;
    min-height: 20px;
    font-size: 12px;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border-color: {AMBER};
}}
QComboBox::drop-down {{
    border: none;
    width: 24px;
}}
QComboBox QAbstractItemView {{
    background: {S2};
    border: 1px solid {LINE2};
    color: {T1};
    selection-background-color: {AMBER_LO};
    selection-color: {AMBER_HI};
    outline: none;
}}
QCheckBox {{
    spacing: 8px;
    color: {T2};
    background: transparent;
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border: 1px solid {LINE2};
    border-radius: 4px;
    background: {S2};
}}
QCheckBox::indicator:checked {{
    background: {AMBER};
    border-color: {AMBER};
}}

/* ---------------- Text & Logs ---------------- */
QPlainTextEdit, QTextEdit {{
    background: {S1};
    border: 1px solid {LINE};
    border-radius: 10px;
    color: {T2};
    font-family: {FONT_MONO};
    font-size: 11px;
    padding: 8px 10px;
}}
QTextBrowser#narrative {{
    background: transparent;
    border: none;
    color: {T2};
    font-family: {FONT_SANS};
    font-size: 13px;
}}

/* ---------------- StatusBar & Scrollbars ---------------- */
QStatusBar {{
    background: {S1};
    color: {T3};
    border-top: 1px solid {LINE};
    font-size: 11px;
    min-height: 28px;
}}
QStatusBar::item {{
    border: none;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {LINE2};
    border-radius: 4px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{
    background: {T4};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: none;
    height: 0px;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {LINE2};
    border-radius: 4px;
    min-width: 28px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: none;
    width: 0px;
}}
QToolTip {{
    background: {S3};
    color: {T1};
    border: 1px solid {LINE2};
    border-radius: 6px;
    padding: 6px 8px;
    font-size: 12px;
}}
QSplitter::handle {{
    background: transparent;
}}
QTabWidget::pane {{
    border: 1px solid {LINE};
    border-radius: 10px;
    background: {S1};
}}
QTabBar::tab {{
    background: {S2};
    color: {T2};
    padding: 7px 14px;
    border: 1px solid {LINE};
    border-radius: 6px;
    margin-right: 4px;
}}
QTabBar::tab:selected {{
    color: {T1};
    background: {S4};
    font-weight: 600;
}}
"""
