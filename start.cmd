@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv || goto :error
  .venv\Scripts\python.exe -m pip install -r requirements.txt || goto :error
)
rem An existing environment may predate a newer requirement (opencc, ADR 0023).
.venv\Scripts\python.exe -c "import opencc" 2>nul || .venv\Scripts\python.exe -m pip install -r requirements.txt || goto :error
if not exist "frontend\node_modules" (
  cd frontend
  call npm ci || goto :error
  cd ..
)
rem Rebuild the UI when its sources are newer than the last build.
if exist "frontend\dist\index.html" (
  powershell -NoProfile -Command "$built=(Get-Item 'frontend\dist\index.html').LastWriteTime; $stale=Get-ChildItem 'frontend\src','frontend\index.html','frontend\package.json' -Recurse -File | Where-Object { $_.LastWriteTime -gt $built }; if ($stale) { exit 1 }"
  if errorlevel 1 del "frontend\dist\index.html"
)
if not exist "frontend\dist\index.html" (
  cd frontend
  call npm run build || goto :error
  cd ..
)
start "Danbooru Tag Explorer" http://127.0.0.1:8766
.venv\Scripts\python.exe -m uvicorn --factory backend.app.main:create_default_app --host 127.0.0.1 --port 8766
goto :end
:error
echo.
echo Unable to start Danbooru Tag Explorer. Please review the message above.
pause
:end
endlocal
