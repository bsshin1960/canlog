"""표에서 값을 고칠 때 필요한 입력 검사와 폴더·데이터 파일 이름 변경."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Optional, Tuple

from .scanner import resolve_folder_path

BAD_CHARS = set('\\/:*?"<>|_')
FS_BAD_CHARS = set('\\/:*?"<>|')


def build_folder_name(
    vid: int,
    name: str,
    maker: str,
    target: str,
    kind: str,
    d: Optional[date],
    round_no: Optional[object],
    dbc: Optional[str] = None,
) -> str:
    ymd = f"{d:%y%m%d}" if d is not None else "260000"
    dbc_part = f"_{dbc}" if dbc else ""
    round_text = "" if round_no is None else str(round_no).strip()
    suffix = f"_{round_text}" if round_text else ""
    return f"{int(vid):04d}_{name}_{maker}_{target}_{kind}{dbc_part}_{ymd}{suffix}"


def validate_field(col: str, text: str) -> Tuple[bool, object, str]:
    """(통과 여부, 정리된 값, 오류 메시지)"""
    text = (text or "").strip()
    if col == "id":
        if not re.fullmatch(r"\d{4}", text):
            return False, None, "id는 숫자 4자리여야 합니다. 예: 1101"
        return True, int(text), ""
    if col == "평가일":
        if not text or text == "260000":
            return True, None, ""
        for fmt in ("%Y-%m-%d", "%y%m%d", "%Y%m%d", "%Y.%m.%d", "%Y/%m/%d"):
            try:
                return True, datetime.strptime(text, fmt).date(), ""
            except ValueError:
                continue
        return False, None, "평가일은 2026-06-24 또는 260624 형식으로 입력하세요. (미정은 빈칸 또는 260000)"
    if col == "차수":
        if not text:
            return True, None, ""
        bad = sorted(set(text) & FS_BAD_CHARS)
        if bad:
            return False, None, f"차수(설명)에는 {' '.join(bad)} 문자를 쓸 수 없습니다. (폴더 이름에 쓸 수 없는 문자)"
        return True, text, ""
    if col == "DBC":
        if not text:
            return True, None, ""
        bad = sorted(set(text) & BAD_CHARS)
        if bad:
            return False, None, f"DBC에는 {' '.join(bad)} 문자를 쓸 수 없습니다. (폴더 이름에 쓰이는 문자)"
        return True, text, ""
    if col in ("차량명", "제조사", "대상", "구분"):
        if not text:
            return False, None, f"{col}은(는) 비워 둘 수 없습니다."
        bad = sorted(set(text) & BAD_CHARS)
        if bad:
            return False, None, f"{col}에는 {' '.join(bad)} 문자를 쓸 수 없습니다. (폴더 이름에 쓰이는 문자)"
        return True, text, ""
    return False, None, f"{col}은(는) 직접 수정할 수 없습니다."


@dataclass
class RenamePlan:
    old_folder: Optional[Path]
    new_folder: Optional[Path]
    old_file: Optional[str]
    new_file: Optional[str]
    folder_exists: bool
    error: str = ""

    @property
    def renames_folder(self) -> bool:
        return self.folder_exists and self.old_folder != self.new_folder

    @property
    def renames_file(self) -> bool:
        return bool(self.folder_exists and self.old_file and self.new_file and self.old_file != self.new_file)

    @property
    def new_file_path(self) -> Optional[str]:
        if self.new_folder is None or not self.new_file:
            return None
        return str(self.new_folder / self.new_file)


def plan_rename(before: dict, after: dict, root: str = "") -> RenamePlan:
    """before/after는 vehicle2 한 행(dict). 폴더가 없으면 DB 값만 바뀐다."""
    old_file = before.get("파일명") or None
    old_folder = resolve_folder_path(before, root)
    exists = bool(old_folder is not None and old_folder.is_dir())
    new_name = build_folder_name(
        after["id"], after["차량명"], after["제조사"],
        after["대상"], after["구분"], after.get("평가일"), after.get("차수"), after.get("DBC"),
    )
    new_file = old_file
    if old_file and old_folder is not None:
        p = Path(old_file)
        if p.stem == old_folder.name[5:]:
            new_file = new_name[5:] + p.suffix
    new_folder = old_folder.with_name(new_name) if old_folder is not None else None
    plan = RenamePlan(old_folder, new_folder, old_file, new_file, exists)
    if exists and new_folder != old_folder and new_folder.exists():
        plan.error = f"같은 이름의 폴더가 이미 있습니다: {new_folder.name}"
    return plan


def apply_rename(plan: RenamePlan) -> None:
    """폴더 이름과 데이터 파일 이름을 바꾼다. 실패하면 이미 바꾼 것을 되돌리고 예외를 올린다."""
    if not plan.folder_exists:
        return
    done_folder = False
    try:
        if plan.old_folder != plan.new_folder:
            plan.old_folder.rename(plan.new_folder)
            done_folder = True
        if plan.renames_file:
            (plan.new_folder / plan.old_file).rename(plan.new_folder / plan.new_file)
    except OSError:
        if done_folder:
            try:
                plan.new_folder.rename(plan.old_folder)
            except OSError:
                pass
        raise


def rollback_rename(plan: RenamePlan) -> None:
    """DB 저장이 실패했을 때 폴더·데이터 파일 이름을 원래대로 돌린다."""
    if not plan.folder_exists:
        return
    try:
        if plan.renames_file:
            (plan.new_folder / plan.new_file).rename(plan.new_folder / plan.old_file)
        if plan.old_folder != plan.new_folder:
            plan.new_folder.rename(plan.old_folder)
    except OSError:
        pass
