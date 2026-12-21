"""SQLite(WAL) 기반 수집 회차 이력·누적 사용처 마스터·지오코딩 실패 추적 저장소."""

from __future__ import annotations

import copy
import csv
import io
import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterable, Iterator, Optional

from pipeline.builder import KST
from pipeline.categories import CATEGORY_BY_CODE
from pipeline.geocoder import (
    FAIL_REASON_LABELS,
    FAIL_REASON_NO_RESULT,
    FAIL_REASON_NOOP_GEOCODER,
    FAIL_REASON_ONLINE_URL,
    FAIL_REASON_TRANSIENT_ERROR,
    GeocodeFailureRecord,
    GeocodeResult,
    GeocodeStats,
)
from pipeline.normalizer import NormalizedStore

SCHEMA_TABLES_SQL = """
CREATE TABLE IF NOT EXISTS sync_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    mode TEXT NOT NULL,
    trigger_source TEXT NOT NULL DEFAULT 'scheduler',
    status TEXT NOT NULL,
    version TEXT,
    total_count INTEGER NOT NULL DEFAULT 0,
    added_count INTEGER NOT NULL DEFAULT 0,
    updated_count INTEGER NOT NULL DEFAULT 0,
    removed_count INTEGER NOT NULL DEFAULT 0,
    geocoded_count INTEGER NOT NULL DEFAULT 0,
    ungeocoded_count INTEGER NOT NULL DEFAULT 0,
    geocode_cache_hits INTEGER NOT NULL DEFAULT 0,
    geocode_api_calls INTEGER NOT NULL DEFAULT 0,
    geocode_failed_count INTEGER NOT NULL DEFAULT 0,
    geocode_fail_rate REAL NOT NULL DEFAULT 0.0,
    elapsed_seconds REAL NOT NULL DEFAULT 0.0,
    error_type TEXT,
    error_message TEXT,
    failure_ref_run_id INTEGER,
    failures_pruned INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS stores_master (
    id TEXT PRIMARY KEY,
    source_seq_no INTEGER NOT NULL DEFAULT 0,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    raw_category TEXT NOT NULL DEFAULT '',
    sigungu TEXT NOT NULL,
    address TEXT NOT NULL DEFAULT '',
    phone TEXT,
    latitude REAL,
    longitude REAL,
    status TEXT NOT NULL DEFAULT 'active',
    geocode_status TEXT NOT NULL DEFAULT 'failed',
    geocode_stage TEXT,
    geocode_matched_query TEXT,
    geocode_fail_reason_code TEXT,
    geocode_fail_reason_detail TEXT,
    first_seen_at TEXT NOT NULL,
    first_seen_run_id INTEGER,
    last_updated_at TEXT,
    last_updated_run_id INTEGER,
    deleted_at TEXT,
    deleted_run_id INTEGER,
    last_seen_at TEXT NOT NULL,
    last_seen_run_id INTEGER
);

CREATE TABLE IF NOT EXISTS sync_run_changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    store_id TEXT NOT NULL,
    change_type TEXT NOT NULL,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    raw_category TEXT NOT NULL DEFAULT '',
    sigungu TEXT NOT NULL,
    address TEXT NOT NULL DEFAULT '',
    phone TEXT,
    latitude REAL,
    longitude REAL,
    geocode_status TEXT NOT NULL DEFAULT 'failed',
    geocode_stage TEXT,
    geocode_fail_reason_code TEXT,
    geocode_fail_reason_detail TEXT,
    FOREIGN KEY (run_id) REFERENCES sync_runs(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS geocode_failures (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    store_id TEXT NOT NULL,
    source_seq_no INTEGER NOT NULL DEFAULT 0,
    sigungu TEXT NOT NULL,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    address TEXT NOT NULL DEFAULT '',
    reason_code TEXT NOT NULL,
    reason_detail TEXT NOT NULL DEFAULT '',
    attempted_queries TEXT NOT NULL DEFAULT '[]',
    occurred_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES sync_runs(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS manual_coordinates (
    store_id TEXT PRIMARY KEY,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    memo TEXT NOT NULL DEFAULT '',
    updated_by TEXT NOT NULL DEFAULT 'admin',
    updated_at TEXT NOT NULL
);
"""

SCHEMA_INDEXES_SQL = """
CREATE INDEX IF NOT EXISTS idx_sync_runs_status_id ON sync_runs(status, id DESC);
CREATE INDEX IF NOT EXISTS idx_sync_runs_failure_ref
    ON sync_runs(failure_ref_run_id) WHERE failure_ref_run_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_stores_master_status_geo ON stores_master(status, geocode_status);
CREATE INDEX IF NOT EXISTS idx_stores_master_list_order
    ON stores_master(status ASC, COALESCE(deleted_at, last_updated_at, first_seen_at) DESC, sigungu ASC, name ASC);
CREATE INDEX IF NOT EXISTS idx_stores_master_sigungu ON stores_master(sigungu);
CREATE INDEX IF NOT EXISTS idx_stores_master_category ON stores_master(category);
CREATE INDEX IF NOT EXISTS idx_stores_master_geocode_status ON stores_master(geocode_status);
CREATE INDEX IF NOT EXISTS idx_run_changes_run_type ON sync_run_changes(run_id, change_type);
CREATE INDEX IF NOT EXISTS idx_run_changes_store ON sync_run_changes(store_id, run_id DESC);
CREATE INDEX IF NOT EXISTS idx_geo_fail_run_reason ON geocode_failures(run_id, reason_code);
CREATE INDEX IF NOT EXISTS idx_geo_fail_store ON geocode_failures(store_id, run_id DESC);
"""

SCHEMA_SQL = f"{SCHEMA_TABLES_SQL}\n{SCHEMA_INDEXES_SQL}"


def _now_kst_iso(now: Optional[datetime] = None) -> str:
    dt = (now or datetime.now(KST)).astimezone(KST)
    return dt.isoformat(timespec="seconds")


def _classify_geocode_status(
    store: NormalizedStore,
    geo_result: Optional[GeocodeResult],
) -> str:
    if store.latitude is not None and store.longitude is not None:
        return "geocoded"
    if geo_result is not None:
        if geo_result.fail_reason_code == FAIL_REASON_ONLINE_URL or geo_result.stage == "online_url":
            return "online_url"
        if geo_result.fail_reason_code == FAIL_REASON_TRANSIENT_ERROR or geo_result.stage == "transient_error":
            return "transient_error"
        if geo_result.fail_reason_code == FAIL_REASON_NOOP_GEOCODER or geo_result.stage == "noop":
            return "noop"
    return "failed"


def _category_display_name(code: str) -> str:
    cat = CATEGORY_BY_CODE.get(code)
    return cat.display_name if cat else code


def _escape_like(value: str) -> str:
    """SQLite LIKE 패턴에서 %, _, \\ 문자를 리터럴로 이스케이프한다."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _sanitize_csv_cell(value: object) -> object:
    """Excel/스프레드시트 수식 인젝션 방지를 위해 위험 접두사 문자열 앞에 ' 를 붙인다."""
    if isinstance(value, str) and value and value[0] in _CSV_FORMULA_PREFIXES:
        return "'" + value
    return value


_GEOCODE_FAILURES_CSV_HEADER = [
    "runId",
    "storeId",
    "sourceSeqNo",
    "sigungu",
    "name",
    "category",
    "address",
    "reasonCode",
    "reasonLabel",
    "reasonDetail",
    "attemptedQueries",
    "occurredAt",
]


def _encode_geocode_failures_csv_header() -> bytes:
    buf = io.StringIO()
    buf.write("\ufeff")
    csv.writer(buf).writerow(_GEOCODE_FAILURES_CSV_HEADER)
    return buf.getvalue().encode("utf-8")


class _GeocodeFailuresCsvStream(Iterator[bytes]):
    """단일 WAL 읽기 스냅샷을 유지하며 미시작·중단 시에도 커넥션 누수를 차단하는 CSV 청크 이터레이터."""

    def __init__(
        self,
        *,
        conn: Optional[sqlite3.Connection],
        cursor: Optional[sqlite3.Cursor],
        target_run_id: Optional[int],
        chunk_rows: int,
    ) -> None:
        self._conn = conn
        self._cursor = cursor
        self._target_run_id = target_run_id
        self._chunk_rows = chunk_rows
        self._header_sent = False
        self._closed = False

    def __iter__(self) -> "_GeocodeFailuresCsvStream":
        return self

    def __next__(self) -> bytes:
        if self._closed:
            raise StopIteration
        if not self._header_sent:
            self._header_sent = True
            if self._cursor is None:
                self.close()
            return _encode_geocode_failures_csv_header()

        if self._cursor is None:
            self.close()
            raise StopIteration

        try:
            rows = self._cursor.fetchmany(self._chunk_rows)
            if not rows:
                self.close()
                raise StopIteration

            chunk_buf = io.StringIO()
            chunk_writer = csv.writer(chunk_buf)
            for r in rows:
                try:
                    attempted = json.loads(r["attempted_queries"] or "[]")
                except json.JSONDecodeError:
                    attempted = []
                rcode = r["reason_code"]
                chunk_writer.writerow(
                    [
                        self._target_run_id,
                        _sanitize_csv_cell(r["store_id"]),
                        r["source_seq_no"],
                        _sanitize_csv_cell(r["sigungu"]),
                        _sanitize_csv_cell(r["name"]),
                        _sanitize_csv_cell(_category_display_name(r["category"])),
                        _sanitize_csv_cell(r["address"]),
                        _sanitize_csv_cell(rcode),
                        _sanitize_csv_cell(FAIL_REASON_LABELS.get(rcode, rcode)),
                        _sanitize_csv_cell(r["reason_detail"]),
                        _sanitize_csv_cell(" | ".join(str(x) for x in attempted)),
                        r["occurred_at"],
                    ]
                )
            return chunk_buf.getvalue().encode("utf-8")
        except StopIteration:
            raise
        except Exception:
            self.close()
            raise

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        cur, self._cursor = self._cursor, None
        conn, self._conn = self._conn, None
        if cur is not None:
            try:
                cur.close()
            except Exception:
                pass
        if conn is not None:
            try:
                if conn.in_transaction:
                    conn.execute("COMMIT")
            except Exception:
                pass
            try:
                conn.close()
            except Exception:
                pass

    def __enter__(self) -> "_GeocodeFailuresCsvStream":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def __del__(self) -> None:
        self.close()


_STORES_CSV_HEADER = [
    "id",
    "sourceSeqNo",
    "name",
    "category",
    "categoryName",
    "rawCategory",
    "sigungu",
    "address",
    "phone",
    "latitude",
    "longitude",
    "status",
    "geocodeStatus",
    "geocodeStage",
    "firstSeenAt",
    "lastUpdatedAt",
    "deletedAt",
    "lastSeenAt",
]


def _encode_stores_csv_header() -> bytes:
    buf = io.StringIO()
    buf.write("\ufeff")
    csv.writer(buf).writerow(_STORES_CSV_HEADER)
    return buf.getvalue().encode("utf-8")


class _StoresCsvStream(Iterator[bytes]):
    """단일 WAL 읽기 스냅샷을 유지하며 전체 사용처 목록을 CSV 청크 단위로 스트리밍한다."""

    def __init__(
        self,
        *,
        conn: Optional[sqlite3.Connection],
        cursor: Optional[sqlite3.Cursor],
        active_last_seen: Optional[tuple[str, int]],
        chunk_rows: int,
    ) -> None:
        self._conn = conn
        self._cursor = cursor
        self._active_last_seen = active_last_seen
        self._chunk_rows = chunk_rows
        self._header_sent = False
        self._closed = False

    def __iter__(self) -> "_StoresCsvStream":
        return self

    def __next__(self) -> bytes:
        if self._closed:
            raise StopIteration
        if not self._header_sent:
            self._header_sent = True
            if self._cursor is None:
                self.close()
            return _encode_stores_csv_header()

        if self._cursor is None:
            self.close()
            raise StopIteration

        try:
            rows = self._cursor.fetchmany(self._chunk_rows)
            if not rows:
                self.close()
                raise StopIteration

            chunk_buf = io.StringIO()
            chunk_writer = csv.writer(chunk_buf)
            for r in rows:
                last_seen_at = r["last_seen_at"]
                last_seen_run_id = r["last_seen_run_id"]
                if r["status"] == "active" and self._active_last_seen is not None:
                    latest_at, latest_run_id = self._active_last_seen
                    if last_seen_run_id is None or latest_run_id >= int(last_seen_run_id):
                        last_seen_at = latest_at
                chunk_writer.writerow(
                    [
                        _sanitize_csv_cell(r["id"]),
                        r["source_seq_no"],
                        _sanitize_csv_cell(r["name"]),
                        _sanitize_csv_cell(r["category"]),
                        _sanitize_csv_cell(_category_display_name(r["category"])),
                        _sanitize_csv_cell(r["raw_category"]),
                        _sanitize_csv_cell(r["sigungu"]),
                        _sanitize_csv_cell(r["address"]),
                        _sanitize_csv_cell(r["phone"] or ""),
                        "" if r["latitude"] is None else r["latitude"],
                        "" if r["longitude"] is None else r["longitude"],
                        _sanitize_csv_cell(r["status"]),
                        _sanitize_csv_cell(r["geocode_status"]),
                        _sanitize_csv_cell(r["geocode_stage"] or ""),
                        r["first_seen_at"] or "",
                        r["last_updated_at"] or "",
                        r["deleted_at"] or "",
                        last_seen_at or "",
                    ]
                )
            return chunk_buf.getvalue().encode("utf-8")
        except StopIteration:
            raise
        except Exception:
            self.close()
            raise

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        cur, self._cursor = self._cursor, None
        conn, self._conn = self._conn, None
        if cur is not None:
            try:
                cur.close()
            except Exception:
                pass
        if conn is not None:
            try:
                if conn.in_transaction:
                    conn.execute("COMMIT")
            except Exception:
                pass
            try:
                conn.close()
            except Exception:
                pass

    def __enter__(self) -> "_StoresCsvStream":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def __del__(self) -> None:
        self.close()


class HistoryStore:
    """수집 회차, 누적 사용처 마스터(삭제 포함), 지오코딩 실패 이력을 관리하는 SQLite 저장소."""

    def __init__(
        self,
        db_path: Path,
        *,
        max_history_runs: int = 200,
        max_failure_runs: int = 30,
    ) -> None:
        self.db_path = db_path
        self.max_history_runs = max(0, int(max_history_runs))
        self.max_failure_runs = max(0, int(max_failure_runs))
        self._write_lock = threading.Lock()
        self._overview_cache_lock = threading.Lock()
        self._overview_cache: Optional[dict] = None
        self._overview_cache_sig: Optional[tuple] = None
        self._overview_cache_gen: int = 0
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _compute_db_signature(self) -> tuple:
        """외부 프로세스(CLI 등)의 SQLite 변경까지 감지하기 위한 본체/WAL 파일 시그니처."""
        parts: list[tuple[int, int]] = []
        for target in (self.db_path, self.db_path.with_name(f"{self.db_path.name}-wal")):
            try:
                st = target.stat()
                parts.append((st.st_mtime_ns, st.st_size))
            except OSError:
                parts.append((0, 0))
        return tuple(parts)

    def _invalidate_overview_cache(self) -> None:
        with self._overview_cache_lock:
            self._overview_cache_gen += 1
            self._overview_cache = None
            self._overview_cache_sig = None

    def _connect(self, *, autocommit: bool = False) -> sqlite3.Connection:
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=30.0,
            isolation_level=None if autocommit else "",
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA journal_size_limit=67108864")
        return conn

    @contextmanager
    def _write_transaction(self, conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
        """멀티프로세스(서버/CLI) 동시 접근 시 read->write 업그레이드 SQLITE_BUSY를 막기 위해 BEGIN IMMEDIATE를 명시한다."""
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        else:
            if conn.in_transaction:
                conn.execute("COMMIT")

    @contextmanager
    def _read_transaction(self, conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
        """다중 SELECT 조회가 동일한 WAL 스냅샷에서 실행되도록 읽기 트랜잭션을 연다."""
        conn.execute("BEGIN DEFERRED")
        try:
            yield conn
        finally:
            if conn.in_transaction:
                conn.execute("COMMIT")

    def _init_schema(self) -> None:
        with self._write_lock:
            conn = self._connect()
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                # 1. 테이블 생성 -> 2. 구버전 컬럼 무중단 마이그레이션 -> 3. 인덱스 생성(신규 컬럼 참조 인덱스 안전 보장)
                conn.executescript(SCHEMA_TABLES_SQL)
                with conn:
                    run_cols = {
                        row["name"]
                        for row in conn.execute("PRAGMA table_info(sync_runs)").fetchall()
                    }
                    if "failure_ref_run_id" not in run_cols:
                        conn.execute("ALTER TABLE sync_runs ADD COLUMN failure_ref_run_id INTEGER")
                    if "failures_pruned" not in run_cols:
                        conn.execute(
                            "ALTER TABLE sync_runs ADD COLUMN failures_pruned INTEGER NOT NULL DEFAULT 0"
                        )
                conn.executescript(SCHEMA_INDEXES_SQL)
                with conn:
                    # 중복/미사용 인덱스 정리 (쓰기 비용 절감)
                    conn.execute("DROP INDEX IF EXISTS idx_stores_master_status")
                    conn.execute("DROP INDEX IF EXISTS idx_stores_master_name")
                    conn.execute("DROP INDEX IF EXISTS idx_sync_runs_started")
            finally:
                conn.close()

    @staticmethod
    def _failure_records_signature(
        records: Iterable[tuple[str, str, str, str]],
    ) -> list[tuple[str, str, str, str]]:
        """실패 목록 동일성 비교용 정렬 지문(store_id, reason_code, reason_detail, attempted_queries)."""
        return sorted(records)

    @staticmethod
    def _resolve_effective_geo_meta(
        store: NormalizedStore,
        geo: Optional[GeocodeResult],
        prev: Optional[dict],
    ) -> tuple[str, Optional[str], Optional[str], Optional[str], Optional[str]]:
        """매장의 유효 지오코딩 메타데이터를 계산한다.

        캐시 초기화 등으로 기존 번들 좌표를 재활용(stage='reused', matched_query=None)하는 경우
        기존 DB에 보존된 지오코딩 단계·매칭 쿼리를 덮어쓰지 않고 유지한다.
        """
        geo_status = _classify_geocode_status(store, geo)
        geo_stage = geo.stage if geo else None
        geo_matched = geo.matched_query if geo else None
        geo_fail_code = geo.fail_reason_code if geo else None
        geo_fail_detail = geo.fail_reason_detail if geo else None

        if (
            prev is not None
            and geo_status == "geocoded"
            and prev.get("geocode_status") == "geocoded"
            and (geo_stage in (None, "reused"))
            and geo_matched is None
        ):
            if prev.get("geocode_stage") and prev.get("geocode_stage") != "reused":
                geo_stage = prev["geocode_stage"]
            if prev.get("geocode_matched_query"):
                geo_matched = prev["geocode_matched_query"]

        if (
            prev is not None
            and geo_status == "geocoded"
            and geo_stage == "manual"
            and prev.get("geocode_stage") == "manual"
            and prev.get("geocode_matched_query")
            and (not geo_matched or geo_matched == "수동 지정")
        ):
            geo_matched = prev["geocode_matched_query"]

        return geo_status, geo_stage, geo_matched, geo_fail_code, geo_fail_detail

    def _prune_old_data_locked(self, conn: sqlite3.Connection) -> None:
        """장기 운영 시 DB 무한 팽창을 막기 위해 오래된 실패 상세 및 수집 회차를 정리한다.

        no_change 회차가 이전 회차의 geocode_failures를 failure_ref_run_id로 참조하는 경우,
        참조 원본 회차가 삭제될 때 유효한 최신 참조 회차로 소유권을 안전하게 이전한다.
        서브쿼리 기반 조건을 사용해 보존 개수 설정이 커져도 SQLite 바인딩 파라미터 한도에 걸리지 않는다.
        """
        if self.max_failure_runs > 0:
            conn.execute(
                """
                UPDATE sync_runs
                   SET failure_ref_run_id = NULL,
                       failures_pruned = 1
                 WHERE status IN ('success', 'no_change')
                   AND id NOT IN (
                       SELECT id
                         FROM sync_runs
                        WHERE status IN ('success', 'no_change')
                        ORDER BY id DESC
                        LIMIT ?
                   )
                """,
                (self.max_failure_runs,),
            )

        # max_history_runs 정리로 삭제 예정인 sync_runs를 아직 유효한 회차가 참조 중이면 소유권 이전
        if self.max_history_runs > 0:
            dying_ids = [
                int(row["id"])
                for row in conn.execute(
                    """
                    SELECT id
                      FROM sync_runs
                     WHERE id NOT IN (
                         SELECT id
                           FROM sync_runs
                          ORDER BY id DESC
                          LIMIT ?
                     )
                    """,
                    (self.max_history_runs,),
                ).fetchall()
            ]
            for dying_id in dying_ids:
                survivor_rows = conn.execute(
                    """
                    SELECT id
                      FROM sync_runs
                     WHERE failure_ref_run_id = ?
                       AND failures_pruned = 0
                       AND id IN (
                           SELECT id
                             FROM sync_runs
                            ORDER BY id DESC
                            LIMIT ?
                       )
                     ORDER BY id ASC
                    """,
                    (dying_id, self.max_history_runs),
                ).fetchall()
                survivor_refs = [int(r["id"]) for r in survivor_rows]
                if survivor_refs:
                    new_owner = survivor_refs[0]
                    conn.execute(
                        "UPDATE geocode_failures SET run_id = ? WHERE run_id = ?",
                        (new_owner, dying_id),
                    )
                    conn.execute(
                        "UPDATE sync_runs SET failure_ref_run_id = NULL WHERE id = ?",
                        (new_owner,),
                    )
                    if len(survivor_refs) > 1:
                        conn.execute(
                            """
                            UPDATE sync_runs
                               SET failure_ref_run_id = ?
                             WHERE failure_ref_run_id = ?
                               AND failures_pruned = 0
                               AND id != ?
                               AND id IN (
                                   SELECT id
                                     FROM sync_runs
                                    ORDER BY id DESC
                                    LIMIT ?
                               )
                            """,
                            (new_owner, dying_id, new_owner, self.max_history_runs),
                        )

        if self.max_failure_runs > 0:
            conn.execute(
                """
                DELETE FROM geocode_failures
                 WHERE run_id NOT IN (
                     SELECT id
                       FROM sync_runs
                      WHERE status IN ('success', 'no_change')
                      ORDER BY id DESC
                      LIMIT ?
                 )
                   AND run_id NOT IN (
                     SELECT DISTINCT failure_ref_run_id
                       FROM sync_runs
                      WHERE failure_ref_run_id IS NOT NULL
                        AND failures_pruned = 0
                 )
                """,
                (self.max_failure_runs,),
            )

        if self.max_history_runs > 0:
            conn.execute(
                """
                DELETE FROM sync_runs
                 WHERE id NOT IN (
                     SELECT id
                       FROM sync_runs
                      ORDER BY id DESC
                      LIMIT ?
                 )
                """,
                (self.max_history_runs,),
            )

    def mark_interrupted_runs(
        self,
        now: Optional[datetime] = None,
        *,
        min_age_seconds: Optional[float] = None,
        reason: Optional[str] = None,
    ) -> int:
        """비정상 종료로 running 상태에 남은 이전 회차를 failed로 정리한다.

        min_age_seconds가 지정되면 시작 후 해당 초 이상 경과한 고아 running 회차만 선별 정리한다.
        """
        current_dt = (now or datetime.now(KST)).astimezone(KST)
        ts = _now_kst_iso(current_dt)
        error_msg = reason or "서버 재시작으로 이전 수집 작업이 중단되었습니다."
        with self._write_lock:
            conn = self._connect(autocommit=True)
            try:
                with self._write_transaction(conn):
                    if min_age_seconds is None:
                        cur = conn.execute(
                            """
                            UPDATE sync_runs
                               SET status = 'failed',
                                   finished_at = ?,
                                   error_type = 'InterruptedError',
                                   error_message = ?
                             WHERE status = 'running'
                            """,
                            (ts, error_msg),
                        )
                        return cur.rowcount

                    cutoff = current_dt - timedelta(seconds=max(0.0, float(min_age_seconds)))
                    rows = conn.execute(
                        "SELECT id, started_at FROM sync_runs WHERE status = 'running'"
                    ).fetchall()
                    stale_ids: list[int] = []
                    for row in rows:
                        raw_started = row["started_at"]
                        try:
                            started_dt = datetime.fromisoformat(str(raw_started))
                            if started_dt.tzinfo is None:
                                started_dt = started_dt.replace(tzinfo=KST)
                            started_dt = started_dt.astimezone(KST)
                        except (TypeError, ValueError):
                            stale_ids.append(int(row["id"]))
                            continue
                        if started_dt <= cutoff:
                            stale_ids.append(int(row["id"]))

                    if not stale_ids:
                        return 0
                    placeholders = ",".join("?" for _ in stale_ids)
                    cur = conn.execute(
                        f"""
                        UPDATE sync_runs
                           SET status = 'failed',
                               finished_at = ?,
                               error_type = 'InterruptedError',
                               error_message = ?
                         WHERE status = 'running'
                           AND id IN ({placeholders})
                        """,
                        [ts, error_msg, *stale_ids],
                    )
                    return cur.rowcount
            finally:
                conn.close()
                self._invalidate_overview_cache()

    def start_run(
        self,
        *,
        mode: str,
        trigger_source: str = "scheduler",
        started_at: Optional[datetime] = None,
    ) -> int:
        ts = _now_kst_iso(started_at)
        with self._write_lock:
            conn = self._connect(autocommit=True)
            try:
                with self._write_transaction(conn):
                    cur = conn.execute(
                        """
                        INSERT INTO sync_runs (started_at, mode, trigger_source, status)
                        VALUES (?, ?, ?, 'running')
                        """,
                        (ts, mode, trigger_source),
                    )
                    return int(cur.lastrowid)
            finally:
                conn.close()
                self._invalidate_overview_cache()

    def complete_run(
        self,
        run_id: int,
        *,
        changed: bool,
        version: str,
        total_count: int,
        added_count: int,
        updated_count: int,
        removed_count: int,
        geocoded_count: int,
        ungeocoded_count: int,
        elapsed_seconds: float,
        geocode_stats: GeocodeStats,
        merged_stores: list[NormalizedStore],
        added_ids: set[str],
        updated_ids: set[str],
        removed_stores: list[NormalizedStore],
        finished_at: Optional[datetime] = None,
    ) -> None:
        ts = _now_kst_iso(finished_at)
        run_status = "success" if changed else "no_change"
        store_results = geocode_stats.store_results or {}

        with self._write_lock:
            conn = self._connect(autocommit=True)
            try:
                with self._write_transaction(conn):
                    conn.execute(
                        """
                        UPDATE sync_runs
                           SET finished_at = ?,
                               status = ?,
                               version = ?,
                               total_count = ?,
                               added_count = ?,
                               updated_count = ?,
                               removed_count = ?,
                               geocoded_count = ?,
                               ungeocoded_count = ?,
                               geocode_cache_hits = ?,
                               geocode_api_calls = ?,
                               geocode_failed_count = ?,
                               geocode_fail_rate = ?,
                               elapsed_seconds = ?,
                               error_type = NULL,
                               error_message = NULL
                         WHERE id = ?
                        """,
                        (
                            ts,
                            run_status,
                            version,
                            total_count,
                            added_count,
                            updated_count,
                            removed_count,
                            geocoded_count,
                            ungeocoded_count,
                            geocode_stats.cache_hits,
                            geocode_stats.api_calls,
                            geocode_stats.failed,
                            round(geocode_stats.fail_rate, 6),
                            round(elapsed_seconds, 2),
                            run_id,
                        ),
                    )

                    # 기존 마스터 상태 조회 (재등장 복구, 최초 추가일, 내용 변동, 지오코딩 메타 보존)
                    existing_rows = {
                        row["id"]: dict(row)
                        for row in conn.execute(
                            """
                            SELECT id, status,
                                   name, category, raw_category, sigungu, address, phone,
                                   latitude, longitude,
                                   geocode_status, geocode_stage, geocode_matched_query,
                                   geocode_fail_reason_code, geocode_fail_reason_detail,
                                   first_seen_at, first_seen_run_id,
                                   last_updated_at, last_updated_run_id
                              FROM stores_master
                            """
                        ).fetchall()
                    }
                    active_ids = {s.id for s in merged_stores}
                    existing_active_ids = {
                        sid for sid, prev in existing_rows.items() if prev["status"] == "active"
                    }

                    # 완전 무변동(no_change)이면서 마스터 active 집합과 핵심 매장 내용(좌표·업종·주소 등)이 모두 일치할 때만 경량 갱신
                    # (직전 회차 DB 실패 등으로 번들과 마스터 내용이 어긋난 경우에는 일반 UPSERT 경로로 자동 복구)
                    can_use_no_change_fast_path = (
                        not changed
                        and not added_ids
                        and not updated_ids
                        and not removed_stores
                        and bool(existing_active_ids)
                        and active_ids == existing_active_ids
                    )
                    if can_use_no_change_fast_path:
                        for store in merged_stores:
                            prev = existing_rows[store.id]
                            if (
                                prev["name"] != store.name
                                or prev["category"] != store.category
                                or prev["raw_category"] != store.raw_category
                                or prev["sigungu"] != store.sigungu
                                or prev["address"] != store.address
                                or prev["phone"] != store.phone
                                or prev["latitude"] != store.latitude
                                or prev["longitude"] != store.longitude
                            ):
                                can_use_no_change_fast_path = False
                                break

                    if can_use_no_change_fast_path:
                        geo_meta_updates: list[tuple] = []
                        for store in merged_stores:
                            prev = existing_rows[store.id]
                            geo = store_results.get(store.id)
                            (
                                geo_status,
                                geo_stage,
                                geo_matched,
                                geo_fail_code,
                                geo_fail_detail,
                            ) = self._resolve_effective_geo_meta(store, geo, prev)
                            if (
                                prev["geocode_status"] != geo_status
                                or prev["geocode_stage"] != geo_stage
                                or prev["geocode_matched_query"] != geo_matched
                                or prev["geocode_fail_reason_code"] != geo_fail_code
                                or prev["geocode_fail_reason_detail"] != geo_fail_detail
                            ):
                                geo_meta_updates.append(
                                    (
                                        geo_status,
                                        geo_stage,
                                        geo_matched,
                                        geo_fail_code,
                                        geo_fail_detail,
                                        ts,
                                        run_id,
                                        store.id,
                                    )
                                )
                        if geo_meta_updates:
                            conn.executemany(
                                """
                                UPDATE stores_master
                                   SET geocode_status = ?,
                                       geocode_stage = ?,
                                       geocode_matched_query = ?,
                                       geocode_fail_reason_code = ?,
                                       geocode_fail_reason_detail = ?,
                                       last_seen_at = ?,
                                       last_seen_run_id = ?
                                 WHERE id = ?
                                """,
                                geo_meta_updates,
                            )
                    else:
                        upsert_rows: list[tuple] = []
                        change_rows: list[tuple] = []

                        for store in merged_stores:
                            prev = existing_rows.get(store.id)
                            geo = store_results.get(store.id)
                            (
                                geo_status,
                                geo_stage,
                                geo_matched,
                                geo_fail_code,
                                geo_fail_detail,
                            ) = self._resolve_effective_geo_meta(store, geo, prev)
                            is_new_in_master = prev is None
                            is_revived = prev is not None and prev["status"] == "deleted"
                            is_already_active = prev is not None and prev["status"] == "active"
                            # 번들 유실 등으로 is_initial 재수집이 발생해도 이미 active인 매장은 중복 added로 기록하지 않음
                            is_added = is_new_in_master or is_revived
                            is_content_changed = is_already_active and (
                                prev["name"] != store.name
                                or prev["category"] != store.category
                                or prev["raw_category"] != store.raw_category
                                or prev["sigungu"] != store.sigungu
                                or prev["address"] != store.address
                                or prev["phone"] != store.phone
                                or prev["latitude"] != store.latitude
                                or prev["longitude"] != store.longitude
                            )
                            is_updated = (not is_added) and (
                                store.id in updated_ids or is_content_changed
                            )
                            is_geo_meta_changed = prev is not None and (
                                prev["geocode_status"] != geo_status
                                or prev["geocode_stage"] != geo_stage
                                or prev["geocode_matched_query"] != geo_matched
                                or prev["geocode_fail_reason_code"] != geo_fail_code
                                or prev["geocode_fail_reason_detail"] != geo_fail_detail
                            )

                            # 실제 신규·수정·복원·지오코딩 메타 변경분만 선별 UPSERT해 SD카드 쓰기 증폭 방지
                            if is_added or is_updated or is_geo_meta_changed:
                                if is_new_in_master:
                                    first_seen_at = ts
                                    first_seen_run_id = run_id
                                    last_updated_at = None
                                    last_updated_run_id = None
                                elif is_revived or is_updated:
                                    first_seen_at = prev["first_seen_at"]
                                    first_seen_run_id = prev["first_seen_run_id"]
                                    last_updated_at = ts
                                    last_updated_run_id = run_id
                                else:
                                    first_seen_at = prev["first_seen_at"]
                                    first_seen_run_id = prev["first_seen_run_id"]
                                    last_updated_at = prev["last_updated_at"]
                                    last_updated_run_id = prev["last_updated_run_id"]

                                upsert_rows.append(
                                    (
                                        store.id,
                                        store.source_seq_no,
                                        store.name,
                                        store.category,
                                        store.raw_category,
                                        store.sigungu,
                                        store.address,
                                        store.phone,
                                        store.latitude,
                                        store.longitude,
                                        "active",
                                        geo_status,
                                        geo_stage,
                                        geo_matched,
                                        geo_fail_code,
                                        geo_fail_detail,
                                        first_seen_at,
                                        first_seen_run_id,
                                        last_updated_at,
                                        last_updated_run_id,
                                        None,
                                        None,
                                        ts,
                                        run_id,
                                    )
                                )

                            if is_added:
                                change_rows.append(
                                    (
                                        run_id,
                                        store.id,
                                        "added",
                                        store.name,
                                        store.category,
                                        store.raw_category,
                                        store.sigungu,
                                        store.address,
                                        store.phone,
                                        store.latitude,
                                        store.longitude,
                                        geo_status,
                                        geo_stage,
                                        geo_fail_code,
                                        geo_fail_detail,
                                    )
                                )
                            elif is_updated:
                                change_rows.append(
                                    (
                                        run_id,
                                        store.id,
                                        "updated",
                                        store.name,
                                        store.category,
                                        store.raw_category,
                                        store.sigungu,
                                        store.address,
                                        store.phone,
                                        store.latitude,
                                        store.longitude,
                                        geo_status,
                                        geo_stage,
                                        geo_fail_code,
                                        geo_fail_detail,
                                    )
                                )

                        if upsert_rows:
                            conn.executemany(
                                """
                                INSERT INTO stores_master (
                                    id, source_seq_no, name, category, raw_category,
                                    sigungu, address, phone, latitude, longitude,
                                    status, geocode_status, geocode_stage, geocode_matched_query,
                                    geocode_fail_reason_code, geocode_fail_reason_detail,
                                    first_seen_at, first_seen_run_id,
                                    last_updated_at, last_updated_run_id,
                                    deleted_at, deleted_run_id,
                                    last_seen_at, last_seen_run_id
                                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                                ON CONFLICT(id) DO UPDATE SET
                                    source_seq_no = excluded.source_seq_no,
                                    name = excluded.name,
                                    category = excluded.category,
                                    raw_category = excluded.raw_category,
                                    sigungu = excluded.sigungu,
                                    address = excluded.address,
                                    phone = excluded.phone,
                                    latitude = excluded.latitude,
                                    longitude = excluded.longitude,
                                    status = 'active',
                                    geocode_status = excluded.geocode_status,
                                    geocode_stage = excluded.geocode_stage,
                                    geocode_matched_query = excluded.geocode_matched_query,
                                    geocode_fail_reason_code = excluded.geocode_fail_reason_code,
                                    geocode_fail_reason_detail = excluded.geocode_fail_reason_detail,
                                    last_updated_at = excluded.last_updated_at,
                                    last_updated_run_id = excluded.last_updated_run_id,
                                    deleted_at = NULL,
                                    deleted_run_id = NULL,
                                    last_seen_at = excluded.last_seen_at,
                                    last_seen_run_id = excluded.last_seen_run_id
                                """,
                                upsert_rows,
                            )

                        # 삭제 처리 (기존 active였는데 이번 수집에서 사라진 매장)
                        removed_by_id = {s.id: s for s in removed_stores}
                        missing_active_ids = [
                            sid
                            for sid in existing_active_ids
                            if sid not in active_ids and sid not in removed_by_id
                        ]
                        if missing_active_ids:
                            # 번들/DB 불일치 시에도 마스터 정합성 유지 (일괄 조회로 N+1 방지)
                            for offset in range(0, len(missing_active_ids), 500):
                                batch_ids = missing_active_ids[offset : offset + 500]
                                placeholders = ",".join("?" for _ in batch_ids)
                                for row in conn.execute(
                                    f"SELECT * FROM stores_master WHERE id IN ({placeholders})",
                                    batch_ids,
                                ).fetchall():
                                    removed_by_id[row["id"]] = NormalizedStore(
                                        id=row["id"],
                                        source_seq_no=row["source_seq_no"],
                                        name=row["name"],
                                        category=row["category"],
                                        raw_category=row["raw_category"],
                                        sigungu=row["sigungu"],
                                        address=row["address"],
                                        phone=row["phone"],
                                        latitude=row["latitude"],
                                        longitude=row["longitude"],
                                    )

                        # 삭제되는 매장의 직전 완료 회차(마지막 active 확인 시각)를 1회 조회해 보존
                        prev_completed_row = conn.execute(
                            """
                            SELECT id, COALESCE(finished_at, started_at) AS seen_at
                              FROM sync_runs
                             WHERE id < ?
                               AND status IN ('success', 'no_change')
                             ORDER BY id DESC
                             LIMIT 1
                            """,
                            (run_id,),
                        ).fetchone()
                        prev_seen_at = (
                            str(prev_completed_row["seen_at"])
                            if prev_completed_row is not None
                            else None
                        )
                        prev_seen_run_id = (
                            int(prev_completed_row["id"])
                            if prev_completed_row is not None
                            else None
                        )

                        delete_update_params: list[tuple] = []
                        delete_insert_params: list[tuple] = []
                        for removed in removed_by_id.values():
                            prev_removed = existing_rows.get(removed.id)
                            if prev_removed is not None:
                                # 번들/DB 불일치 시 이미 삭제된 매장의 deleted_at 덮어쓰기 및 중복 removed 이력 차단
                                if prev_removed["status"] == "deleted":
                                    continue
                                geo_status = str(prev_removed["geocode_status"])
                                geo_stage = prev_removed["geocode_stage"]
                                geo_fail_code = prev_removed["geocode_fail_reason_code"]
                                geo_fail_detail = prev_removed["geocode_fail_reason_detail"]
                                delete_update_params.append(
                                    (ts, run_id, prev_seen_at, prev_seen_run_id, removed.id)
                                )
                            else:
                                geo_status = (
                                    "geocoded"
                                    if removed.latitude is not None and removed.longitude is not None
                                    else "failed"
                                )
                                geo_stage = None
                                geo_fail_code = None
                                geo_fail_detail = None
                                delete_insert_params.append(
                                    (
                                        removed.id,
                                        removed.source_seq_no,
                                        removed.name,
                                        removed.category,
                                        removed.raw_category,
                                        removed.sigungu,
                                        removed.address,
                                        removed.phone,
                                        removed.latitude,
                                        removed.longitude,
                                        geo_status,
                                        ts,
                                        run_id,
                                        ts,
                                        run_id,
                                        ts,
                                        run_id,
                                    )
                                )
                            change_rows.append(
                                (
                                    run_id,
                                    removed.id,
                                    "removed",
                                    removed.name,
                                    removed.category,
                                    removed.raw_category,
                                    removed.sigungu,
                                    removed.address,
                                    removed.phone,
                                    removed.latitude,
                                    removed.longitude,
                                    geo_status,
                                    geo_stage,
                                    geo_fail_code,
                                    geo_fail_detail,
                                )
                            )

                        if delete_update_params:
                            conn.executemany(
                                """
                                UPDATE stores_master
                                   SET status = 'deleted',
                                       deleted_at = ?,
                                       deleted_run_id = ?,
                                       last_seen_at = COALESCE(?, last_seen_at),
                                       last_seen_run_id = COALESCE(?, last_seen_run_id)
                                 WHERE id = ?
                                """,
                                delete_update_params,
                            )
                        if delete_insert_params:
                            conn.executemany(
                                """
                                INSERT INTO stores_master (
                                    id, source_seq_no, name, category, raw_category,
                                    sigungu, address, phone, latitude, longitude,
                                    status, geocode_status,
                                    first_seen_at, first_seen_run_id,
                                    deleted_at, deleted_run_id,
                                    last_seen_at, last_seen_run_id
                                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'deleted', ?, ?, ?, ?, ?, ?, ?)
                                """,
                                delete_insert_params,
                            )

                        if change_rows:
                            conn.executemany(
                                """
                                INSERT INTO sync_run_changes (
                                    run_id, store_id, change_type, name, category, raw_category,
                                    sigungu, address, phone, latitude, longitude,
                                    geocode_status, geocode_stage,
                                    geocode_fail_reason_code, geocode_fail_reason_detail
                                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                                """,
                                change_rows,
                            )

                        # sync_runs 요약 카운트·상태와 sync_run_changes 실제 레코드 수 일치 보장
                        # (history.db 단독 초기화 후 no_change 수집 시에도 status='success'로 정합성 유지)
                        effective_added = sum(1 for row in change_rows if row[2] == "added")
                        effective_updated = sum(1 for row in change_rows if row[2] == "updated")
                        effective_removed = sum(1 for row in change_rows if row[2] == "removed")
                        effective_status = (
                            "success"
                            if run_status == "no_change"
                            and (
                                effective_added > 0
                                or effective_updated > 0
                                or effective_removed > 0
                            )
                            else run_status
                        )
                        if (
                            effective_status != run_status
                            or effective_added != added_count
                            or effective_updated != updated_count
                            or effective_removed != removed_count
                        ):
                            conn.execute(
                                """
                                UPDATE sync_runs
                                   SET status = ?,
                                       added_count = ?,
                                       updated_count = ?,
                                       removed_count = ?
                                 WHERE id = ?
                                """,
                                (
                                    effective_status,
                                    effective_added,
                                    effective_updated,
                                    effective_removed,
                                    run_id,
                                ),
                            )

                    # 지오코딩 실패 상세 기록 (직전 완료 회차와 실패 집합이 100% 동일하면 changed 여부와 무관하게 참조 포인터로 중복 INSERT 방지)
                    failure_rows = [
                        (
                            run_id,
                            rec.store_id,
                            rec.source_seq_no,
                            rec.sigungu,
                            rec.name,
                            rec.category,
                            rec.address,
                            rec.reason_code,
                            rec.reason_detail,
                            json.dumps(list(rec.attempted_queries), ensure_ascii=False),
                            ts,
                        )
                        for rec in (geocode_stats.failures or ())
                    ]
                    if failure_rows:
                        reused_ref_id: Optional[int] = None
                        prev_completed = conn.execute(
                            """
                            SELECT id, failure_ref_run_id, failures_pruned
                              FROM sync_runs
                             WHERE id < ?
                               AND status IN ('success', 'no_change')
                             ORDER BY id DESC
                             LIMIT 1
                            """,
                            (run_id,),
                        ).fetchone()
                        if prev_completed is not None and not prev_completed["failures_pruned"]:
                            prev_source_id = (
                                int(prev_completed["failure_ref_run_id"])
                                if prev_completed["failure_ref_run_id"] is not None
                                else int(prev_completed["id"])
                            )
                            prev_failure_rows = conn.execute(
                                """
                                SELECT store_id, reason_code, reason_detail, attempted_queries
                                  FROM geocode_failures
                                 WHERE run_id = ?
                                """,
                                (prev_source_id,),
                            ).fetchall()
                            cur_sig = self._failure_records_signature(
                                (r[1], r[7], r[8], r[9]) for r in failure_rows
                            )
                            prev_sig = self._failure_records_signature(
                                (
                                    str(r["store_id"]),
                                    str(r["reason_code"]),
                                    str(r["reason_detail"]),
                                    str(r["attempted_queries"]),
                                )
                                for r in prev_failure_rows
                            )
                            if prev_failure_rows and cur_sig == prev_sig:
                                reused_ref_id = prev_source_id

                        if reused_ref_id is not None:
                            conn.execute(
                                "UPDATE sync_runs SET failure_ref_run_id = ? WHERE id = ?",
                                (reused_ref_id, run_id),
                            )
                        else:
                            conn.executemany(
                                """
                                INSERT INTO geocode_failures (
                                    run_id, store_id, source_seq_no, sigungu, name, category,
                                    address, reason_code, reason_detail, attempted_queries, occurred_at
                                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                                """,
                                failure_rows,
                            )

                    self._prune_old_data_locked(conn)
                try:
                    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                except sqlite3.OperationalError:
                    pass
            finally:
                conn.close()
                self._invalidate_overview_cache()

    def fail_run(
        self,
        run_id: int,
        *,
        error_type: str,
        error_message: str,
        elapsed_seconds: float,
        finished_at: Optional[datetime] = None,
    ) -> None:
        ts = _now_kst_iso(finished_at)
        with self._write_lock:
            conn = self._connect(autocommit=True)
            try:
                with self._write_transaction(conn):
                    conn.execute(
                        """
                        UPDATE sync_runs
                           SET finished_at = ?,
                               status = 'failed',
                               elapsed_seconds = ?,
                               error_type = ?,
                               error_message = ?
                         WHERE id = ?
                        """,
                        (
                            ts,
                            round(elapsed_seconds, 2),
                            error_type,
                            error_message,
                            run_id,
                        ),
                    )
                    self._prune_old_data_locked(conn)
            finally:
                conn.close()
                self._invalidate_overview_cache()

    # ------------------------------------------------------------------
    # 조회 API (관리자 웹 대시보드용)
    # ------------------------------------------------------------------

    @staticmethod
    def _serialize_run(row: sqlite3.Row) -> dict:
        return {
            "id": row["id"],
            "startedAt": row["started_at"],
            "finishedAt": row["finished_at"],
            "mode": row["mode"],
            "triggerSource": row["trigger_source"],
            "status": row["status"],
            "version": row["version"],
            "totalCount": row["total_count"],
            "addedCount": row["added_count"],
            "updatedCount": row["updated_count"],
            "removedCount": row["removed_count"],
            "geocodedCount": row["geocoded_count"],
            "ungeocodedCount": row["ungeocoded_count"],
            "geocodeCacheHits": row["geocode_cache_hits"],
            "geocodeApiCalls": row["geocode_api_calls"],
            "geocodeFailedCount": row["geocode_failed_count"],
            "geocodeFailRate": row["geocode_fail_rate"],
            "elapsedSeconds": row["elapsed_seconds"],
            "errorType": row["error_type"],
            "errorMessage": row["error_message"],
            "failuresPruned": bool(row["failures_pruned"])
            if "failures_pruned" in row.keys()
            else False,
        }

    @staticmethod
    def _get_latest_completed_seen(conn: sqlite3.Connection) -> Optional[tuple[str, int]]:
        row = conn.execute(
            """
            SELECT id, COALESCE(finished_at, started_at) AS seen_at
              FROM sync_runs
             WHERE status IN ('success', 'no_change')
             ORDER BY id DESC
             LIMIT 1
            """
        ).fetchone()
        if row is None or not row["seen_at"]:
            return None
        return str(row["seen_at"]), int(row["id"])

    @staticmethod
    def _serialize_store(
        row: sqlite3.Row,
        *,
        active_last_seen: Optional[tuple[str, int]] = None,
    ) -> dict:
        cat_code = row["category"]
        reason_code = row["geocode_fail_reason_code"]
        last_seen_at = row["last_seen_at"]
        last_seen_run_id = row["last_seen_run_id"]
        if row["status"] == "active" and active_last_seen is not None:
            latest_at, latest_run_id = active_last_seen
            if last_seen_run_id is None or latest_run_id >= int(last_seen_run_id):
                last_seen_at = latest_at
                last_seen_run_id = latest_run_id
        return {
            "id": row["id"],
            "sourceSeqNo": row["source_seq_no"],
            "name": row["name"],
            "category": cat_code,
            "categoryName": _category_display_name(cat_code),
            "rawCategory": row["raw_category"],
            "sigungu": row["sigungu"],
            "address": row["address"],
            "phone": row["phone"],
            "latitude": row["latitude"],
            "longitude": row["longitude"],
            "status": row["status"],
            "geocodeStatus": row["geocode_status"],
            "geocodeStage": row["geocode_stage"],
            "isManualCoordinate": bool(row["geocode_stage"] == "manual"),
            "geocodeMatchedQuery": row["geocode_matched_query"],
            "geocodeFailReasonCode": reason_code,
            "geocodeFailReasonLabel": (
                FAIL_REASON_LABELS.get(reason_code, reason_code) if reason_code else None
            ),
            "geocodeFailReasonDetail": row["geocode_fail_reason_detail"],
            "firstSeenAt": row["first_seen_at"],
            "firstSeenRunId": row["first_seen_run_id"],
            "lastUpdatedAt": row["last_updated_at"],
            "lastUpdatedRunId": row["last_updated_run_id"],
            "deletedAt": row["deleted_at"],
            "deletedRunId": row["deleted_run_id"],
            "lastSeenAt": last_seen_at,
            "lastSeenRunId": last_seen_run_id,
        }

    def get_latest_completed_run(self) -> Optional[dict]:
        """가장 최근 완료(success/no_change) 회차 1건만 경량 조회한다(stores_master 집계 생략)."""
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT *
                  FROM sync_runs
                 WHERE status IN ('success', 'no_change')
                 ORDER BY id DESC
                 LIMIT 1
                """
            ).fetchone()
            return self._serialize_run(row) if row else None
        finally:
            conn.close()

    @staticmethod
    def _query_distribution_locked(conn: sqlite3.Connection) -> dict:
        """활성 매장(active) 기준 시·군별 / 업종별 분포 통계를 집계한다."""
        sigungu_rows = conn.execute(
            """
            SELECT sigungu,
                   COUNT(*) AS total,
                   SUM(CASE WHEN geocode_status = 'geocoded' THEN 1 ELSE 0 END) AS geocoded,
                   SUM(CASE WHEN geocode_status != 'geocoded' THEN 1 ELSE 0 END) AS ungeocoded
              FROM stores_master
             WHERE status = 'active'
             GROUP BY sigungu
             ORDER BY total DESC, sigungu ASC
            """
        ).fetchall()
        by_sigungu = []
        for r in sigungu_rows:
            total = int(r["total"] or 0)
            geocoded = int(r["geocoded"] or 0)
            ungeocoded = int(r["ungeocoded"] or 0)
            by_sigungu.append(
                {
                    "name": str(r["sigungu"]),
                    "total": total,
                    "geocoded": geocoded,
                    "ungeocoded": ungeocoded,
                    "rate": round((geocoded / total) * 100.0, 1) if total > 0 else 0.0,
                }
            )

        category_rows = conn.execute(
            """
            SELECT category,
                   COUNT(*) AS total,
                   SUM(CASE WHEN geocode_status = 'geocoded' THEN 1 ELSE 0 END) AS geocoded,
                   SUM(CASE WHEN geocode_status != 'geocoded' THEN 1 ELSE 0 END) AS ungeocoded
              FROM stores_master
             WHERE status = 'active'
             GROUP BY category
             ORDER BY total DESC, category ASC
            """
        ).fetchall()
        by_category = []
        for r in category_rows:
            code = str(r["category"])
            total = int(r["total"] or 0)
            geocoded = int(r["geocoded"] or 0)
            ungeocoded = int(r["ungeocoded"] or 0)
            by_category.append(
                {
                    "code": code,
                    "name": _category_display_name(code),
                    "total": total,
                    "geocoded": geocoded,
                    "ungeocoded": ungeocoded,
                    "rate": round((geocoded / total) * 100.0, 1) if total > 0 else 0.0,
                }
            )

        return {
            "bySigungu": by_sigungu,
            "byCategory": by_category,
        }

    def get_distribution_stats(self) -> dict:
        """활성 사용처의 시·군별·업종별 분포 통계를 반환한다."""
        conn = self._connect(autocommit=True)
        try:
            with self._read_transaction(conn):
                return self._query_distribution_locked(conn)
        finally:
            conn.close()

    def get_overview_stats(self) -> dict:
        with self._overview_cache_lock:
            start_gen = self._overview_cache_gen
            cached = self._overview_cache
            cached_sig = self._overview_cache_sig
        current_sig = self._compute_db_signature()
        if cached is not None and cached_sig == current_sig:
            return copy.deepcopy(cached)

        conn = self._connect(autocommit=True)
        try:
            with self._read_transaction(conn):
                master_counts = conn.execute(
                    """
                    SELECT
                        COUNT(*) AS total_master,
                        SUM(CASE WHEN status = 'active' THEN 1 ELSE 0 END) AS active_count,
                        SUM(CASE WHEN status = 'deleted' THEN 1 ELSE 0 END) AS deleted_count,
                        SUM(CASE WHEN status = 'active' AND geocode_status = 'geocoded' THEN 1 ELSE 0 END) AS active_geocoded,
                        SUM(CASE WHEN status = 'active' AND geocode_status != 'geocoded' THEN 1 ELSE 0 END) AS active_ungeocoded,
                        SUM(CASE WHEN status = 'active' AND geocode_status = 'online_url' THEN 1 ELSE 0 END) AS active_online_url,
                        SUM(CASE WHEN status = 'active' AND geocode_stage = 'manual' THEN 1 ELSE 0 END) AS active_manual_count
                    FROM stores_master
                    """
                ).fetchone()

                manual_count = int(master_counts["active_manual_count"] or 0)
                distribution = self._query_distribution_locked(conn)

                run_count = conn.execute("SELECT COUNT(*) FROM sync_runs").fetchone()[0]
                latest_run = conn.execute(
                    "SELECT * FROM sync_runs ORDER BY id DESC LIMIT 1"
                ).fetchone()
                latest_completed = conn.execute(
                    "SELECT * FROM sync_runs WHERE status IN ('success', 'no_change') ORDER BY id DESC LIMIT 1"
                ).fetchone()
                latest_failed = conn.execute(
                    "SELECT * FROM sync_runs WHERE status = 'failed' ORDER BY id DESC LIMIT 1"
                ).fetchone()

                active_count = int(master_counts["active_count"] or 0)
                active_geocoded = int(master_counts["active_geocoded"] or 0)
                active_ungeocoded = int(master_counts["active_ungeocoded"] or 0)
                success_rate = (
                    round((active_geocoded / active_count) * 100.0, 2)
                    if active_count > 0
                    else 0.0
                )

                result = {
                    "totalMasterCount": int(master_counts["total_master"] or 0),
                    "activeStoreCount": active_count,
                    "deletedStoreCount": int(master_counts["deleted_count"] or 0),
                    "activeGeocodedCount": active_geocoded,
                    "activeUngeocodedCount": active_ungeocoded,
                    "activeOnlineUrlCount": int(master_counts["active_online_url"] or 0),
                    "manualCoordinateCount": manual_count,
                    "geocodeSuccessRate": success_rate,
                    "totalRunCount": int(run_count or 0),
                    "distribution": distribution,
                    "latestRun": self._serialize_run(latest_run) if latest_run else None,
                    "latestCompletedRun": (
                        self._serialize_run(latest_completed) if latest_completed else None
                    ),
                    "latestFailedRun": (
                        self._serialize_run(latest_failed) if latest_failed else None
                    ),
                }
        finally:
            conn.close()

        after_sig = self._compute_db_signature()
        with self._overview_cache_lock:
            if self._overview_cache_gen == start_gen and after_sig == current_sig:
                self._overview_cache = copy.deepcopy(result)
                self._overview_cache_sig = after_sig
        return result

    def list_runs(
        self,
        *,
        page: int = 1,
        page_size: int = 30,
        completed_only: bool = False,
        status: Optional[str] = None,
    ) -> dict:
        page = max(1, int(page))
        page_size = max(1, min(200, int(page_size)))
        offset = (page - 1) * page_size
        where_clauses: list[str] = []
        params: list = []
        if completed_only:
            where_clauses.append("status IN ('success', 'no_change')")
        elif status and status.strip() in ("success", "no_change", "failed", "running"):
            where_clauses.append("status = ?")
            params.append(status.strip())
        where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

        conn = self._connect(autocommit=True)
        try:
            with self._read_transaction(conn):
                total = int(
                    conn.execute(f"SELECT COUNT(*) FROM sync_runs {where_sql}", params).fetchone()[0]
                )
                rows = conn.execute(
                    f"SELECT * FROM sync_runs {where_sql} ORDER BY id DESC LIMIT ? OFFSET ?",
                    [*params, page_size, offset],
                ).fetchall()
                return {
                    "items": [self._serialize_run(r) for r in rows],
                    "total": total,
                    "page": page,
                    "pageSize": page_size,
                }
        finally:
            conn.close()

    def get_run(self, run_id: int) -> Optional[dict]:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM sync_runs WHERE id = ?",
                (run_id,),
            ).fetchone()
            return self._serialize_run(row) if row else None
        finally:
            conn.close()

    def list_run_changes(
        self,
        run_id: int,
        *,
        change_type: Optional[str] = None,
        q: Optional[str] = None,
        page: int = 1,
        page_size: int = 50,
    ) -> Optional[dict]:
        page = max(1, int(page))
        page_size = max(1, min(200, int(page_size)))
        offset = (page - 1) * page_size

        conn = self._connect(autocommit=True)
        try:
            with self._read_transaction(conn):
                run_row = conn.execute(
                    "SELECT * FROM sync_runs WHERE id = ?",
                    (run_id,),
                ).fetchone()
                if run_row is None:
                    return None

                counts_rows = conn.execute(
                    """
                    SELECT change_type, COUNT(*) AS cnt
                      FROM sync_run_changes
                     WHERE run_id = ?
                     GROUP BY change_type
                    """,
                    (run_id,),
                ).fetchall()
                change_counts = {"added": 0, "updated": 0, "removed": 0}
                for cr in counts_rows:
                    change_counts[str(cr["change_type"])] = int(cr["cnt"])

                where_clauses = ["run_id = ?"]
                params: list = [run_id]

                if change_type and change_type in ("added", "updated", "removed"):
                    where_clauses.append("change_type = ?")
                    params.append(change_type)

                keyword = (q or "").strip()
                if keyword:
                    like = f"%{_escape_like(keyword)}%"
                    where_clauses.append(
                        "(name LIKE ? ESCAPE '\\' OR address LIKE ? ESCAPE '\\' OR sigungu LIKE ? ESCAPE '\\' OR raw_category LIKE ? ESCAPE '\\' OR store_id LIKE ? ESCAPE '\\')"
                    )
                    params.extend([like, like, like, like, like])

                where_sql = " AND ".join(where_clauses)
                total = int(
                    conn.execute(
                        f"SELECT COUNT(*) FROM sync_run_changes WHERE {where_sql}",
                        params,
                    ).fetchone()[0]
                )
                rows = conn.execute(
                    f"""
                    SELECT *
                      FROM sync_run_changes
                     WHERE {where_sql}
                     ORDER BY
                        CASE change_type
                            WHEN 'added' THEN 1
                            WHEN 'updated' THEN 2
                            WHEN 'removed' THEN 3
                            ELSE 4
                        END,
                        sigungu ASC,
                        name ASC
                     LIMIT ? OFFSET ?
                    """,
                    [*params, page_size, offset],
                ).fetchall()

                items = []
                for r in rows:
                    reason_code = r["geocode_fail_reason_code"]
                    items.append(
                        {
                            "id": r["id"],
                            "runId": r["run_id"],
                            "storeId": r["store_id"],
                            "changeType": r["change_type"],
                            "name": r["name"],
                            "category": r["category"],
                            "categoryName": _category_display_name(r["category"]),
                            "rawCategory": r["raw_category"],
                            "sigungu": r["sigungu"],
                            "address": r["address"],
                            "phone": r["phone"],
                            "latitude": r["latitude"],
                            "longitude": r["longitude"],
                            "geocodeStatus": r["geocode_status"],
                            "geocodeStage": r["geocode_stage"],
                            "geocodeFailReasonCode": reason_code,
                            "geocodeFailReasonLabel": (
                                FAIL_REASON_LABELS.get(reason_code, reason_code)
                                if reason_code
                                else None
                            ),
                            "geocodeFailReasonDetail": r["geocode_fail_reason_detail"],
                        }
                    )

                return {
                    "run": self._serialize_run(run_row),
                    "changeCounts": change_counts,
                    "items": items,
                    "total": total,
                    "page": page,
                    "pageSize": page_size,
                }
        finally:
            conn.close()

    @staticmethod
    def _build_stores_where_and_order(
        *,
        q: Optional[str] = None,
        status: Optional[str] = None,
        sigungu: Optional[str] = None,
        category: Optional[str] = None,
        geocode_status: Optional[str] = None,
        sort: Optional[str] = None,
    ) -> tuple[str, list, str]:
        where_clauses: list[str] = []
        params: list = []

        if status in ("active", "deleted"):
            where_clauses.append("status = ?")
            params.append(status)
        if sigungu and sigungu.strip():
            where_clauses.append("sigungu = ?")
            params.append(sigungu.strip())
        if category and category.strip():
            where_clauses.append("category = ?")
            params.append(category.strip())
        if geocode_status and geocode_status.strip():
            gs = geocode_status.strip()
            if gs == "ungeocoded":
                where_clauses.append("geocode_status != 'geocoded'")
            elif gs == "manual":
                where_clauses.append("geocode_stage = 'manual'")
            elif gs in ("geocoded", "failed", "online_url", "transient_error", "noop"):
                where_clauses.append("geocode_status = ?")
                params.append(gs)

        keyword = (q or "").strip()
        if keyword:
            like = f"%{_escape_like(keyword)}%"
            where_clauses.append(
                "(name LIKE ? ESCAPE '\\' OR address LIKE ? ESCAPE '\\' OR sigungu LIKE ? ESCAPE '\\' OR raw_category LIKE ? ESCAPE '\\' OR phone LIKE ? ESCAPE '\\' OR id LIKE ? ESCAPE '\\')"
            )
            params.extend([like, like, like, like, like, like])

        where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

        sort_key = (sort or "recent").strip().lower()
        if sort_key == "updated":
            order_sql = (
                "status ASC, COALESCE(last_updated_at, first_seen_at) DESC, sigungu ASC, name ASC"
            )
        elif sort_key == "first_seen":
            order_sql = "status ASC, first_seen_at DESC, sigungu ASC, name ASC"
        elif sort_key == "name":
            order_sql = "status ASC, name ASC, sigungu ASC"
        else:
            order_sql = (
                "status ASC, COALESCE(deleted_at, last_updated_at, first_seen_at) DESC, sigungu ASC, name ASC"
            )
        return where_sql, params, order_sql

    def list_stores(
        self,
        *,
        q: Optional[str] = None,
        status: Optional[str] = None,
        sigungu: Optional[str] = None,
        category: Optional[str] = None,
        geocode_status: Optional[str] = None,
        sort: Optional[str] = None,
        page: int = 1,
        page_size: int = 50,
    ) -> dict:
        page = max(1, int(page))
        page_size = max(1, min(200, int(page_size)))
        offset = (page - 1) * page_size

        where_sql, params, order_sql = self._build_stores_where_and_order(
            q=q,
            status=status,
            sigungu=sigungu,
            category=category,
            geocode_status=geocode_status,
            sort=sort,
        )

        conn = self._connect(autocommit=True)
        try:
            with self._read_transaction(conn):
                active_last_seen = self._get_latest_completed_seen(conn)
                total = int(
                    conn.execute(
                        f"SELECT COUNT(*) FROM stores_master {where_sql}",
                        params,
                    ).fetchone()[0]
                )
                rows = conn.execute(
                    f"""
                    SELECT *
                      FROM stores_master
                      {where_sql}
                     ORDER BY {order_sql}
                     LIMIT ? OFFSET ?
                    """,
                    [*params, page_size, offset],
                ).fetchall()
                return {
                    "items": [
                        self._serialize_store(r, active_last_seen=active_last_seen)
                        for r in rows
                    ],
                    "total": total,
                    "page": page,
                    "pageSize": page_size,
                }
        finally:
            conn.close()

    def iter_stores_csv_chunks(
        self,
        *,
        q: Optional[str] = None,
        status: Optional[str] = None,
        sigungu: Optional[str] = None,
        category: Optional[str] = None,
        geocode_status: Optional[str] = None,
        sort: Optional[str] = None,
        batch_size: int = 500,
    ) -> _StoresCsvStream:
        """현재 필터·정렬 조건에 맞는 전체 사용처를 단일 WAL 스냅샷 커서 청크(UTF-8 BOM)로 스트리밍한다."""
        chunk_rows = max(50, int(batch_size))
        where_sql, params, order_sql = self._build_stores_where_and_order(
            q=q,
            status=status,
            sigungu=sigungu,
            category=category,
            geocode_status=geocode_status,
            sort=sort,
        )
        conn = self._connect(autocommit=True)
        try:
            conn.execute("BEGIN DEFERRED")
            active_last_seen = self._get_latest_completed_seen(conn)
            cursor = conn.execute(
                f"""
                SELECT id, source_seq_no, name, category, raw_category, sigungu,
                       address, phone, latitude, longitude, status,
                       geocode_status, geocode_stage,
                       first_seen_at, last_updated_at, deleted_at,
                       last_seen_at, last_seen_run_id
                  FROM stores_master
                  {where_sql}
                 ORDER BY {order_sql}
                """,
                params,
            )
            return _StoresCsvStream(
                conn=conn,
                cursor=cursor,
                active_last_seen=active_last_seen,
                chunk_rows=chunk_rows,
            )
        except Exception:
            try:
                if conn.in_transaction:
                    conn.execute("COMMIT")
            except Exception:
                pass
            conn.close()
            raise

    @contextmanager
    def open_stores_csv_stream(
        self,
        *,
        q: Optional[str] = None,
        status: Optional[str] = None,
        sigungu: Optional[str] = None,
        category: Optional[str] = None,
        geocode_status: Optional[str] = None,
        sort: Optional[str] = None,
        batch_size: int = 500,
    ) -> Iterator[_StoresCsvStream]:
        stream = self.iter_stores_csv_chunks(
            q=q,
            status=status,
            sigungu=sigungu,
            category=category,
            geocode_status=geocode_status,
            sort=sort,
            batch_size=batch_size,
        )
        try:
            yield stream
        finally:
            stream.close()

    def export_stores_csv(
        self,
        *,
        q: Optional[str] = None,
        status: Optional[str] = None,
        sigungu: Optional[str] = None,
        category: Optional[str] = None,
        geocode_status: Optional[str] = None,
        sort: Optional[str] = None,
    ) -> str:
        with self.open_stores_csv_stream(
            q=q,
            status=status,
            sigungu=sigungu,
            category=category,
            geocode_status=geocode_status,
            sort=sort,
        ) as chunks:
            return b"".join(chunks).decode("utf-8")

    def get_store_detail(self, store_id: str) -> Optional[dict]:
        """우측 슬라이드 상세 드로어용 매장 전체 정보 + 생애주기 타임라인 + 최근 지오코딩 실패 상세."""
        conn = self._connect(autocommit=True)
        try:
            with self._read_transaction(conn):
                row = conn.execute(
                    "SELECT * FROM stores_master WHERE id = ?",
                    (store_id,),
                ).fetchone()
                if row is None:
                    return None
                active_last_seen = (
                    self._get_latest_completed_seen(conn)
                    if row["status"] == "active"
                    else None
                )

                history_rows = conn.execute(
                    """
                    SELECT c.run_id, c.change_type, c.name, c.category, c.sigungu,
                           c.address, c.phone, c.latitude, c.longitude,
                           c.geocode_status, c.geocode_fail_reason_code,
                           r.started_at, r.finished_at, r.mode, r.version
                      FROM sync_run_changes c
                      JOIN sync_runs r ON r.id = c.run_id
                     WHERE c.store_id = ?
                     ORDER BY c.run_id DESC, c.id DESC
                     LIMIT 50
                    """,
                    (store_id,),
                ).fetchall()

                latest_failure = None
                if row["geocode_status"] != "geocoded":
                    latest_failure_row = None
                    effective_fail_run_id: Optional[int] = None
                    # failure_ref_run_id 참조 공유 시 최신 완료 회차 기준 runId로 정확히 매핑
                    latest_completed_run = conn.execute(
                        """
                        SELECT id, failure_ref_run_id, failures_pruned
                          FROM sync_runs
                         WHERE status IN ('success', 'no_change')
                         ORDER BY id DESC
                         LIMIT 1
                        """
                    ).fetchone()
                    if latest_completed_run is not None and not latest_completed_run["failures_pruned"]:
                        latest_fail_source_id = (
                            int(latest_completed_run["failure_ref_run_id"])
                            if latest_completed_run["failure_ref_run_id"] is not None
                            else int(latest_completed_run["id"])
                        )
                        latest_failure_row = conn.execute(
                            """
                            SELECT *
                              FROM geocode_failures
                             WHERE run_id = ?
                               AND store_id = ?
                             ORDER BY id DESC
                             LIMIT 1
                            """,
                            (latest_fail_source_id, store_id),
                        ).fetchone()
                        if latest_failure_row is not None:
                            effective_fail_run_id = int(latest_completed_run["id"])

                    if latest_failure_row is None:
                        latest_failure_row = conn.execute(
                            """
                            SELECT *
                              FROM geocode_failures
                             WHERE store_id = ?
                             ORDER BY run_id DESC, id DESC
                             LIMIT 1
                            """,
                            (store_id,),
                        ).fetchone()
                        if latest_failure_row is not None:
                            effective_fail_run_id = int(latest_failure_row["run_id"])

                    if latest_failure_row is not None:
                        try:
                            attempted = json.loads(latest_failure_row["attempted_queries"] or "[]")
                        except json.JSONDecodeError:
                            attempted = []
                        rcode = latest_failure_row["reason_code"]
                        latest_failure = {
                            "runId": effective_fail_run_id,
                            "reasonCode": rcode,
                            "reasonLabel": FAIL_REASON_LABELS.get(rcode, rcode),
                            "reasonDetail": latest_failure_row["reason_detail"],
                            "attemptedQueries": attempted,
                            "occurredAt": latest_failure_row["occurred_at"],
                        }

                timeline = [
                    {
                        "runId": h["run_id"],
                        "changeType": h["change_type"],
                        "startedAt": h["started_at"],
                        "finishedAt": h["finished_at"],
                        "mode": h["mode"],
                        "version": h["version"],
                        "name": h["name"],
                        "category": h["category"],
                        "categoryName": _category_display_name(h["category"]),
                        "sigungu": h["sigungu"],
                        "address": h["address"],
                        "phone": h["phone"],
                        "latitude": h["latitude"],
                        "longitude": h["longitude"],
                        "geocodeStatus": h["geocode_status"],
                    }
                    for h in history_rows
                ]

                manual_row = conn.execute(
                    "SELECT * FROM manual_coordinates WHERE store_id = ?",
                    (store_id,),
                ).fetchone()
                manual_coord = (
                    {
                        "storeId": manual_row["store_id"],
                        "latitude": manual_row["latitude"],
                        "longitude": manual_row["longitude"],
                        "memo": manual_row["memo"],
                        "updatedBy": manual_row["updated_by"],
                        "updatedAt": manual_row["updated_at"],
                    }
                    if manual_row is not None
                    else None
                )

                return {
                    "store": self._serialize_store(row, active_last_seen=active_last_seen),
                    "timeline": timeline,
                    "latestGeocodeFailure": latest_failure,
                    "manualCoordinate": manual_coord,
                }
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # 수동 좌표 영구 저장소 & 단건 지오코딩 즉시 반영
    # ------------------------------------------------------------------

    def get_manual_coordinates_map(self) -> dict[str, dict]:
        """영구 저장된 모든 수동 좌표 매핑을 반환한다({store_id: {...}})."""
        conn = self._connect()
        try:
            rows = conn.execute("SELECT * FROM manual_coordinates").fetchall()
            return {
                str(r["store_id"]): {
                    "storeId": str(r["store_id"]),
                    "latitude": float(r["latitude"]),
                    "longitude": float(r["longitude"]),
                    "memo": str(r["memo"] or ""),
                    "updatedBy": str(r["updated_by"] or "admin"),
                    "updatedAt": str(r["updated_at"]),
                }
                for r in rows
            }
        finally:
            conn.close()

    def get_manual_coordinate(self, store_id: str) -> Optional[dict]:
        conn = self._connect()
        try:
            r = conn.execute(
                "SELECT * FROM manual_coordinates WHERE store_id = ?",
                (store_id,),
            ).fetchone()
            if r is None:
                return None
            return {
                "storeId": str(r["store_id"]),
                "latitude": float(r["latitude"]),
                "longitude": float(r["longitude"]),
                "memo": str(r["memo"] or ""),
                "updatedBy": str(r["updated_by"] or "admin"),
                "updatedAt": str(r["updated_at"]),
            }
        finally:
            conn.close()

    @staticmethod
    def _refresh_latest_run_geo_counts_locked(
        conn: sqlite3.Connection,
        latest_run_id: Optional[int] = None,
    ) -> None:
        """최신 완료 회차의 geocode_failures 건수 및 active 매장 좌표 통계를 sync_runs에 재반영한다."""
        if latest_run_id is None:
            latest_run = conn.execute(
                """
                SELECT id, failure_ref_run_id, failures_pruned
                  FROM sync_runs
                 WHERE status IN ('success', 'no_change')
                 ORDER BY id DESC
                 LIMIT 1
                """
            ).fetchone()
            if latest_run is None or latest_run["failures_pruned"]:
                return
            latest_run_id = int(latest_run["id"])
            source_run_id = (
                int(latest_run["failure_ref_run_id"])
                if latest_run["failure_ref_run_id"] is not None
                else latest_run_id
            )
        else:
            row = conn.execute(
                "SELECT failure_ref_run_id, failures_pruned FROM sync_runs WHERE id = ?",
                (latest_run_id,),
            ).fetchone()
            if row is None or row["failures_pruned"]:
                return
            source_run_id = (
                int(row["failure_ref_run_id"])
                if row["failure_ref_run_id"] is not None
                else latest_run_id
            )

        remaining_failures = int(
            conn.execute(
                "SELECT COUNT(*) FROM geocode_failures WHERE run_id = ?",
                (source_run_id,),
            ).fetchone()[0]
            or 0
        )
        active_counts = conn.execute(
            """
            SELECT
                COUNT(*) AS active_total,
                SUM(CASE WHEN geocode_status = 'geocoded' THEN 1 ELSE 0 END) AS active_geo,
                SUM(CASE WHEN geocode_status != 'geocoded' THEN 1 ELSE 0 END) AS active_ungeo
              FROM stores_master
             WHERE status = 'active'
            """
        ).fetchone()
        active_total = int(active_counts["active_total"] or 0)
        active_geo = int(active_counts["active_geo"] or 0)
        active_ungeo = int(active_counts["active_ungeo"] or 0)
        fail_rate = round(remaining_failures / active_total, 6) if active_total > 0 else 0.0
        conn.execute(
            """
            UPDATE sync_runs
               SET geocoded_count = ?,
                   ungeocoded_count = ?,
                   geocode_failed_count = ?,
                   geocode_fail_rate = ?
             WHERE id = ?
            """,
            (active_geo, active_ungeo, remaining_failures, fail_rate, latest_run_id),
        )

    def refresh_latest_run_geo_counts(self) -> None:
        """일괄 단건 지오코딩 종료 후 최신 완료 회차 통계를 1회만 재집계한다."""
        with self._write_lock:
            conn = self._connect(autocommit=True)
            try:
                with self._write_transaction(conn):
                    self._refresh_latest_run_geo_counts_locked(conn)
            finally:
                conn.close()
                self._invalidate_overview_cache()

    @classmethod
    def _resolve_latest_failure_for_store_locked(
        cls,
        conn: sqlite3.Connection,
        store_id: str,
        *,
        refresh_run_summary: bool = True,
    ) -> None:
        """최신 완료 회차의 지오코딩 실패 목록에서 해당 store_id를 안전하게 해소(제거)한다.

        failure_ref_run_id로 과거 회차와 공유 중일 때는 과거 회차 이력을 훼손하지 않도록
        최신 회차 전용 행으로 복사(copy-on-write)한 뒤 해당 매장을 제거한다.
        """
        latest_run = conn.execute(
            """
            SELECT id, total_count, failure_ref_run_id, failures_pruned
              FROM sync_runs
             WHERE status IN ('success', 'no_change')
             ORDER BY id DESC
             LIMIT 1
            """
        ).fetchone()
        if latest_run is None or latest_run["failures_pruned"]:
            return

        latest_run_id = int(latest_run["id"])
        ref_run_id = (
            int(latest_run["failure_ref_run_id"])
            if latest_run["failure_ref_run_id"] is not None
            else None
        )
        source_run_id = ref_run_id if ref_run_id is not None else latest_run_id

        exists = conn.execute(
            "SELECT 1 FROM geocode_failures WHERE run_id = ? AND store_id = ? LIMIT 1",
            (source_run_id, store_id),
        ).fetchone()
        if exists is None:
            return

        if ref_run_id is not None:
            # 참조 공유 중이면 해당 store_id를 제외한 실패 목록을 최신 회차로 복제 분리
            conn.execute(
                """
                INSERT INTO geocode_failures (
                    run_id, store_id, source_seq_no, sigungu, name, category,
                    address, reason_code, reason_detail, attempted_queries, occurred_at
                )
                SELECT ?, store_id, source_seq_no, sigungu, name, category,
                       address, reason_code, reason_detail, attempted_queries, occurred_at
                  FROM geocode_failures
                 WHERE run_id = ?
                   AND store_id != ?
                """,
                (latest_run_id, source_run_id, store_id),
            )
            conn.execute(
                "UPDATE sync_runs SET failure_ref_run_id = NULL WHERE id = ?",
                (latest_run_id,),
            )
        else:
            # 다른 회차가 최신 회차를 참조 중일 가능성은 없지만(항상 id < run_id 참조), 안전 삭제
            conn.execute(
                "DELETE FROM geocode_failures WHERE run_id = ? AND store_id = ?",
                (latest_run_id, store_id),
            )

        if refresh_run_summary:
            cls._refresh_latest_run_geo_counts_locked(conn, latest_run_id=latest_run_id)

    @classmethod
    def _reopen_latest_failure_for_store_locked(
        cls,
        conn: sqlite3.Connection,
        store_row: sqlite3.Row,
        *,
        reason_code: str,
        reason_detail: str,
        occurred_at: str,
    ) -> None:
        """수동 좌표 해제 등으로 미확인 상태로 되돌아간 활성 매장을 최신 완료 회차 실패 목록에 복원한다."""
        latest_run = conn.execute(
            """
            SELECT id, failure_ref_run_id, failures_pruned
              FROM sync_runs
             WHERE status IN ('success', 'no_change')
             ORDER BY id DESC
             LIMIT 1
            """
        ).fetchone()
        if latest_run is None or latest_run["failures_pruned"]:
            return

        latest_run_id = int(latest_run["id"])
        ref_run_id = (
            int(latest_run["failure_ref_run_id"])
            if latest_run["failure_ref_run_id"] is not None
            else None
        )
        source_run_id = ref_run_id if ref_run_id is not None else latest_run_id
        store_id = str(store_row["id"])

        if ref_run_id is not None:
            # 참조 공유 중이면 과거 회차 이력 보존을 위해 최신 회차 전용으로 복제 분리
            conn.execute(
                """
                INSERT INTO geocode_failures (
                    run_id, store_id, source_seq_no, sigungu, name, category,
                    address, reason_code, reason_detail, attempted_queries, occurred_at
                )
                SELECT ?, store_id, source_seq_no, sigungu, name, category,
                       address, reason_code, reason_detail, attempted_queries, occurred_at
                  FROM geocode_failures
                 WHERE run_id = ?
                """,
                (latest_run_id, source_run_id),
            )
            conn.execute(
                "UPDATE sync_runs SET failure_ref_run_id = NULL WHERE id = ?",
                (latest_run_id,),
            )

        exists = conn.execute(
            "SELECT 1 FROM geocode_failures WHERE run_id = ? AND store_id = ? LIMIT 1",
            (latest_run_id, store_id),
        ).fetchone()
        if exists is None:
            conn.execute(
                """
                INSERT INTO geocode_failures (
                    run_id, store_id, source_seq_no, sigungu, name, category,
                    address, reason_code, reason_detail, attempted_queries, occurred_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', ?)
                """,
                (
                    latest_run_id,
                    store_id,
                    int(store_row["source_seq_no"] or 0),
                    str(store_row["sigungu"]),
                    str(store_row["name"]),
                    str(store_row["category"]),
                    str(store_row["address"] or ""),
                    reason_code,
                    reason_detail,
                    occurred_at,
                ),
            )

        cls._refresh_latest_run_geo_counts_locked(conn, latest_run_id=latest_run_id)

    def set_manual_coordinate(
        self,
        store_id: str,
        latitude: float,
        longitude: float,
        *,
        memo: str = "",
        updated_by: str = "admin",
        now: Optional[datetime] = None,
    ) -> Optional[dict]:
        """매장에 수동 좌표를 영구 등록하고 마스터 및 최신 실패 이력에 즉시 반영한다."""
        ts = _now_kst_iso(now)
        lat = round(float(latitude), 6)
        lng = round(float(longitude), 6)
        cleaned_memo = (memo or "").strip()[:300]
        actor = (updated_by or "admin").strip()[:64] or "admin"
        matched_label = cleaned_memo if cleaned_memo else "수동 지정"

        with self._write_lock:
            conn = self._connect(autocommit=True)
            try:
                with self._write_transaction(conn):
                    exists = conn.execute(
                        "SELECT id FROM stores_master WHERE id = ?",
                        (store_id,),
                    ).fetchone()
                    if exists is None:
                        return None

                    conn.execute(
                        """
                        INSERT INTO manual_coordinates (
                            store_id, latitude, longitude, memo, updated_by, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?)
                        ON CONFLICT(store_id) DO UPDATE SET
                            latitude = excluded.latitude,
                            longitude = excluded.longitude,
                            memo = excluded.memo,
                            updated_by = excluded.updated_by,
                            updated_at = excluded.updated_at
                        """,
                        (store_id, lat, lng, cleaned_memo, actor, ts),
                    )
                    conn.execute(
                        """
                        UPDATE stores_master
                           SET latitude = ?,
                               longitude = ?,
                               geocode_status = 'geocoded',
                               geocode_stage = 'manual',
                               geocode_matched_query = ?,
                               geocode_fail_reason_code = NULL,
                               geocode_fail_reason_detail = NULL,
                               last_updated_at = ?
                         WHERE id = ?
                        """,
                        (lat, lng, matched_label, ts, store_id),
                    )
                    self._resolve_latest_failure_for_store_locked(conn, store_id)
            finally:
                conn.close()
                self._invalidate_overview_cache()
        return self.get_store_detail(store_id)

    def clear_manual_coordinate(
        self,
        store_id: str,
        *,
        now: Optional[datetime] = None,
    ) -> Optional[dict]:
        """매장의 수동 좌표 지정을 해제한다. 수동 단계로 적용 중이던 좌표도 미확인 상태로 전환한다."""
        ts = _now_kst_iso(now)
        fail_detail = "수동 지정 좌표가 해제되었습니다. 자동 재시도 또는 다음 수집에서 재변환됩니다."
        with self._write_lock:
            conn = self._connect(autocommit=True)
            try:
                with self._write_transaction(conn):
                    row = conn.execute(
                        """
                        SELECT id, source_seq_no, sigungu, name, category, address, status, geocode_stage
                          FROM stores_master
                         WHERE id = ?
                        """,
                        (store_id,),
                    ).fetchone()
                    if row is None:
                        return None

                    conn.execute(
                        "DELETE FROM manual_coordinates WHERE store_id = ?",
                        (store_id,),
                    )
                    if row["geocode_stage"] == "manual":
                        conn.execute(
                            """
                            UPDATE stores_master
                               SET latitude = NULL,
                                   longitude = NULL,
                                   geocode_status = 'failed',
                                   geocode_stage = 'manual_cleared',
                                   geocode_matched_query = NULL,
                                   geocode_fail_reason_code = ?,
                                   geocode_fail_reason_detail = ?,
                                   last_updated_at = ?
                             WHERE id = ?
                            """,
                            (FAIL_REASON_NO_RESULT, fail_detail, ts, store_id),
                        )
                        if row["status"] == "active":
                            self._reopen_latest_failure_for_store_locked(
                                conn,
                                row,
                                reason_code=FAIL_REASON_NO_RESULT,
                                reason_detail=fail_detail,
                                occurred_at=ts,
                            )
            finally:
                conn.close()
                self._invalidate_overview_cache()
        return self.get_store_detail(store_id)

    def apply_single_geocode_result(
        self,
        store_id: str,
        result: GeocodeResult,
        *,
        now: Optional[datetime] = None,
        return_detail: bool = True,
        refresh_run_summary: bool = True,
    ) -> Optional[dict]:
        """단건 지오코딩 재시도 또는 커스텀 쿼리 검색 성공 좌표를 즉시 마스터에 반영한다."""
        if result.latitude is None or result.longitude is None:
            return self.get_store_detail(store_id) if return_detail else None
        ts = _now_kst_iso(now)
        lat = round(float(result.latitude), 6)
        lng = round(float(result.longitude), 6)
        stage = result.stage or "single_retry"
        matched_query = result.matched_query

        with self._write_lock:
            conn = self._connect(autocommit=True)
            try:
                with self._write_transaction(conn):
                    exists = conn.execute(
                        "SELECT id FROM stores_master WHERE id = ?",
                        (store_id,),
                    ).fetchone()
                    if exists is None:
                        return None

                    # 자동/커스텀 검색으로 명시 덮어쓰기 시 기존 수동 override 해제
                    conn.execute(
                        "DELETE FROM manual_coordinates WHERE store_id = ?",
                        (store_id,),
                    )
                    conn.execute(
                        """
                        UPDATE stores_master
                           SET latitude = ?,
                               longitude = ?,
                               geocode_status = 'geocoded',
                               geocode_stage = ?,
                               geocode_matched_query = ?,
                               geocode_fail_reason_code = NULL,
                               geocode_fail_reason_detail = NULL,
                               last_updated_at = ?
                         WHERE id = ?
                        """,
                        (lat, lng, stage, matched_query, ts, store_id),
                    )
                    self._resolve_latest_failure_for_store_locked(
                        conn,
                        store_id,
                        refresh_run_summary=refresh_run_summary,
                    )
            finally:
                conn.close()
                self._invalidate_overview_cache()
        return self.get_store_detail(store_id) if return_detail else None

    def apply_batch_geocode_results(
        self,
        results: list[tuple[str, GeocodeResult]],
        *,
        now: Optional[datetime] = None,
    ) -> int:
        """일괄 지오코딩 성공 결과를 단일 트랜잭션으로 마스터·실패 이력·회차 통계에 원자적 반영한다."""
        if not results:
            return 0
        ts = _now_kst_iso(now)
        applied_count = 0

        with self._write_lock:
            conn = self._connect(autocommit=True)
            try:
                with self._write_transaction(conn):
                    for store_id, result in results:
                        if result.latitude is None or result.longitude is None:
                            continue
                        exists = conn.execute(
                            "SELECT id FROM stores_master WHERE id = ?",
                            (store_id,),
                        ).fetchone()
                        if exists is None:
                            continue

                        lat = round(float(result.latitude), 6)
                        lng = round(float(result.longitude), 6)
                        stage = result.stage or "single_retry"
                        matched_query = result.matched_query

                        conn.execute(
                            "DELETE FROM manual_coordinates WHERE store_id = ?",
                            (store_id,),
                        )
                        conn.execute(
                            """
                            UPDATE stores_master
                               SET latitude = ?,
                                   longitude = ?,
                                   geocode_status = 'geocoded',
                                   geocode_stage = ?,
                                   geocode_matched_query = ?,
                                   geocode_fail_reason_code = NULL,
                                   geocode_fail_reason_detail = NULL,
                                   last_updated_at = ?
                             WHERE id = ?
                            """,
                            (lat, lng, stage, matched_query, ts, store_id),
                        )
                        self._resolve_latest_failure_for_store_locked(
                            conn,
                            store_id,
                            refresh_run_summary=False,
                        )
                        applied_count += 1

                    if applied_count > 0:
                        self._refresh_latest_run_geo_counts_locked(conn)
            finally:
                conn.close()
                self._invalidate_overview_cache()
        return applied_count

    def get_normalized_stores_with_status(
        self,
        store_ids: list[str],
    ) -> dict[str, tuple[NormalizedStore, str]]:
        """지정한 매장 ID 목록의 (NormalizedStore, status)를 청크 단위로 일괄 조회한다."""
        if not store_ids:
            return {}
        unique_ids = list(dict.fromkeys(store_ids))
        result: dict[str, tuple[NormalizedStore, str]] = {}
        conn = self._connect()
        try:
            for offset in range(0, len(unique_ids), 500):
                batch_ids = unique_ids[offset : offset + 500]
                placeholders = ",".join("?" for _ in batch_ids)
                rows = conn.execute(
                    f"SELECT * FROM stores_master WHERE id IN ({placeholders})",
                    batch_ids,
                ).fetchall()
                for row in rows:
                    store = NormalizedStore(
                        id=str(row["id"]),
                        source_seq_no=int(row["source_seq_no"] or 0),
                        name=str(row["name"]),
                        category=str(row["category"]),
                        raw_category=str(row["raw_category"] or ""),
                        sigungu=str(row["sigungu"]),
                        address=str(row["address"] or ""),
                        phone=row["phone"],
                        latitude=row["latitude"],
                        longitude=row["longitude"],
                    )
                    result[store.id] = (store, str(row["status"]))
            return result
        finally:
            conn.close()

    def get_store_status(self, store_id: str) -> Optional[str]:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT status FROM stores_master WHERE id = ?",
                (store_id,),
            ).fetchone()
            return str(row["status"]) if row is not None else None
        finally:
            conn.close()

    def get_normalized_store(self, store_id: str) -> Optional[NormalizedStore]:
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT * FROM stores_master WHERE id = ?",
                (store_id,),
            ).fetchone()
            if row is None:
                return None
            return NormalizedStore(
                id=str(row["id"]),
                source_seq_no=int(row["source_seq_no"] or 0),
                name=str(row["name"]),
                category=str(row["category"]),
                raw_category=str(row["raw_category"] or ""),
                sigungu=str(row["sigungu"]),
                address=str(row["address"] or ""),
                phone=row["phone"],
                latitude=row["latitude"],
                longitude=row["longitude"],
            )
        finally:
            conn.close()

    def list_active_normalized_stores(self) -> list[NormalizedStore]:
        """현재 active 상태의 모든 매장을 번들 즉시 재빌드용 NormalizedStore 리스트로 반환한다."""
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT id, source_seq_no, name, category, raw_category,
                       sigungu, address, phone, latitude, longitude
                  FROM stores_master
                 WHERE status = 'active'
                 ORDER BY sigungu ASC, name ASC, id ASC
                """
            ).fetchall()
            return [
                NormalizedStore(
                    id=str(row["id"]),
                    source_seq_no=int(row["source_seq_no"] or 0),
                    name=str(row["name"]),
                    category=str(row["category"]),
                    raw_category=str(row["raw_category"] or ""),
                    sigungu=str(row["sigungu"]),
                    address=str(row["address"] or ""),
                    phone=row["phone"],
                    latitude=row["latitude"],
                    longitude=row["longitude"],
                )
                for row in rows
            ]
        finally:
            conn.close()

    def _resolve_failure_run_id(
        self,
        conn: sqlite3.Connection,
        run_id: Optional[int],
    ) -> Optional[int]:
        if run_id is not None:
            return int(run_id)
        row = conn.execute(
            """
            SELECT id
              FROM sync_runs
             WHERE status IN ('success', 'no_change')
             ORDER BY id DESC
             LIMIT 1
            """
        ).fetchone()
        return int(row["id"]) if row else None

    def list_geocode_failures(
        self,
        *,
        run_id: Optional[int] = None,
        reason_code: Optional[str] = None,
        sigungu: Optional[str] = None,
        q: Optional[str] = None,
        exclude_online_url: bool = False,
        page: int = 1,
        page_size: int = 50,
        _enforce_page_limit: bool = True,
    ) -> dict:
        page = max(1, int(page))
        if _enforce_page_limit:
            page_size = max(1, min(200, int(page_size)))
        else:
            page_size = max(1, int(page_size))
        offset = (page - 1) * page_size

        conn = self._connect(autocommit=True)
        try:
            with self._read_transaction(conn):
                target_run_id = self._resolve_failure_run_id(conn, run_id)
                if target_run_id is None:
                    return {
                        "runId": None,
                        "run": None,
                        "failuresPruned": False,
                        "summaryByReason": [],
                        "items": [],
                        "total": 0,
                        "page": page,
                        "pageSize": page_size,
                    }

                run_row = conn.execute(
                    "SELECT * FROM sync_runs WHERE id = ?",
                    (target_run_id,),
                ).fetchone()

                if run_row is not None and run_row["failures_pruned"]:
                    return {
                        "runId": target_run_id,
                        "run": self._serialize_run(run_row),
                        "failuresPruned": True,
                        "summaryByReason": [],
                        "items": [],
                        "total": 0,
                        "page": page,
                        "pageSize": page_size,
                    }

                source_run_id = (
                    int(run_row["failure_ref_run_id"])
                    if run_row is not None and run_row["failure_ref_run_id"] is not None
                    else target_run_id
                )

                summary_rows = conn.execute(
                    """
                    SELECT reason_code, COUNT(*) AS cnt
                      FROM geocode_failures
                     WHERE run_id = ?
                     GROUP BY reason_code
                     ORDER BY cnt DESC, reason_code ASC
                    """,
                    (source_run_id,),
                ).fetchall()
                summary = [
                    {
                        "reasonCode": sr["reason_code"],
                        "reasonLabel": FAIL_REASON_LABELS.get(sr["reason_code"], sr["reason_code"]),
                        "count": int(sr["cnt"]),
                    }
                    for sr in summary_rows
                ]

                where_clauses = ["run_id = ?"]
                params: list = [source_run_id]

                if reason_code and reason_code.strip():
                    where_clauses.append("reason_code = ?")
                    params.append(reason_code.strip())
                elif exclude_online_url:
                    where_clauses.append("reason_code != ?")
                    params.append(FAIL_REASON_ONLINE_URL)
                if sigungu and sigungu.strip():
                    where_clauses.append("sigungu = ?")
                    params.append(sigungu.strip())

                keyword = (q or "").strip()
                if keyword:
                    like = f"%{_escape_like(keyword)}%"
                    where_clauses.append(
                        "(name LIKE ? ESCAPE '\\' OR address LIKE ? ESCAPE '\\' OR sigungu LIKE ? ESCAPE '\\' OR reason_detail LIKE ? ESCAPE '\\' OR store_id LIKE ? ESCAPE '\\')"
                    )
                    params.extend([like, like, like, like, like])

                where_sql = " AND ".join(where_clauses)
                total = int(
                    conn.execute(
                        f"SELECT COUNT(*) FROM geocode_failures WHERE {where_sql}",
                        params,
                    ).fetchone()[0]
                )
                rows = conn.execute(
                    f"""
                    SELECT *
                      FROM geocode_failures
                     WHERE {where_sql}
                     ORDER BY reason_code ASC, sigungu ASC, name ASC
                     LIMIT ? OFFSET ?
                    """,
                    [*params, page_size, offset],
                ).fetchall()

                items = []
                for r in rows:
                    try:
                        attempted = json.loads(r["attempted_queries"] or "[]")
                    except json.JSONDecodeError:
                        attempted = []
                    rcode = r["reason_code"]
                    items.append(
                        {
                            "id": r["id"],
                            "runId": target_run_id,
                            "storeId": r["store_id"],
                            "sourceSeqNo": r["source_seq_no"],
                            "sigungu": r["sigungu"],
                            "name": r["name"],
                            "category": r["category"],
                            "categoryName": _category_display_name(r["category"]),
                            "address": r["address"],
                            "reasonCode": rcode,
                            "reasonLabel": FAIL_REASON_LABELS.get(rcode, rcode),
                            "reasonDetail": r["reason_detail"],
                            "attemptedQueries": attempted,
                            "occurredAt": r["occurred_at"],
                        }
                    )

                return {
                    "runId": target_run_id,
                    "run": self._serialize_run(run_row) if run_row else None,
                    "failuresPruned": False,
                    "summaryByReason": summary,
                    "items": items,
                    "total": total,
                    "page": page,
                    "pageSize": page_size,
                }
        finally:
            conn.close()

    def iter_geocode_failures_csv_chunks(
        self,
        *,
        run_id: Optional[int] = None,
        reason_code: Optional[str] = None,
        sigungu: Optional[str] = None,
        q: Optional[str] = None,
        exclude_online_url: bool = False,
        batch_size: int = 500,
    ) -> tuple[Optional[int], _GeocodeFailuresCsvStream]:
        """지오코딩 실패 목록을 단일 WAL 스냅샷 커서 청크 단위(UTF-8 BOM)로 스트리밍 생성한다."""
        chunk_rows = max(50, int(batch_size))
        conn = self._connect(autocommit=True)
        try:
            # 메타 조회(sync_runs)와 데이터 커서(geocode_failures)를 동일 WAL 읽기 트랜잭션으로 고정해 TOCTOU 차단
            conn.execute("BEGIN DEFERRED")
            target_run_id = self._resolve_failure_run_id(conn, run_id)
            if target_run_id is None:
                if conn.in_transaction:
                    conn.execute("COMMIT")
                conn.close()
                return None, _GeocodeFailuresCsvStream(
                    conn=None,
                    cursor=None,
                    target_run_id=None,
                    chunk_rows=chunk_rows,
                )

            run_row = conn.execute(
                "SELECT * FROM sync_runs WHERE id = ?",
                (target_run_id,),
            ).fetchone()
            pruned = bool(run_row is not None and run_row["failures_pruned"])
            if pruned:
                if conn.in_transaction:
                    conn.execute("COMMIT")
                conn.close()
                return target_run_id, _GeocodeFailuresCsvStream(
                    conn=None,
                    cursor=None,
                    target_run_id=target_run_id,
                    chunk_rows=chunk_rows,
                )

            source_run_id = (
                int(run_row["failure_ref_run_id"])
                if run_row is not None and run_row["failure_ref_run_id"] is not None
                else target_run_id
            )
            where_clauses = ["run_id = ?"]
            params: list = [source_run_id]
            if reason_code and reason_code.strip():
                where_clauses.append("reason_code = ?")
                params.append(reason_code.strip())
            elif exclude_online_url:
                where_clauses.append("reason_code != ?")
                params.append(FAIL_REASON_ONLINE_URL)
            if sigungu and sigungu.strip():
                where_clauses.append("sigungu = ?")
                params.append(sigungu.strip())
            keyword = (q or "").strip()
            if keyword:
                like = f"%{_escape_like(keyword)}%"
                where_clauses.append(
                    "(name LIKE ? ESCAPE '\\' OR address LIKE ? ESCAPE '\\' OR sigungu LIKE ? ESCAPE '\\' OR reason_detail LIKE ? ESCAPE '\\' OR store_id LIKE ? ESCAPE '\\')"
                )
                params.extend([like, like, like, like, like])

            where_sql = " AND ".join(where_clauses)
            cursor = conn.execute(
                f"""
                SELECT store_id, source_seq_no, sigungu, name, category, address,
                       reason_code, reason_detail, attempted_queries, occurred_at
                  FROM geocode_failures
                 WHERE {where_sql}
                 ORDER BY reason_code ASC, sigungu ASC, name ASC
                """,
                params,
            )
            stream = _GeocodeFailuresCsvStream(
                conn=conn,
                cursor=cursor,
                target_run_id=target_run_id,
                chunk_rows=chunk_rows,
            )
            return target_run_id, stream
        except Exception:
            try:
                if conn.in_transaction:
                    conn.execute("COMMIT")
            except Exception:
                pass
            conn.close()
            raise

    @contextmanager
    def open_geocode_failures_csv_stream(
        self,
        *,
        run_id: Optional[int] = None,
        reason_code: Optional[str] = None,
        sigungu: Optional[str] = None,
        q: Optional[str] = None,
        exclude_online_url: bool = False,
        batch_size: int = 500,
    ) -> Iterator[tuple[Optional[int], _GeocodeFailuresCsvStream]]:
        """CSV 스트림을 컨텍스트 매니저로 열어 미시작·중단 예외 시에도 커넥션 누수를 원천 차단한다."""
        target_run_id, stream = self.iter_geocode_failures_csv_chunks(
            run_id=run_id,
            reason_code=reason_code,
            sigungu=sigungu,
            q=q,
            exclude_online_url=exclude_online_url,
            batch_size=batch_size,
        )
        try:
            yield target_run_id, stream
        finally:
            stream.close()

    def export_geocode_failures_csv(
        self,
        *,
        run_id: Optional[int] = None,
        reason_code: Optional[str] = None,
        sigungu: Optional[str] = None,
        q: Optional[str] = None,
        exclude_online_url: bool = False,
    ) -> tuple[Optional[int], str]:
        """지오코딩 실패 목록을 UTF-8 BOM CSV 문자열로 내보낸다."""
        with self.open_geocode_failures_csv_stream(
            run_id=run_id,
            reason_code=reason_code,
            sigungu=sigungu,
            q=q,
            exclude_online_url=exclude_online_url,
        ) as (target_run_id, chunks):
            raw = b"".join(chunks)
            return target_run_id, raw.decode("utf-8")
