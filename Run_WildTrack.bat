@echo off
cd /d "%~dp0"
py -3.12 --version >nul 2>&1
if not errorlevel 1 (
    py -3.12 launch.py %*
    goto end
)
py -3.11 --version >nul 2>&1
if not errorlevel 1 (
    py -3.11 launch.py %*
    goto end
)
python --version >nul 2>&1
if not errorlevel 1 (
    python launch.py %*
    goto end
)
echo Install Python 3.11 or 3.12, then try again.
:end
pause
