@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
py -3 -I -B -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>&1
if not errorlevel 1 (
  py -3 -I -B -X utf8 publisher.py %*
  goto done
)
python -I -B -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>&1
if not errorlevel 1 (
  python -I -B -X utf8 publisher.py %*
  goto done
)
echo Python 3.9+ is required. https://www.python.org/downloads/
:done
pause
endlocal
