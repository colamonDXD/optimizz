@echo off
setlocal
cd /d "%~dp0"
if exist .venv\Scripts\python.exe goto deps
echo Creating the Python environment...
py -3 -m venv .venv && goto deps
python -m venv .venv && goto deps
for /d %%P in ("%USERPROFILE%\AppData\Local\Python\pythoncore-3.*" "%USERPROFILE%\AppData\Local\Programs\Python\Python3*") do (
  if exist "%%~fP\python.exe" (
    "%%~fP\python.exe" -m venv .venv && goto deps
  )
)
echo Please install Python 3.10 or newer.
goto failed
:deps
set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import fastapi,uvicorn,numpy,scipy,httpx,dotenv,pydantic,pytest" 2>nul || "%PY%" -m pip install -r requirements.txt || goto failed
if not exist .env copy .env.example .env >nul
echo Open http://127.0.0.1:8015/diagnose
if not defined OPTUNE_NO_BROWSER start "" http://127.0.0.1:8015/diagnose
"%PY%" -m uvicorn server.main:app --host 127.0.0.1 --port 8015
if not errorlevel 1 exit /b 0
:failed
echo OpTune could not start. Check the error above and retry.
if not defined OPTUNE_NO_BROWSER pause
exit /b 1

