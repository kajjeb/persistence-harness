@echo off
rem Lets one run play a game on another computer, or takes that away again.
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" (
    echo Run get-python.cmd first.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -B from-source\game_link.py
pause
