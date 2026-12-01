@echo off
chcp 949 >nul
cd /d "%~dp0"
echo ==============================================
echo  VehicleDB.exe 만들기 (선택 사항)
echo ==============================================
py -m pip install pyinstaller
py -m PyInstaller --noconfirm --clean --distpath . VehicleDB.spec
if errorlevel 1 (
  echo [오류] exe 만들기에 실패했습니다.
  pause
  exit /b 1
)
if exist build rmdir /s /q build
echo.
echo 완료: VehicleDB.exe
pause
