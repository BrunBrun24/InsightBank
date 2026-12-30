@echo off
rem Lance l application depuis son code, avec Python 3.11 ou plus installe.
cd /d "%~dp0"
rem installe.txt garde la liste de ce qui est installe : si elle a change, on complete
fc /b requirements.txt .venv\installe.txt >nul 2>&1 && goto lancer
echo Installation, quelques minutes au premier lancement...
if not exist .venv\Scripts\python.exe (
  python -m venv .venv || goto erreur
)
.venv\Scripts\python.exe -m pip install --disable-pip-version-check -r requirements.txt || goto erreur
copy /y requirements.txt .venv\installe.txt >nul
:lancer
.venv\Scripts\python.exe src\main.py || goto erreur
exit /b 0
:erreur
echo.
echo Le lancement a echoue : le message ci-dessus dit pourquoi.
pause
exit /b 1
