@echo off
rem Build the standalone (offline) edition: dist-standalone\DanbooruTagExplorer\DanbooruTagExplorer.exe and a zip.
rem Paths given to PyInstaller are absolute because it resolves them from the spec folder.
rem The seed is made from your own local Tag Database without any lists, settings or keys (ADR 0015).
rem It stops when that Tag data is older than the full app's automatic update (TAG_DATABASE_MAX_AGE);
rem build_standalone.cmd --allow-old-data builds anyway.
rem The bundle leaves out tkinter (Tcl/Tk) and the mypy checker: nothing here imports them, and they were about 12 MB.
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run start.cmd once first so the Python environment and the local Tag Database exist.
  goto :error
)
.venv\Scripts\python.exe -m pip install -r requirements-standalone.txt || goto :error
cd frontend
if not exist "node_modules" call npm ci || goto :error
call npm run build || goto :error
cd ..
.venv\Scripts\python.exe standalone\build_seed.py %* || goto :error
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onedir --windowed ^
  --name DanbooruTagExplorer ^
  --paths "%CD%" ^
  --collect-submodules uvicorn ^
  --collect-all opencc ^
  --exclude-module tkinter --exclude-module mypy --exclude-module mypy_extensions --exclude-module ast_serialize ^
  --add-data "%CD%\frontend\dist;frontend_dist" ^
  --add-data "%CD%\build\standalone\seed;seed" ^
  --workpath build\pyinstaller --specpath build\pyinstaller ^
  --distpath dist-standalone ^
  "%CD%\standalone\launcher.py" || goto :error
powershell -NoProfile -Command "Compress-Archive -Force -Path 'dist-standalone\DanbooruTagExplorer' -DestinationPath 'dist-standalone\DanbooruTagExplorer-offline.zip'" || goto :error
copy /y "build\standalone\release-notes-data.md" "dist-standalone\release-notes-data.md" >nul || goto :error
echo.
echo Built dist-standalone\DanbooruTagExplorer\DanbooruTagExplorer.exe and dist-standalone\DanbooruTagExplorer-offline.zip
echo The release notes' Tag data section is in dist-standalone\release-notes-data.md
goto :end
:error
echo.
echo Unable to build the standalone edition. Please review the message above.
exit /b 1
:end
endlocal
