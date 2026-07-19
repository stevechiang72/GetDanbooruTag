@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv || goto :error
  .venv\Scripts\python.exe -m pip install -r requirements.txt || goto :error
)
if not exist "frontend\node_modules" (
  cd frontend
  call npm ci || goto :error
  cd ..
)
if not exist "frontend\dist\index.html" (
  cd frontend
  call npm run build || goto :error
  cd ..
)
start "Danbooru Tag Explorer" http://127.0.0.1:8765
.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8765
goto :end
:error
echo.
echo Unable to start Danbooru Tag Explorer. Please review the message above.
pause
:end
endlocal
