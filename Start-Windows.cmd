@echo off
setlocal
cd /d "%~dp0"
py -3 -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>&1
if not errorlevel 1 (
    py -3 run.py demo --open --port 0
    goto done
)
python -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>&1
if not errorlevel 1 (
    python run.py demo --open --port 0
    goto done
)
echo Please install Python 3.9 or later from https://www.python.org/downloads/
:done
pause
