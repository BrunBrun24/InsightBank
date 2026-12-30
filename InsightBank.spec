# Recette de l'exécutable : pyinstaller InsightBank.spec
from PyInstaller.utils.hooks import collect_all

datas, binaries, hiddenimports = [("src/web", "web")], [], ["xlrd", "openpyxl", "xlsxwriter"]
for package in ("yfinance", "curl_cffi"):
    try:
        found = collect_all(package)
    except Exception:
        continue
    datas += found[0]
    binaries += found[1]
    hiddenimports += found[2]

analysis = Analysis(
    ["src/main.py"],
    pathex=["src"],
    datas=datas,
    binaries=binaries,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "pytest", "IPython"],
)
exe = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    analysis.binaries,
    analysis.datas,
    name="InsightBank",
    console=False,
    icon="outils/insightbank.ico",
)
