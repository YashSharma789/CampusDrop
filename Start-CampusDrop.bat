@echo off
setlocal
cd /d "%~dp0"
set "CAMPUS_MODE=demo"
set "CAMPUS_DB="
set "DATABASE_URL="
set "FCM_ACCOUNT_JSON="
set "FCM_WEB_JSON="
if exist .venv\Scripts\python.exe goto deps
where py >nul 2>nul
if errorlevel 1 (
 python -m venv .venv
) else (
 py -3 -m venv .venv
)
if errorlevel 1 goto error
:deps
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto error
echo Opening CampusDrop at http://127.0.0.1:8000 - keep this window open.
start "" /b .venv\Scripts\pythonw.exe open_browser.py
.venv\Scripts\python.exe app.py
if errorlevel 1 goto error
exit /b
:error
echo Setup failed. Check Python 3.11 or newer, internet access and port 8000.
pause
