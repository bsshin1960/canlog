@echo off
chcp 949 >nul
cd /d "%~dp0"
echo 프로그램을 실행합니다. 오류가 나면 이 창에 내용이 표시됩니다.
py -m vehicle_db_manager
echo.
echo 프로그램이 종료되었습니다.
pause
