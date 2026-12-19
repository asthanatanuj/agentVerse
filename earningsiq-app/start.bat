@echo off
REM EarningsIQ: installs dependencies (first run) and opens the web UI at http://127.0.0.1:8080
cd /d "%~dp0"
if not exist .venv ( python -m venv .venv )
call .venv\Scripts\activate.bat
pip install -q -r requirements.txt
if not exist .env copy .env.example .env
python -m ui.server
pause
