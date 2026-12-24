@echo off
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  py -3 -c "import sys; sys.exit(sys.version_info < (3,11))" || (echo Install Python 3.11 or newer including the py launcher. & pause & exit /b 1)
  py -3 -m venv .venv || exit /b 1
)
fc /b requirements.txt .venv\.nortivation-requirements >nul 2>nul
if errorlevel 1 (
  .venv\Scripts\python.exe -m pip install -r requirements.txt || exit /b 1
  copy /y requirements.txt .venv\.nortivation-requirements >nul
)
.venv\Scripts\python.exe run.py
