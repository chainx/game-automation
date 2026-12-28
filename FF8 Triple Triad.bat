@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Project Python environment not found at .venv\Scripts\python.exe.
    pause
    exit /b 1
)
echo Start FFVIII and stand beside an NPC. Press F10 to start or stop.
".venv\Scripts\python.exe" -u "Final Fantasy VIII\automation.py" --no-log --opponent Zell %*
if errorlevel 1 pause
endlocal
