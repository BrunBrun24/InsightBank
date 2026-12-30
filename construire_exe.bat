@echo off
rem Cree dist\InsightBank.exe. A lancer en double-cliquant, avec Python 3.11 ou plus installe.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  python -m venv .venv || goto erreur
)
.venv\Scripts\python.exe -m pip install --disable-pip-version-check -r requirements.txt "pyinstaller>=6.10" || goto erreur
copy /y requirements.txt .venv\installe.txt >nul
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean InsightBank.spec || goto erreur
echo.
echo Verification de l executable...
start "" /wait dist\InsightBank.exe --verifier || goto erreur
echo InsightBank.exe est pret dans le dossier dist.
explorer dist
pause
exit /b 0
:erreur
echo.
echo La creation a echoue : le message ci-dessus dit pourquoi.
pause
exit /b 1
