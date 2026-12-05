# -*- mode: python ; coding: utf-8 -*-
"""Cross-platform PyInstaller spec for macOS (.app) and Windows (.exe folder)."""

import os
import sys

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform == "win32"

ICON_MAC = os.path.join(ROOT, "packaging", "AppIcon.icns")
ICON_WIN = os.path.join(ROOT, "packaging", "AppIcon.ico")
TDX_NAME = "tdx_service.exe" if IS_WIN else "tdx_service"
TDX_BIN = os.path.join(ROOT, "packaging", "bin", TDX_NAME)

datas = [
    (os.path.join(ROOT, "config.json"), "."),
    (os.path.join(ROOT, "data", "universe_hs.json"), "data"),
]
if os.path.isfile(os.path.join(ROOT, "data", "concept_heat.example.json")):
    datas.append((os.path.join(ROOT, "data", "concept_heat.example.json"), "data"))

binaries = []
if os.path.isfile(TDX_BIN):
    binaries.append((TDX_BIN, "bin"))

excludes = [
    "PySide6.QtWebEngine",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtQml",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtSql",
    "PySide6.QtPdf",
    "PySide6.QtCharts",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtPositioning",
    "PySide6.QtSensors",
    "tkinter",
    "matplotlib",
    "numpy",
    "pandas",
]

a = Analysis(
    [os.path.join(ROOT, "panel", "app.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=[
        "positive_bias.api.server",
        "positive_bias.services.panel_data",
        "positive_bias.services.panel",
        "positive_bias.services.llm",
        "positive_bias.services.actions",
        "positive_bias.services.scanner",
        "positive_bias.services.planner",
        "positive_bias.services.paper",
        "positive_bias.services.backtest",
        "positive_bias.services.strategy",
        "positive_bias.data.tdx",
        "positive_bias.data.eastmoney",
        "positive_bias.data.tencent",
        "positive_bias.data.events",
        "positive_bias.data.universe",
        "zoneinfo",
        "tzdata",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="正乖离",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=(ICON_WIN if (IS_WIN and os.path.isfile(ICON_WIN)) else None),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="正乖离",
)

if IS_MAC:
    app = BUNDLE(
        coll,
        name="正乖离.app",
        icon=ICON_MAC if os.path.isfile(ICON_MAC) else None,
        bundle_identifier="com.positivebias.tdxpanel",
        info_plist={
            "CFBundleName": "正乖离",
            "CFBundleDisplayName": "正乖离",
            "CFBundleShortVersionString": "1.0.0",
            "CFBundleVersion": "1.0.0",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "12.0",
        },
    )
