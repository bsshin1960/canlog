"""실행: python -m vehicle_db_manager  (또는 run.bat)"""
import os
import sys
import traceback
from datetime import datetime
from pathlib import Path


def _report_fatal_error(exc: BaseException) -> None:
    tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    log_dir = Path(os.environ.get("APPDATA") or (Path.home() / ".config")) / "VehicleDB"
    log_path = log_dir / "crash.log"
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"\n=== {datetime.now():%Y-%m-%d %H:%M:%S} ===\n{tb}\n")
    except OSError:
        log_path = None

    if sys.stderr is not None:
        sys.stderr.write(tb)
        return

    if sys.platform == "win32":
        try:
            import ctypes

            msg = f"프로그램을 시작하는 중 오류가 발생했습니다.\n\n{type(exc).__name__}: {exc}"
            if log_path is not None:
                msg += f"\n\n상세 로그: {log_path}"
            msg += "\n(run_debug.bat 로 실행하면 콘솔에서 오류를 확인할 수 있습니다.)"
            ctypes.windll.user32.MessageBoxW(None, msg, "차량 DB 관리자 - 실행 오류", 0x10)
        except Exception:
            pass


def main() -> int:
    os.environ.setdefault("QT_API", "pyside6")
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication

    from vehicle_db_manager import APP_TITLE, theme
    from vehicle_db_manager.ui_main import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName(APP_TITLE)
    app.setFont(QFont("Malgun Gothic", 10))
    theme.apply_theme(app)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:
        _report_fatal_error(exc)
        sys.exit(1)
