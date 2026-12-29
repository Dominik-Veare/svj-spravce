@echo off
chcp 65001 >nul
title SVJ Správce - sestavení aplikace (.exe)

rem Sestaví samostatnou aplikaci do aplikace\SVJ-Spravce\SVJ-Spravce.exe.
rem Spusťte po každé změně kódu (backend i frontend).
rem Data (svj_data.db, archiv, zalohy) zůstávají v této složce a nebalí se.

cd /d "%~dp0"

tasklist /FI "IMAGENAME eq SVJ-Spravce.exe" 2>nul | find /I "SVJ-Spravce.exe" >nul
if not errorlevel 1 (
    echo [!] SVJ Správce je spuštěný. Zavřete okno aplikace a spusťte sestavení znovu.
    pause
    exit /b 1
)

echo [1/3] Sestavuji frontend...
pushd frontend
call npm run build || (popd & goto :error)
popd

echo [2/3] Kontroluji nástroje pro sestavení...
.\.venv\Scripts\python -m pip install -q -r backend\requirements-dev.txt || goto :error

echo [3/3] Balím aplikaci (PyInstaller)...
.\.venv\Scripts\python -m PyInstaller --noconfirm --clean --windowed ^
  --name SVJ-Spravce ^
  --icon "%~dp0backend\svj.ico" ^
  --distpath "%~dp0aplikace" ^
  --workpath "%~dp0build\pyinstaller" ^
  --specpath "%~dp0build" ^
  --paths "%~dp0backend" ^
  --add-data "%~dp0backend\static;static" ^
  --collect-submodules uvicorn ^
  --collect-submodules routers ^
  --collect-submodules services ^
  --collect-all webview ^
  "%~dp0backend\desktop.py" || goto :error

echo.
echo Hotovo: aplikace\SVJ-Spravce\SVJ-Spravce.exe
exit /b 0

:error
echo.
echo [!] Sestavení selhalo.
pause
exit /b 1
