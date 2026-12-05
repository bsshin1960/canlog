"""루트 폴더를 읽어 vehicle2 행으로 만들고, 이름 규칙·중복·불일치를 점검한다.

폴더 규칙:  <루트>\\<그룹 2자리_차량명>\\<id 4자리_차량명_제조사_대상_구분[_DBC]_yymmdd[_차수/설명]>\\<데이터파일(.blf/.csv)>
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional

ID_DIR_RE = re.compile(r"^(\d{4})_([^_]+)_([^_]+)_([^_]+)_([^_]+)(?:_([^_]+))?_(\d{6})(?:_(.+))?$")
GROUP_DIR_RE = re.compile(r"^(\d{2})_(.+)$")
SKIP_DIRS = {
    "__pycache__", "System Volume Information", "$RECYCLE.BIN",
    "DBC", "DBC_C_엑셀", "DBC_G_엑셀", "DBC_ORIGIN", "참조",
}
DATA_EXTS = (".blf", ".csv")

LEVEL_ERROR = "오류"
LEVEL_WARN = "경고"


@dataclass
class Issue:
    code: str
    level: str
    vid: str
    message: str
    path: str = ""


@dataclass
class FolderRecord:
    id: int
    group_dir: str
    차량명: str
    제조사: str
    대상: str
    구분: str
    DBC: Optional[str]
    평가일: Optional[date]
    차수: Optional[str]
    폴더명: str
    파일명: Optional[str]
    파일경로: Optional[str]
    folder_path: str
    files_found: List[str] = field(default_factory=list)
    issues: List[Issue] = field(default_factory=list)

    def to_row(self) -> dict:
        return {
            "id": self.id,
            "차량명": self.차량명,
            "제조사": self.제조사,
            "대상": self.대상,
            "구분": self.구분,
            "DBC": self.DBC,
            "평가일": self.평가일,
            "차수": self.차수,
            "폴더명": self.폴더명,
            "파일명": self.파일명,
            "파일경로": self.파일경로,
        }


@dataclass
class ScanResult:
    root: str
    records: List[FolderRecord]
    general_issues: List[Issue]

    def all_issues(self) -> List[Issue]:
        out = list(self.general_issues)
        for r in self.records:
            out.extend(r.issues)
        return out


def _skip(name: str) -> bool:
    return name.startswith(".") or name in SKIP_DIRS


def _parse_date(text: str) -> tuple[Optional[date], bool]:
    """(날짜, 유효 여부). 260000(끝 4자리 0000)은 미정 날짜로 정상(None, True) 처리한다."""
    if text.endswith("0000"):
        return None, True
    try:
        return date(2000 + int(text[:2]), int(text[2:4]), int(text[4:6])), True
    except ValueError:
        return None, False


def resolve_folder_path(row: dict, root: str = "") -> Optional[Path]:
    """행 정보에서 실제 id 폴더 경로를 찾는다."""
    fpath = row.get("파일경로") or ""
    if fpath:
        p = Path(fpath).parent
        if p.is_dir():
            return p
    folder_name = row.get("폴더명") or ""
    if root and folder_name:
        rootp = Path(root)
        direct = rootp / folder_name
        if direct.is_dir():
            return direct
        if rootp.is_dir():
            for child in rootp.iterdir():
                if child.is_dir():
                    cand = child / folder_name
                    if cand.is_dir():
                        return cand
    return None


def resolve_csv_path(row: dict, root: str = "") -> Optional[Path]:
    """그래프·CSV 미리보기용 CSV 경로를 찾는다. (메인 .csv -> 폴더 내 .csv -> 참조 하위 폴더 .csv)"""
    fpath = row.get("파일경로") or ""
    if fpath:
        p = Path(fpath)
        if p.is_file() and p.suffix.lower() == ".csv":
            return p
    folder = resolve_folder_path(row, root)
    if folder is None:
        return None
    direct_csvs = sorted(f for f in folder.iterdir() if f.is_file() and f.suffix.lower() == ".csv")
    if direct_csvs:
        return direct_csvs[0]
    ref = folder / "참조"
    if ref.is_dir():
        ref_csvs = sorted(f for f in ref.iterdir() if f.is_file() and f.suffix.lower() == ".csv")
        if ref_csvs:
            return ref_csvs[0]
    return None


def scan_root(root) -> ScanResult:
    rootp = Path(root)
    if not rootp.is_dir():
        raise FileNotFoundError(f"루트 폴더를 찾을 수 없음: {root}")
    records: List[FolderRecord] = []
    general: List[Issue] = []

    def handle(folder: Path, group_dir: str) -> None:
        m = ID_DIR_RE.match(folder.name)
        if not m:
            general.append(Issue(
                "RULE", LEVEL_ERROR, "",
                f"폴더 이름이 규칙(id_차량명_제조사_대상_구분[_DBC]_평가일_차수/설명)과 다름: {folder.name}",
                str(folder),
            ))
            return
        vid_str, name, maker, target, kind, dbc_name, ymd, round_str = m.groups()
        vid = int(vid_str)
        d, date_ok = _parse_date(ymd)
        dbc_val = dbc_name.strip() if dbc_name else None
        round_text = round_str.strip() if round_str and round_str.strip() else None
        rec = FolderRecord(
            vid, group_dir, name, maker, target, kind, dbc_val, d, round_text,
            folder.name, None, None, str(folder),
        )
        if not date_ok:
            rec.issues.append(Issue("DATE", LEVEL_ERROR, vid_str, f"날짜 {ymd}가 올바르지 않음", str(folder)))
        if round_text is None:
            rec.issues.append(Issue("ROUND_NONE", LEVEL_WARN, vid_str, "폴더 이름 끝에 _차수(설명)가 없음", str(folder)))

        # 데이터 파일 찾기 (.blf 우선, 없으면 .csv)
        data_files = sorted(
            f for f in folder.iterdir()
            if f.is_file() and f.suffix.lower() in DATA_EXTS
        )
        rec.files_found = [f.name for f in data_files]
        blfs = [f for f in data_files if f.suffix.lower() == ".blf"]
        csvs = [f for f in data_files if f.suffix.lower() == ".csv"]
        preferred = blfs or csvs
        expected_stem = folder.name[5:]
        if preferred:
            exact = [f for f in preferred if f.stem == expected_stem]
            chosen = exact[0] if exact else preferred[0]
            rec.파일명 = chosen.name
            rec.파일경로 = str(chosen)
            if len(preferred) > 1:
                rec.issues.append(Issue(
                    "FILE_MULTI", LEVEL_WARN, vid_str,
                    f"데이터 파일이 {len(preferred)}개 있음: {', '.join(f.name for f in preferred)}",
                    str(folder),
                ))
            elif chosen.stem != expected_stem:
                rec.issues.append(Issue(
                    "FILE_NAME", LEVEL_WARN, vid_str,
                    f"파일 이름이 폴더와 다름: {chosen.name} (기대: {expected_stem}{chosen.suffix})",
                    str(chosen),
                ))
        else:
            rec.파일명 = None
            rec.파일경로 = None
            rec.issues.append(Issue("FILE_NONE", LEVEL_WARN, vid_str, "데이터 파일(.blf/.csv)이 아직 없음", str(folder)))

        # 그룹 폴더와 id 폴더의 일치
        if group_dir:
            g = GROUP_DIR_RE.match(group_dir)
            if g:
                if g.group(1) != vid_str[:2]:
                    rec.issues.append(Issue(
                        "GROUP_ID", LEVEL_WARN, vid_str,
                        f"그룹 번호 {g.group(1)}와 id 앞 두 자리 {vid_str[:2]}가 다름",
                        str(folder),
                    ))
                if g.group(2) != name:
                    rec.issues.append(Issue(
                        "GROUP_NAME", LEVEL_WARN, vid_str,
                        f"그룹 이름 '{g.group(2)}'와 차량명 '{name}'이 다름",
                        str(folder),
                    ))
        records.append(rec)

    for child in sorted(rootp.iterdir(), key=lambda p: p.name):
        if not child.is_dir() or _skip(child.name):
            continue
        if ID_DIR_RE.match(child.name):
            handle(child, "")
            continue
        if not GROUP_DIR_RE.match(child.name):
            general.append(Issue(
                "RULE", LEVEL_WARN, "",
                f"그룹 폴더 이름이 규칙(2자리_이름)과 다름: {child.name}",
                str(child),
            ))
        for sub in sorted(child.iterdir(), key=lambda p: p.name):
            if sub.is_dir() and not _skip(sub.name):
                handle(sub, child.name)

    # id 중복
    seen: Dict[int, List[FolderRecord]] = {}
    for r in records:
        seen.setdefault(r.id, []).append(r)
    for vid, lst in seen.items():
        if len(lst) > 1:
            where = " / ".join(r.folder_path for r in lst)
            for r in lst:
                r.issues.append(Issue(
                    "ID_DUP", LEVEL_ERROR, str(vid),
                    f"id {vid}가 {len(lst)}개 폴더에서 중복됨: {where}",
                    r.folder_path,
                ))
    records.sort(key=lambda r: (r.id, r.folder_path))
    return ScanResult(str(rootp), records, general)


def unique_records(scan: ScanResult) -> List[FolderRecord]:
    """id가 중복된 폴더는 제외한 목록(DB에 넣을 수 있는 것만)."""
    count: Dict[int, int] = {}
    for r in scan.records:
        count[r.id] = count.get(r.id, 0) + 1
    return [r for r in scan.records if count[r.id] == 1]


COMPARE_FIELDS = ("차량명", "제조사", "대상", "구분", "DBC", "평가일", "차수")


def build_issue_map(scan: Optional[ScanResult], db_rows: Optional[List[dict]]):
    """id별 점검 결과와 id가 없는 일반 점검 결과를 돌려준다."""
    by_id: Dict[int, List[Issue]] = {}
    general: List[Issue] = []
    scan_by_id: Dict[int, FolderRecord] = {}
    if scan is not None:
        general.extend(scan.general_issues)
        for r in scan.records:
            by_id.setdefault(r.id, []).extend(r.issues)
            scan_by_id.setdefault(r.id, r)
    if db_rows is not None and scan is not None:
        db_by_id = {row["id"]: row for row in db_rows}
        for vid, rec in scan_by_id.items():
            if vid not in db_by_id:
                by_id.setdefault(vid, []).append(
                    Issue("NOT_IN_DB", LEVEL_WARN, str(vid), "DB에 없음 (DB 동기화로 추가)", rec.folder_path)
                )
        for vid, row in db_by_id.items():
            rec = scan_by_id.get(vid)
            if rec is None:
                by_id.setdefault(vid, []).append(
                    Issue("NO_FOLDER", LEVEL_WARN, str(vid), "폴더를 찾을 수 없음 (DB에만 있음)", row.get("파일경로") or "")
                )
                continue
            if (row.get("파일경로") or "") != (rec.파일경로 or "") or (row.get("폴더명") or "") != rec.폴더명:
                by_id.setdefault(vid, []).append(
                    Issue("PATH_DIFF", LEVEL_WARN, str(vid), "DB의 경로가 실제 폴더와 다름 (DB 동기화로 갱신)", rec.파일경로 or rec.folder_path)
                )
            diffs = []
            rec_row = rec.to_row()
            for col in COMPARE_FIELDS:
                if row.get(col) != rec_row.get(col):
                    diffs.append(f"{col}: DB={row.get(col)} / 폴더={rec_row.get(col)}")
            if diffs:
                by_id.setdefault(vid, []).append(
                    Issue("FIELD_DIFF", LEVEL_WARN, str(vid), "DB 값과 폴더 이름이 다름 - " + "; ".join(diffs), rec.folder_path)
                )
    return by_id, general


def flatten_issues(by_id: Dict[int, List[Issue]], general: List[Issue]) -> List[Issue]:
    out = list(general)
    for vid in sorted(by_id):
        out.extend(by_id[vid])
    return out
