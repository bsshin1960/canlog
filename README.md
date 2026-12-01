# 차량 DB 관리자 & DataToChart 분석기 (`canlog`)

특수차량 CAN 측정 데이터 폴더(`VehicleDB`)와 PostgreSQL(`vehicle2`) 데이터베이스를 함께 관리하고, VSB → BLF → CSV 변환 및 엑셀 차트·통계 요약·연료비/CO₂ 분석을 수행하는 Windows 데스크톱 프로그램입니다.

## 구성

- `VehicleDB_manager/`: 차량 DB 관리자 메인 프로그램 (PySide6 + PostgreSQL)
- `DataToChart/blf_gui_app.py`: VSB → BLF → CSV 변환 및 선택 시그널 엑셀 차트·통계 요약·연료비/CO₂ 분석기 (PyQt6 + python-can + cantools + ICS-VSBIO)
- `install.bat` / `run.bat` / `run_debug.bat`: Python 환경 패키지 설치 및 실행 스크립트
- `build_exe.bat` / `VehicleDB.spec` / `run_app.py`: PyInstaller 실행 파일 빌드 설정
- `프로그램 사용 설명서.pdf`: 사용 설명서

## 설치 및 실행 (Python 3.10+)

1. 필수 패키지 설치 (최초 1회):
   ```bat
   install.bat
   ```
   또는:
   ```bash
   pip install -r requirements.txt
   ```
2. 프로그램 실행:
   - 차량 DB 관리자: `run.bat` (또는 `python -m VehicleDB_manager`)
   - DataToChart 단독 실행: `python DataToChart/blf_gui_app.py` (차량 DB 관리자 상단 메뉴 `[변환 → DataToChart]`에서도 실행 가능)

## EXE 실행 파일 빌드 (선택)

- **차량 DB 관리자 (`VehicleDB.exe`)**:
  ```bash
  py -m pip install pyinstaller
  py -m PyInstaller --noconfirm --clean --distpath . VehicleDB.spec
  ```
- **DataToChart 분석기 (`DataToChart.exe`)**:
  ```bash
  py -m PyInstaller --noconfirm --clean --onefile --windowed --name DataToChart --distpath . --exclude-module PySide6 --exclude-module shiboken6 --collect-submodules can.interfaces --collect-data cantools --collect-all ICS_VSBIO DataToChart/blf_gui_app.py
  ```
