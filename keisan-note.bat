@echo off
rem keisan-note launcher (ASCII only; settings are in root.txt)
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 start.py %*
) else (
  python start.py %*
)
if errorlevel 1 pause
