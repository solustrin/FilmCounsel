"""Build a standalone Windows executable (dist/FilmCounsel.exe) using PyInstaller."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

EXCLUDED_MODULES: tuple[str, ...] = (
    # Heavy optional/dev packages that may exist in a developer's global environment
    "PIL",
    "numpy",
    "scipy",
    "matplotlib",
    "pandas",
    "sklearn",
    "scikit-learn",
    "lightgbm",
    "torch",
    "tensorflow",
    "pygame",
    "fastapi",
    "uvicorn",
    "flask",
    "django",
    "tkinter",
    "pytest",
    "_pytest",
    "unittest",
    # Unused heavy PySide6 modules to keep the standalone executable lean
    "PySide6.Qt3DAnimation",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DExtras",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DRender",
    "PySide6.QtBluetooth",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtDesigner",
    "PySide6.QtGraphs",
    "PySide6.QtHelp",
    "PySide6.QtLocation",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtNetwork",
    "PySide6.QtNfc",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtPositioning",
    "PySide6.QtPrintSupport",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuick3D",
    "PySide6.QtQuickControls2",
    "PySide6.QtQuickWidgets",
    "PySide6.QtRemoteObjects",
    "PySide6.QtScxml",
    "PySide6.QtSensors",
    "PySide6.QtSerialBus",
    "PySide6.QtSerialPort",
    "PySide6.QtSpatialAudio",
    "PySide6.QtSql",
    "PySide6.QtStateMachine",
    "PySide6.QtTest",
    "PySide6.QtTextToSpeech",
    "PySide6.QtUiTools",
    "PySide6.QtWebChannel",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebSockets",
    "PySide6.QtXml",
)


def main() -> int:
    sep = ";" if os.name == "nt" else ":"
    assets_src = ROOT / "assets"
    icon_path = assets_src / "logo.ico"

    cmd: list[str] = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        "FilmCounsel",
        "--add-data",
        f"{assets_src}{sep}assets",
        "--hidden-import",
        "PySide6.QtSvg",
        "--hidden-import",
        "PySide6.QtSvgWidgets",
        "--distpath",
        str(ROOT / "dist"),
        "--workpath",
        str(ROOT / "build" / "pyinstaller"),
        "--specpath",
        str(ROOT / "build"),
    ]
    if icon_path.exists():
        cmd.extend(["--icon", str(icon_path)])

    for mod in EXCLUDED_MODULES:
        cmd.extend(["--exclude-module", mod])

    cmd.append(str(ROOT / "app.py"))

    print("Building FilmCounsel executable...")
    proc = subprocess.run(cmd, cwd=str(ROOT), check=False)
    if proc.returncode != 0:
        return proc.returncode

    exe_name = "FilmCounsel.exe" if os.name == "nt" else "FilmCounsel"
    out_exe = ROOT / "dist" / exe_name
    if out_exe.exists():
        size_mb = out_exe.stat().st_size / (1024 * 1024)
        print(f"Built {out_exe} ({size_mb:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
