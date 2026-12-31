@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run Setup.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -c "import PIL" >nul 2>&1
if errorlevel 1 (
  echo Run Setup.bat to install Pillow.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" "plex_imdb_posters.py"
echo.
pause
