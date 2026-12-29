@echo off
chcp 65001 >nul
title SVJ Správce

rem Spustí SVJ Správce ve vlastním okně. Běžně stačí zástupce "SVJ Správce" na ploše.
rem Pokud zabalená aplikace (aplikace\SVJ-Spravce\SVJ-Spravce.exe) neexistuje,
rem spustí se ze zdrojových kódů přes Python (a případně doinstaluje knihovny).

cd /d "%~dp0"

if exist "aplikace\SVJ-Spravce\SVJ-Spravce.exe" (
    start "" "aplikace\SVJ-Spravce\SVJ-Spravce.exe"
    exit /b 0
)

if not exist ".venv\Scripts\python.exe" (
    echo Vytvářím virtuální prostředí Pythonu...
    python -m venv .venv || goto :error
)

.\.venv\Scripts\python -c "import fastapi, uvicorn, webview" 2>nul
if errorlevel 1 (
    echo Instaluji potřebné knihovny, chvíli strpení...
    .\.venv\Scripts\python -m pip install -r backend\requirements.txt || goto :error
)

start "" ".venv\Scripts\pythonw.exe" "backend\desktop.py"
exit /b 0

:error
echo.
echo [!] Instalace se nezdařila. Zkontrolujte připojení k internetu a že je nainstalovaný Python 3.12.
pause
exit /b 1
