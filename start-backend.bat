@echo off
title SA Tracker - backend (keep this window open)
rem Starts the API on http://localhost:8000 (installs or updates packages first)
cd /d "%~dp0backend"
if not exist .env (
  copy .env.example .env >nul
  echo Created backend\.env - open it in Notepad and paste your Anthropic API key to turn on AI.
)
if not exist .venv\Scripts\activate.bat (
  echo Creating Python environment...
  python -m venv .venv || goto :fail
)
call .venv\Scripts\activate.bat || goto :fail
echo Installing / checking packages...
python -m pip install -q -r requirements.txt || goto :fail
echo.
echo Backend starting at http://localhost:8000  (close this window to stop it)
python -m uvicorn app.main:app --reload --port 8000
echo.
echo The backend stopped. If there is an error above, copy it and send it to Claude.
pause
exit /b

:fail
echo.
echo Setup failed. Copy the error above and send it to Claude.
pause
