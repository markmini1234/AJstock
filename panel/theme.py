"""Warm-carbon amber trading terminal for the native Qt panel."""

BG = "#100e0b"
BG2 = "#181410"
BG3 = "#211b15"
BG4 = "#2a2219"
FG = "#f7f0e3"
FG_DIM = "#c9bca8"
FG_FAINT = "#b2a48f"
AMBER = "#e9ad43"
AMBER_BRIGHT = "#ffd071"
AMBER_DIM = "#7e5b28"
RED = "#ef655a"
GREEN = "#42b77b"
BLUE = "#7fb4cf"
BORDER = "#352c22"

QSS = f"""
QWidget {{
    background: {BG};
    color: {FG};
    font-family: "Avenir Next", "PingFang SC", "Hiragino Sans GB";
    font-size: 13px;
}}
QMainWindow, QDialog {{ background: {BG}; }}
QLabel#brandMark {{
    color: {AMBER_BRIGHT};
    font-family: "Songti SC", "STSong", "Noto Serif CJK SC";
    font-size: 38px;
    font-weight: 600;
}}
QLabel#brandSub {{ color: {FG_FAINT}; font-size: 9px; letter-spacing: 1.5px; }}
QLabel#pageTitle {{
    color: {AMBER_BRIGHT};
    font-family: "Songti SC", "STSong";
    font-size: 24px;
    font-weight: 600;
}}
QLabel#pageSub {{ color: {FG_DIM}; font-size: 11px; }}
QLabel#hint {{ color: {FG_DIM}; }}
QLabel#cardTitle {{ color: {FG_DIM}; font-size: 12px; }}
QLabel#cardValue {{
    color: {FG};
    font-family: "Menlo", "Consolas";
    font-size: 23px;
    font-weight: 600;
}}
QLabel#cardSub {{ color: {FG_FAINT}; font-size: 11px; }}
QLabel#chip {{
    background: {BG3};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 3px 9px;
    color: {FG_DIM};
    font-size: 10px;
}}
QLabel#chipOk {{ color: {GREEN}; border-color: rgba(66,183,123,.42); }}
QLabel#chipBad {{ color: {RED}; border-color: rgba(239,101,90,.42); }}
QLabel#warning {{
    color: {AMBER_BRIGHT};
    background: rgba(233,173,67,.12);
    border: 1px solid rgba(255,208,113,.42);
    border-radius: 7px;
    padding: 7px 10px;
    font-size: 12px;
}}
QFrame#card {{
    background: {BG2};
    border: 1px solid {BORDER};
    border-radius: 10px;
}}
QFrame#accentCard {{
    background: {BG3};
    border: 1px solid rgba(233,173,67,.28);
    border-radius: 10px;
}}
QTableWidget {{
    background: {BG2};
    alternate-background-color: {BG3};
    gridline-color: {BORDER};
    border: 1px solid {BORDER};
    border-radius: 7px;
    color: {FG};
    selection-background-color: {AMBER_DIM};
    selection-color: {AMBER_BRIGHT};
}}
QHeaderView::section {{
    background: {BG3};
    color: {AMBER_BRIGHT};
    border: none;
    border-bottom: 1px solid {BORDER};
    padding: 7px;
    font-size: 11px;
    font-weight: 600;
}}
QPushButton {{
    background: {BG3};
    border: 1px solid {BORDER};
    border-radius: 7px;
    padding: 7px 14px;
}}
QPushButton:hover {{ border-color: {AMBER}; color: {AMBER_BRIGHT}; }}
QPushButton:disabled {{ color: {FG_FAINT}; border-color: {BORDER}; background: {BG2}; }}
QPushButton#primary {{
    background: {AMBER};
    border-color: {AMBER};
    color: #1a1309;
    font-weight: 700;
}}
QPushButton#primary:hover {{ background: {AMBER_BRIGHT}; }}
QPushButton#primary:disabled {{
    background: {BG2};
    border-color: {BORDER};
    color: {FG_FAINT};
}}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{
    width: 15px;
    height: 15px;
    border: 1px solid {BORDER};
    border-radius: 3px;
    background: {BG3};
}}
QCheckBox::indicator:checked {{
    background: {AMBER};
    border-color: {AMBER};
}}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: {BG3};
    border: 1px solid {BORDER};
    border-radius: 6px;
    color: {FG};
    padding: 6px 8px;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border-color: {AMBER};
}}
QComboBox QAbstractItemView {{
    background: {BG3};
    border: 1px solid {BORDER};
    color: {FG};
    selection-background-color: {AMBER_DIM};
    selection-color: {AMBER_BRIGHT};
}}
QToolTip {{
    background: {BG3};
    color: {FG};
    border: 1px solid {AMBER_DIM};
    padding: 5px;
}}
QListWidget#nav {{
    background: {BG2};
    border: none;
    border-right: 1px solid {BORDER};
    padding: 10px 8px;
}}
QListWidget#nav::item {{
    color: {FG_DIM};
    padding: 10px 12px;
    border-radius: 7px;
    margin: 1px 0;
}}
QListWidget#nav::item:selected {{
    background: {AMBER_DIM};
    color: #171006;
    font-weight: 700;
}}
QListWidget#nav::item:hover:!selected {{ background: {BG3}; color: {FG}; }}
QStatusBar {{ background: {BG3}; color: {FG_DIM}; border-top: 1px solid {BORDER}; }}
QPlainTextEdit {{
    background: #0d0b09;
    border: 1px solid {BORDER};
    border-radius: 7px;
    color: #d8ccb7;
    font-family: "Menlo", "Consolas";
    font-size: 11px;
}}
QScrollBar:vertical {{ background: {BG2}; width: 9px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 4px; min-height: 24px; }}
QTabWidget::pane {{ border: 1px solid {BORDER}; background: {BG2}; }}
QTabBar::tab {{ background: {BG3}; padding: 7px 15px; border: 1px solid {BORDER}; }}
QTabBar::tab:selected {{ color: {AMBER}; background: {BG2}; }}
"""
