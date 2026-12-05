"""PostgreSQL 연결과 vehicle2 표 처리. 모든 변경은 vehicle2_log에 기록한다."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Iterable, List, Optional

try:  # psycopg 3
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # 설치 전에도 화면은 열리도록
    psycopg = None
    dict_row = None

COLUMNS = ["id", "차량명", "제조사", "대상", "구분", "DBC", "평가일", "차수", "폴더명", "파일명", "파일경로"]
EDITABLE = ["id", "차량명", "제조사", "대상", "구분", "DBC", "평가일", "차수"]
DBCOL: dict[str, str] = {"DBC": "dbc"}

CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS vehicle2 (
    id INTEGER PRIMARY KEY,
    차량명 VARCHAR(30),
    제조사 VARCHAR(30),
    대상 VARCHAR(40),
    구분 VARCHAR(30),
    dbc VARCHAR(60),
    평가일 DATE,
    차수 TEXT,
    폴더명 VARCHAR(200),
    파일명 VARCHAR(200),
    파일경로 VARCHAR(400)
)
"""

CREATE_LOG = """
CREATE TABLE IF NOT EXISTS vehicle2_log (
    log_id BIGSERIAL PRIMARY KEY,
    시각 TIMESTAMPTZ NOT NULL DEFAULT now(),
    작업 VARCHAR(10) NOT NULL,
    id INTEGER,
    열 VARCHAR(30),
    이전값 TEXT,
    새값 TEXT,
    행백업 JSONB,
    되돌림 BOOLEAN NOT NULL DEFAULT false
)
"""

SELECT_ALL = (
    'SELECT id, 차량명, 제조사, 대상, 구분, dbc AS "DBC", 평가일, 차수, 폴더명, 파일명, 파일경로 '
    "FROM vehicle2 ORDER BY id"
)

INSERT_ROW = (
    "INSERT INTO vehicle2 (id, 차량명, 제조사, 대상, 구분, dbc, 평가일, 차수, 폴더명, 파일명, 파일경로) "
    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (id) DO NOTHING"
)
LOG_ADD = "INSERT INTO vehicle2_log (작업, id, 행백업) SELECT '추가', id, to_jsonb(v) FROM vehicle2 v WHERE id = %s"

LOG_DELETE = "INSERT INTO vehicle2_log (작업, id, 행백업) SELECT '삭제', id, to_jsonb(v) FROM vehicle2 v WHERE id = %s"
DELETE_ROW = "DELETE FROM vehicle2 WHERE id = %s"

PATH_DISTINCT = "(폴더명, 파일명, 파일경로) IS DISTINCT FROM (%s::text, %s::text, %s::text)"
LOG_PATH = (
    "INSERT INTO vehicle2_log (작업, id, 열, 이전값, 새값) "
    "SELECT '수정', id, '경로', 파일경로, %s::text FROM vehicle2 WHERE id = %s AND " + PATH_DISTINCT
)
UPDATE_PATH = (
    "UPDATE vehicle2 SET 폴더명 = %s, 파일명 = %s, 파일경로 = %s WHERE id = %s AND " + PATH_DISTINCT
)

SELECT_LOG = (
    "SELECT log_id, 시각, 작업, id, 열, 이전값, 새값, 되돌림 FROM vehicle2_log ORDER BY log_id DESC LIMIT %s"
)
SELECT_LOG_ONE = "SELECT log_id, 작업, id, 열, 이전값, 새값, 행백업, 되돌림 FROM vehicle2_log WHERE log_id = %s"
MARK_UNDONE = "UPDATE vehicle2_log SET 되돌림 = true WHERE log_id = %s"
RESTORE_ROW = (
    "INSERT INTO vehicle2 SELECT * FROM jsonb_populate_record(NULL::vehicle2, %s::jsonb) ON CONFLICT (id) DO NOTHING"
)


def log_update_sql(col: str) -> str:
    dbcol = DBCOL.get(col, col)
    return (
        "INSERT INTO vehicle2_log (작업, id, 열, 이전값, 새값) "
        f"SELECT '수정', id, %s::text, {dbcol}::text, %s::text FROM vehicle2 WHERE id = %s"
    )


def update_sql(col: str) -> str:
    dbcol = DBCOL.get(col, col)
    return f"UPDATE vehicle2 SET {dbcol} = %s WHERE id = %s"


@dataclass
class ConnParams:
    host: str = "localhost"
    port: int = 5432
    dbname: str = "vehicle"
    user: str = "postgres"
    password: str = ""


class DbError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 한글 오류."""


class DatabaseMissing(DbError):
    """접속은 되지만 vehicle 데이터베이스가 없음."""


def _require_driver():
    if psycopg is None:
        raise DbError("psycopg가 설치되어 있지 않습니다. install.bat를 먼저 실행하세요.")


def _kwargs(p: ConnParams, dbname: Optional[str] = None) -> dict:
    return dict(host=p.host, port=int(p.port), dbname=dbname or p.dbname, user=p.user,
                password=p.password, connect_timeout=5, client_encoding="UTF8")


def _friendly(exc: Exception, p: ConnParams) -> DbError:
    """영어·한국어 서버 메시지 모두 알아듣는다."""
    text = str(exc).strip()
    low = text.lower()
    state = getattr(exc, "sqlstate", None)
    target = f"(접속 시도: {p.host}:{p.port} / DB: {p.dbname} / 사용자: {p.user})"
    if state == "3D000" or (("database" in low or "데이터베이스" in text) and
                            ("does not exist" in low or "없음" in text or "존재하지" in text or "없습니다" in text)):
        return DatabaseMissing(f"데이터베이스 '{p.dbname}'가 없습니다.")
    if "no password supplied" in low:
        return DbError(f"비밀번호가 입력되지 않았습니다.\nDB 연결 창의 [비밀번호] 칸에 PostgreSQL 비밀번호를 입력하세요.\n\n{target}")
    if state in ("28P01", "28000") or "password" in low or "비밀번호" in text or "인증" in text:
        return DbError(f"사용자 이름 또는 비밀번호가 맞지 않습니다.\n{target}\n\n[서버 상세 오류]\n{text}")
    if any(k in low for k in ("refused", "could not connect", "timeout", "timed out", "could not translate host")) \
            or any(k in text for k in ("거부", "연결할 수 없", "시간 초과", "연결")):
        return DbError(f"서버({p.host}:{p.port})에 연결할 수 없습니다. PostgreSQL이 실행 중인지, 포트가 맞는지 확인하세요.\n\n[서버 상세 오류]\n{text}")
    return DbError(text or exc.__class__.__name__)


def create_database_if_missing(p: ConnParams) -> bool:
    """vehicle 데이터베이스가 없으면 만든다. 만들었으면 True."""
    _require_driver()
    try:
        with psycopg.connect(autocommit=True, **_kwargs(p, "postgres")) as conn:
            exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (p.dbname,)).fetchone()
            if exists:
                return False
            ident = '"' + p.dbname.replace('"', '""') + '"'
            conn.execute(f"CREATE DATABASE {ident} ENCODING 'UTF8' TEMPLATE template0")
            return True
    except Exception as exc:  # noqa: BLE001
        raise _friendly(exc, p) from exc


class Database:
    def __init__(self) -> None:
        self.conn = None
        self.params: Optional[ConnParams] = None

    @property
    def connected(self) -> bool:
        return self.conn is not None and not self.conn.closed

    def connect(self, p: ConnParams) -> None:
        _require_driver()
        self.close()
        try:
            self.conn = psycopg.connect(row_factory=dict_row, **_kwargs(p))
            self.params = p
        except Exception as exc:  # noqa: BLE001
            self.conn = None
            raise _friendly(exc, p) from exc
        self.ensure_schema()

    def close(self) -> None:
        if self.conn is not None:
            try:
                self.conn.close()
            except Exception:  # noqa: BLE001
                pass
        self.conn = None

    def _run(self, fn):
        """한 번의 트랜잭션으로 실행하고, 오류가 나면 되돌린다."""
        if not self.connected:
            raise DbError("DB에 연결되어 있지 않습니다.")
        try:
            result = fn(self.conn)
            self.conn.commit()
            return result
        except Exception as exc:  # noqa: BLE001
            try:
                self.conn.rollback()
            except Exception:  # noqa: BLE001
                pass
            if isinstance(exc, DbError):
                raise
            raise DbError(_pg_message(exc)) from exc

    # ---- 구조 ----
    def ensure_schema(self) -> None:
        def work(c):
            c.execute(CREATE_TABLE)
            c.execute(CREATE_LOG)
            # 기존 테이블 자동 마이그레이션: dbc 컬럼 추가 및 차수(INTEGER -> TEXT) 변환
            c.execute("ALTER TABLE vehicle2 ADD COLUMN IF NOT EXISTS dbc VARCHAR(60)")
            col_info = c.execute(
                "SELECT data_type FROM information_schema.columns "
                "WHERE table_schema = current_schema() AND table_name = 'vehicle2' AND column_name = '차수'"
            ).fetchone()
            if col_info and col_info.get("data_type") != "text":
                c.execute("ALTER TABLE vehicle2 ALTER COLUMN 차수 TYPE TEXT USING 차수::text")
        self._run(work)

    # ---- 조회 ----
    def fetch_rows(self) -> List[dict]:
        return self._run(lambda c: c.execute(SELECT_ALL).fetchall())

    def fetch_log(self, limit: int = 300) -> List[dict]:
        return self._run(lambda c: c.execute(SELECT_LOG, (limit,)).fetchall())

    # ---- 추가 ----
    def add_rows(self, rows: Iterable[dict]):
        """새 id만 추가한다. (추가한 id 목록, 이미 있어 건너뛴 id 목록)"""
        rows = list(rows)

        def work(c):
            added, skipped = [], []
            for r in rows:
                cur = c.execute(
                    INSERT_ROW,
                    (r["id"], r["차량명"], r["제조사"], r["대상"], r["구분"], r.get("DBC"),
                     r["평가일"], r["차수"], r["폴더명"], r["파일명"], r["파일경로"]),
                )
                if cur.rowcount == 1:
                    c.execute(LOG_ADD, (r["id"],))
                    added.append(r["id"])
                else:
                    skipped.append(r["id"])
            return added, skipped
        return self._run(work)

    def sync_paths(self, rows: Iterable[dict]) -> List[int]:
        """이미 있는 행의 폴더명·파일명·파일경로가 실제와 다르면 갱신한다. 갱신한 id 목록."""
        rows = list(rows)

        def work(c):
            changed = []
            for r in rows:
                args = (r["폴더명"], r["파일명"], r["파일경로"])
                cur = c.execute(LOG_PATH, (r["파일경로"], r["id"]) + args)
                if cur.rowcount == 1:
                    c.execute(UPDATE_PATH, args + (r["id"],) + args)
                    changed.append(r["id"])
            return changed
        return self._run(work)

    # ---- 수정·삭제 ----
    def apply_edit(self, vid: int, col: str, value, new_paths: Optional[tuple] = None) -> int:
        """한 칸을 고친다. id를 고치면 새 id를 돌려준다. new_paths=(폴더명, 파일명, 파일경로)이면 함께 갱신."""
        if col not in EDITABLE:
            raise DbError(f"{col}은(는) 수정할 수 없습니다.")

        def work(c):
            new_text = None if value is None else (value.isoformat() if hasattr(value, "isoformat") else str(value))
            c.execute(log_update_sql(col), (col, new_text, vid))
            cur = c.execute(update_sql(col), (value, vid))
            if cur.rowcount != 1:
                raise DbError(f"id {vid} 행을 찾을 수 없습니다.")
            new_id = int(value) if col == "id" else vid
            if new_paths:
                args = tuple(new_paths)
                c.execute(LOG_PATH, (args[2], new_id) + args)
                c.execute(UPDATE_PATH, args + (new_id,) + args)
            return new_id
        return self._run(work)

    def delete_row(self, vid: int) -> None:
        def work(c):
            c.execute(LOG_DELETE, (vid,))
            cur = c.execute(DELETE_ROW, (vid,))
            if cur.rowcount != 1:
                raise DbError(f"id {vid} 행을 찾을 수 없습니다.")
        self._run(work)

    # ---- 되돌리기 ----
    def get_log(self, log_id: int) -> dict:
        row = self._run(lambda c: c.execute(SELECT_LOG_ONE, (log_id,)).fetchone())
        if row is None:
            raise DbError("이력을 찾을 수 없습니다.")
        return row

    def mark_undone(self, log_id: int) -> None:
        self._run(lambda c: c.execute(MARK_UNDONE, (log_id,)))

    def undo_delete(self, log_id: int) -> int:
        """삭제 이력의 행을 다시 넣는다. 복구한 id."""
        def work(c):
            row = c.execute(SELECT_LOG_ONE, (log_id,)).fetchone()
            if row is None or row["작업"] != "삭제" or not row["행백업"]:
                raise DbError("복구할 수 있는 삭제 이력이 아닙니다.")
            backup = row["행백업"]
            cur = c.execute(RESTORE_ROW, (json.dumps(backup, ensure_ascii=False),))
            if cur.rowcount != 1:
                raise DbError(f"같은 id({row['id']})가 이미 있어 복구할 수 없습니다.")
            c.execute(MARK_UNDONE, (log_id,))
            c.execute("INSERT INTO vehicle2_log (작업, id, 되돌림) VALUES ('복구', %s, true)", (row["id"],))
            return row["id"]
        return self._run(work)

    def undo_add(self, log_id: int) -> int:
        """추가 이력의 행을 DB에서 지운다. 지운 id."""
        def work(c):
            row = c.execute(SELECT_LOG_ONE, (log_id,)).fetchone()
            if row is None or row["작업"] != "추가":
                raise DbError("취소할 수 있는 추가 이력이 아닙니다.")
            c.execute(LOG_DELETE, (row["id"],))
            cur = c.execute(DELETE_ROW, (row["id"],))
            if cur.rowcount != 1:
                raise DbError(f"id {row['id']} 행이 이미 없습니다.")
            c.execute(MARK_UNDONE, (log_id,))
            return row["id"]
        return self._run(work)


def _pg_message(exc: Exception) -> str:
    text = str(exc).strip()
    low = text.lower()
    if "duplicate key" in low or "unique" in low:
        return "같은 id가 이미 있습니다."
    return text or exc.__class__.__name__
