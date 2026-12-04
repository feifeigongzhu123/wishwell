@echo off
setlocal
cd /d "%~dp0backend"
if not exist "..\data" mkdir "..\data"
if not defined PORT set PORT=8000

python -c "import fastapi, uvicorn, cryptography" >nul 2>&1
if errorlevel 1 (
  echo Installing dependencies...
  python -m pip install -r "..\requirements.txt"
)

echo.
echo   WishWell
echo   Frontend: http://127.0.0.1:%PORT%/
echo   Admin:    http://127.0.0.1:%PORT%/admin
echo   Admin token file: ..\data\admin-token.txt
echo   Press Ctrl+C to stop.
echo.
python -m uvicorn app:app --host 127.0.0.1 --port %PORT%
