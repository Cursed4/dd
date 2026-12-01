# PyInstaller spec — build with:  pyinstaller packaging/chessviewer.spec
# Expects the Stockfish binary in packaging/stockfish/ (CI downloads it).
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
exe_name = "stockfish.exe" if sys.platform == "win32" else "stockfish"
datas = [(str(ROOT / "THIRD_PARTY_LICENSES.md"), ".")]
sf_dir = ROOT / "packaging" / "stockfish"
binaries = []
if (sf_dir / exe_name).exists():
    binaries.append((str(sf_dir / exe_name), "stockfish"))
for lic in ("Copying.txt", "COPYING.txt", "AUTHORS"):
    if (sf_dir / lic).exists():
        datas.append((str(sf_dir / lic), "stockfish"))

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=["PySide6.QtSvg"],
    excludes=["tkinter", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore",
              "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtMultimedia", "PySide6.QtCharts"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="LiveChessViewer",
          console=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="LiveChessViewer", upx=False)
