@echo off
rem Opens the backend and the web app in two windows, then the browser
start "SA Tracker - backend" cmd /k ""%~dp0start-backend.bat""
timeout /t 8 /nobreak >nul
start "SA Tracker - web app" cmd /k ""%~dp0start-frontend.bat""
timeout /t 10 /nobreak >nul
start "" http://localhost:3000
