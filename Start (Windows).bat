@echo off
title JAGS Combat Viewer
cd /d "%~dp0"
if exist "python\python.exe" (
  "python\python.exe" app\app.py
  goto done
)
if not exist ".venv\Scripts\python.exe" (
  echo Setting up. This happens once and takes a few minutes.
  py -3 -m venv .venv || python -m venv .venv || goto nopython
)
".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt || goto done
".venv\Scripts\python.exe" app.py
goto done
:nopython
echo Python was not found. Install it from https://www.python.org/downloads/ and try again,
echo or use the Windows download from the Releases page, which has Python inside.
:done
echo.
pause
