@echo off
setlocal
pushd "%~dp0"
if not exist ".venv\Scripts\python.exe" goto setup
if not exist "dist\index.html" goto setup
".venv\Scripts\python.exe" -c "import urllib.request,json; assert 'users' in json.load(urllib.request.urlopen('http://127.0.0.1:8127/api/session',timeout=2))" 2>nul
if not errorlevel 1 goto browse
echo Opening MerchPilot. Keep this window open while you work.
start "" /b ".venv\Scripts\python.exe" -c "import time,webbrowser; time.sleep(4);webbrowser.open('http://127.0.0.1:8127/')"
".venv\Scripts\python.exe" -m uvicorn app:app --host 127.0.0.1 --port 8127
if errorlevel 1 pause
goto end
:browse
start "" http://127.0.0.1:8127/
goto end
:setup
echo First run: follow the setup instructions in README.md
pause
:end
popd
