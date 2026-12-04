@echo off
setlocal
cd /d "%~dp0"
py -3.11 "%~dp0independent-windows\setup.py" start --all-assets
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" echo ICARUS command failed: %RESULT%
pause
exit /b %RESULT%
