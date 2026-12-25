@echo off
rem Stops every run (saved), frees the graphics card, then restarts Windows.
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" (
    echo Run get-python.cmd first.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -B from-source\night.py restart
pause
