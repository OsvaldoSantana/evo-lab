@echo off
rem EVO observatory (demonstration): needs Python 3, not Node.
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 scripts\observatory.py %*
) else (
  python scripts\observatory.py %*
)
if errorlevel 1 pause
