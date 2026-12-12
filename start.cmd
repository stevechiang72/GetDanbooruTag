@echo off
setlocal
cd /d "%~dp0"
rem A .venv copied from another computer points at that computer's Python and cannot run here: rebuild it.
if exist ".venv\Scripts\python.exe" (
  .venv\Scripts\python.exe -c "import sys" >nul 2>nul || (
    echo The virtual environment here was made on another computer. Rebuilding it...
    rmdir /s /q ".venv"
  )
)
if not exist ".venv\Scripts\python.exe" (
  where py >nul 2>nul || (
    echo Python 3 is not installed. Install it from https://www.python.org/downloads/ ^(tick "Add python.exe to PATH"^), then run this again.
    goto :error
  )
  py -3 -m venv .venv || goto :error
  .venv\Scripts\python.exe -m pip install -r requirements.txt || goto :error
)
rem An existing environment may predate a newer requirement (opencc, ADR 0023).
.venv\Scripts\python.exe -c "import opencc" 2>nul || .venv\Scripts\python.exe -m pip install -r requirements.txt || goto :error
rem Rebuild the UI when its sources are newer than the last build.
if exist "frontend\dist\index.html" (
  powershell -NoProfile -Command "$built=(Get-Item 'frontend\dist\index.html').LastWriteTime; $stale=Get-ChildItem 'frontend\src','frontend\index.html','frontend\package.json' -Recurse -File | Where-Object { $_.LastWriteTime -gt $built }; if ($stale) { exit 1 }"
  if errorlevel 1 del "frontend\dist\index.html"
)
rem Node.js is only needed to build the UI, so a copy that already has frontend\dist runs without it.
if not exist "frontend\dist\index.html" (
  where npm >nul 2>nul || (
    echo Node.js is not installed. Install the LTS version from https://nodejs.org/, then run this again.
    goto :error
  )
  cd frontend
  if not exist "node_modules" call npm ci || goto :error
  call npm run build || goto :error
  cd ..
)
start "Danbooru Tag Explorer" http://127.0.0.1:8766
.venv\Scripts\python.exe -m backend.app.serve
goto :end
:error
echo.
echo Unable to start Danbooru Tag Explorer. Please review the message above.
pause
:end
endlocal
