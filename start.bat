@echo off
rem Start OmniOperator WorkWeb in this console.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start.ps1" %*
set "omniExit=%errorlevel%"
if not "%omniExit%"=="0" pause
exit /b %omniExit%
