@echo off
chcp 949 >nul
cd /d "%~dp0"
echo ==============================================
echo  차량 DB 관리자 - 필요한 부품 설치 (처음 한 번만)
echo ==============================================
where py >nul 2>nul
if errorlevel 1 (
  echo.
  echo [오류] Python이 설치되어 있지 않습니다.
  echo  1. 인터넷 브라우저에서 https://www.python.org/downloads/ 를 엽니다.
  echo  2. Download Python 버튼으로 받은 파일을 실행합니다.
  echo  3. 설치 첫 화면 맨 아래 "Add python.exe to PATH" 에 체크한 뒤 Install Now 를 누릅니다.
  echo  4. 설치가 끝나면 이 install.bat 를 다시 더블클릭합니다.
  echo.
  pause
  exit /b 1
)
py -m pip install --upgrade pip
py -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo [오류] 설치에 실패했습니다. 인터넷 연결을 확인한 뒤 다시 실행하세요.
  pause
  exit /b 1
)
echo.
echo 설치가 끝났습니다. 이제 run.bat 를 더블클릭하면 프로그램이 열립니다.
pause
