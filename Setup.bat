@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
echo Plex IMDb Poster Tool - first-time setup
echo Creates a local Python environment and installs Pillow from PyPI.
echo No Plex data will be changed.
set /p "OK=Continue? [Y/N]: "
if /i not "%OK%"=="Y" exit /b 0
if exist ".venv\Scripts\python.exe" goto install
py -3.14 -c "import sys; assert sys.version_info[:2] == (3,14)" >nul 2>&1
if not errorlevel 1 (
  py -3.14 -m venv .venv
  if not errorlevel 1 goto install
)
python -c "import sys; assert (3,12) <= sys.version_info[:2] <= (3,14)" >nul 2>&1
if errorlevel 1 (
  echo Install Python 3.14 from https://www.python.org/downloads/ first.
  echo Then close this window and run Setup.bat again.
  pause
  exit /b 1
)
python -m venv .venv
if errorlevel 1 goto failed
:install
".venv\Scripts\python.exe" -m pip install "Pillow>=10.1"
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -c "from PIL import Image, ImageFont; print('Setup complete.')"
if errorlevel 1 goto failed
echo Now double-click Run-Plex-IMDb-Tool.bat.
pause
exit /b 0
:failed
echo Setup failed. Review the output above, then try again.
pause
exit /b 1
