@echo off
chcp 65001 >nul
title Lux Studio
cd /d "%~dp0"
rem Zwischendateien auf D: statt auf die volle Festplatte C:
set GRADIO_TEMP_DIR=%~dp0.gradio-temp
set PYTHONIOENCODING=utf-8
if not exist ".venv\Scripts\python.exe" (
  echo Erster Start: Lux Studio wird eingerichtet, das dauert ein paar Minuten ...
  python -m venv .venv
  set PIP_CACHE_DIR=%~dp0.pipcache
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
  ".venv\Scripts\python.exe" -m pip install gradio requests numpy pillow
)
echo Lux Studio startet. Der Browser oeffnet sich gleich (http://127.0.0.1:7860).
echo Zum Beenden dieses Fenster schliessen.
".venv\Scripts\python.exe" app.py
pause
