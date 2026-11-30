@echo off
chcp 949 >nul
cd /d "%~dp0"
echo ==============================================
echo  VehicleDB.exe 만들기 (선택 사항)
echo ==============================================
py -m pip install pyinstaller
py -m PyInstaller --noconfirm --windowed --name VehicleDB --collect-all psycopg --collect-all psycopg_binary --collect-submodules keyring.backends run_app.py
if errorlevel 1 (
  echo [오류] exe 만들기에 실패했습니다.
  pause
  exit /b 1
)
echo.
echo 완료: dist\VehicleDB\VehicleDB.exe  (dist\VehicleDB 폴더 전체를 다른 PC로 복사해서 사용)
pause
