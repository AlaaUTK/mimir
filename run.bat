@echo off
chcp 65001 >nul
title Mimir v1.0.0
echo ============================================================
echo   MIMIR - MEVZUAT ETKI ANALIZI VE DUZENLEME ASISTANI (v1.0.0)
echo ============================================================
echo.

cd /d "%~dp0"

python --version >nul 2>&1
if errorlevel 1 (
    echo [HATA] Python bulunamadi! Lutfen Python 3.14 kurun ve PATH'e ekleyin.
    pause
    exit /b 1
)

if not exist "venv\Scripts\python.exe" (
    echo [Ilk Kurulum] Sanal ortam ^(venv^) olusturuluyor ve kutuphaneler kuruluyor...
    python -m venv venv
    "venv\Scripts\python.exe" -m pip install --upgrade pip >nul 2>&1
    "venv\Scripts\pip.exe" install -r requirements.txt -c requirements.lock
    if errorlevel 1 (
        echo [HATA] Kutuphaneler kurulurken bir sorun olustu.
        pause
        exit /b 1
    )
    echo [Ilk Kurulum] Tamamlandi!
    echo.
)

if not exist ".env" (
    if exist ".env.example" (
        copy ".env.example" ".env" >nul
    )
)

for /f "tokens=5" %%a in ('netstat -aon ^| findstr ":8501 " ^| findstr "LISTENING"') do (
    echo [Bilgi] 8501 portundaki eski sunucu kapatiliyor ^(PID: %%a^)...
    taskkill /F /PID %%a >nul 2>&1
)

echo [Bilgi] Tarayicida http://127.0.0.1:8501 aciliyor...
start "" cmd /c "timeout /t 2 /nobreak >nul && start http://127.0.0.1:8501"

echo [Bilgi] Sunucu baslatiliyor ^(Kapatmak icin Ctrl+C veya pencereyi kapatin^)...
echo.
"venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8501
pause
