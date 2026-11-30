# 차량 DB 관리자 & BLF2CSV 분석기 (`canlog`)

특수차량 CAN 측정 데이터 폴더(`.blf` / `.csv`)와 PostgreSQL(`vehicle2`) 데이터베이스를 함께 관리하고, BLF → CSV 변환 및 엑셀 차트·통계 요약·연료비/CO₂ 분석을 수행하는 Windows 데스크톱 프로그램입니다.

## 구성

- `vehicle_db_manager/`: 차량 DB 관리자 메인 프로그램 (PySide6 + PostgreSQL)
- `blf2csv/blf_gui_app.py`: BLF → CSV 변환 및 선택 시그널 엑셀 차트·통계 요약·연료비/CO₂ 분석기 (PyQt6 + python-can + cantools)
- `install.bat` / `run.bat` / `run_debug.bat`: Python 환경 패키지 설치 및 실행 스크립트
- `build_exe.bat` / `VehicleDB.spec` / `run_app.py`: PyInstaller 실행 파일 빌드 설정
- `차량DB관리자_사용_설명서.pdf`: 사용 설명서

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
   - 차량 DB 관리자: `run.bat` (또는 `python -m vehicle_db_manager`)
   - BLF2CSV 단독 실행: `python blf2csv/blf_gui_app.py` (차량 DB 관리자 상단 메뉴 `[변환 → BLF2CSV]`에서도 실행 가능)

## EXE 실행 파일 빌드 (선택)

- **차량 DB 관리자 (`dist/VehicleDB2/VehicleDB2.exe`)**:
  ```bash
  py -m pip install pyinstaller
  py -m PyInstaller --noconfirm --clean VehicleDB.spec
  ```
- **BLF2CSV 분석기 (`blf2csv/BLF2CSV_Analyzer.exe`)**:
  ```bash
  cd blf2csv
  py -m PyInstaller --noconfirm --clean --onefile --windowed --name BLF2CSV_Analyzer --exclude-module PySide6 --exclude-module shiboken6 --collect-submodules can.interfaces --collect-data cantools --collect-all ICS_VSBIO blf_gui_app.py
  ```
