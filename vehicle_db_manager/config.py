"""설정 저장(접속 정보, 루트 폴더). 비밀번호는 Windows 자격 증명(keyring)에만 저장한다."""
from __future__ import annotations

import json
import os
from pathlib import Path

APP_NAME = "VehicleDB"
KEYRING_SERVICE = "VehicleDB-PostgreSQL"

DEFAULTS = {
    "host": "localhost",
    "port": 5432,
    "dbname": "vehicle",
    "user": "postgres",
    "remember_password": False,
    "root": r"G:\Cowork\Database\특수차량",
}


def settings_path() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    return Path(base) / APP_NAME / "settings.json"


def load_settings() -> dict:
    data = dict(DEFAULTS)
    try:
        with open(settings_path(), "r", encoding="utf-8") as f:
            data.update(json.load(f))
    except (OSError, ValueError):
        pass
    return data


def save_settings(data: dict) -> None:
    path = settings_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


def _account(user: str, host: str, port) -> str:
    return f"{user}@{host}:{port}"


def get_saved_password(user: str, host: str, port) -> str:
    try:
        import keyring
        return keyring.get_password(KEYRING_SERVICE, _account(user, host, port)) or ""
    except Exception:
        return ""


def save_password(user: str, host: str, port, password: str) -> bool:
    try:
        import keyring
        keyring.set_password(KEYRING_SERVICE, _account(user, host, port), password)
        return True
    except Exception:
        return False


def delete_password(user: str, host: str, port) -> None:
    try:
        import keyring
        keyring.delete_password(KEYRING_SERVICE, _account(user, host, port))
    except Exception:
        pass
