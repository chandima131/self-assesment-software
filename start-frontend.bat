@echo off
title SA Tracker - web app (keep this window open)
rem Starts the web app on http://localhost:3000 (first run installs packages)
cd /d "%~dp0frontend"
if not exist node_modules (
  echo Installing packages, this takes a minute...
  call npm install || goto :fail
)
call npm run dev
echo.
echo The web app stopped. If there is an error above, copy it and send it to Claude.
pause
exit /b

:fail
echo.
echo Setup failed. Copy the error above and send it to Claude.
pause
