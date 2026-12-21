"""백그라운드 주기 수집·지오코딩·번들 갱신 스케줄러 및 notify-server 알림 연동."""

from __future__ import annotations

import inspect
import logging
import os
import sqlite3
import threading
import time
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import IO, TYPE_CHECKING, Callable, Optional

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None  # type: ignore[assignment]

try:
    import msvcrt
except ImportError:  # POSIX
    msvcrt = None  # type: ignore[assignment]

from pipeline.builder import (
    DATA_FILE_NAME,
    KST,
    MANIFEST_FILE_NAME,
    BuildArtifact,
    build_atomic_bundle,
    load_existing_manifest,
    load_existing_stores,
)
from pipeline.geocoder import GeocoderError, GeocodeStats, NoOpGeocoderClient, StoreGeocoder
from pipeline.jge_fetcher import JgeFetcher, JgeFetchError
from pipeline.normalizer import NormalizedStore, normalize_records
from pipeline.notifier import BaseNotifier, NoOpNotifier

if TYPE_CHECKING:
    from pipeline.history_store import HistoryStore

logger = logging.getLogger(__name__)


DEFAULT_MIN_RETENTION_RATIO = 0.70


def load_min_retention_ratio_from_env(default: float = DEFAULT_MIN_RETENTION_RATIO) -> float:
    """MIN_RETENTION_RATIO 환경변수를 안전하게 로드한다(0.0 ~ 1.0 범위 클램프)."""
    raw = os.getenv("MIN_RETENTION_RATIO")
    if raw is None or not raw.strip():
        return default
    try:
        val = float(raw.strip())
    except ValueError:
        return default
    return max(0.0, min(1.0, val))


class SyncAlreadyRunningError(RuntimeError):
    """다른 프로세스(예: 서버 스케줄러 또는 수동 CLI)에서 이미 데이터 수집이 진행 중일 때 발생한다."""


class SyncProcessLock:
    """서버 스케줄러와 수동 CLI(docker exec) 간 동시 실행 충돌을 막는 파일 기반 비블로킹 프로세스 락."""

    def __init__(self, lock_path: Path) -> None:
        self.lock_path = lock_path
        self._fp: Optional[IO[bytes]] = None

    @classmethod
    def is_locked(cls, lock_path: Path) -> bool:
        """다른 프로세스가 현재 락을 점유 중인지 비블로킹으로 확인한다."""
        if not lock_path.exists():
            return False
        probe = cls(lock_path)
        try:
            probe.acquire(retry_attempts=1)
        except SyncAlreadyRunningError:
            return True
        except OSError:
            return False
        else:
            probe.release()
            return False

    def acquire(self, *, retry_attempts: int = 3, retry_delay: float = 0.05) -> None:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        attempts = max(1, int(retry_attempts))
        delay = max(0.0, float(retry_delay))
        last_exc: Optional[OSError] = None
        for attempt in range(attempts):
            fp = self.lock_path.open("a+b")
            try:
                if fcntl is not None:
                    fcntl.flock(fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                elif msvcrt is not None:
                    # 파일이 비어 있을 때만 1바이트를 1회 초기화해 무한 '0' 누적을 방지
                    if os.fstat(fp.fileno()).st_size == 0:
                        fp.write(b"0")
                        fp.flush()
                    fp.seek(0)
                    msvcrt.locking(fp.fileno(), msvcrt.LK_NBLCK, 1)
                self._fp = fp
                return
            except OSError as exc:
                fp.close()
                last_exc = exc
                if attempt + 1 < attempts and delay > 0:
                    time.sleep(delay)
        raise SyncAlreadyRunningError(
            f"다른 프로세스에서 이미 데이터 수집이 진행 중입니다 (lock={self.lock_path})."
        ) from last_exc

    def release(self) -> None:
        if self._fp is None:
            return
        fp = self._fp
        self._fp = None
        try:
            if fcntl is not None:
                fcntl.flock(fp.fileno(), fcntl.LOCK_UN)
            elif msvcrt is not None:
                fp.seek(0)
                msvcrt.locking(fp.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        finally:
            try:
                fp.close()
            except OSError:
                pass

    def __enter__(self) -> "SyncProcessLock":
        self.acquire()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.release()


@dataclass(frozen=True)
class SyncRunOutcome:
    mode: str  # "initial" | "full"
    changed: bool
    added_count: int
    total_count: int
    geocoded_count: int
    ungeocoded_count: int
    version: str
    elapsed_seconds: float
    geocode_stats: GeocodeStats
    removed_count: int = 0
    updated_count: int = 0


@dataclass(frozen=True)
class SyncDispatchResult:
    """스케줄러 실행 결과 (락 경합 busy와 실제 수집 실패 failed를 명확히 구분)."""

    status: str  # "ok" | "busy" | "failed"
    outcome: Optional[SyncRunOutcome] = None


class SyncState:
    """/health 엔드포인트 및 스케줄러가 공유하는 스레드 안전 동기화 상태."""

    def __init__(
        self,
        public_dir: Path,
        history_store: Optional["HistoryStore"] = None,
    ) -> None:
        self._lock = threading.Lock()
        self._public_dir = public_dir
        self._history_store = history_store
        self._manifest_mtime_ns: Optional[int] = None
        self._sync_in_progress = False
        self._last_sync_at: Optional[str] = None
        self._last_sync_status: str = "idle"
        self._last_error: Optional[str] = None
        self._dataset_version: Optional[str] = None
        self._total_count: int = 0
        self._geocoded_count: int = 0
        self._ungeocoded_count: int = 0
        self._next_sync_at: Optional[str] = None
        self._interval_hours: float = 168.0
        self._geocoder_provider: str = "kakao"
        self._last_run_mode: Optional[str] = None
        self._last_run_elapsed_seconds: Optional[float] = None
        self._last_run_changed: Optional[bool] = None
        self._last_added_count: int = 0
        self._last_updated_count: int = 0
        self._last_removed_count: int = 0
        self._last_geocode_api_calls: int = 0
        self._last_geocode_cache_hits: int = 0
        self._last_geocode_failed: int = 0
        self._sync_phase: Optional[str] = None
        self._sync_processed: int = 0
        self._sync_total: int = 0
        self._sync_progress_detail: Optional[str] = None
        self._sync_started_monotonic: Optional[float] = None
        self._sync_phase_started_monotonic: Optional[float] = None
        self._refresh_from_disk_locked(initial=True)

    def _current_manifest_mtime_ns(self) -> Optional[int]:
        manifest_path = self._public_dir / MANIFEST_FILE_NAME
        try:
            return manifest_path.stat().st_mtime_ns
        except OSError:
            return None

    def _refresh_from_disk_locked(self, initial: bool = False) -> None:
        mtime_ns = self._current_manifest_mtime_ns()
        if mtime_ns is not None and (initial or mtime_ns != self._manifest_mtime_ns):
            existing = load_existing_manifest(self._public_dir)
            if existing:
                self._manifest_mtime_ns = mtime_ns
                self._dataset_version = existing.get("version")
                self._total_count = int(existing.get("totalCount", 0))
                self._geocoded_count = int(existing.get("geocodedCount", 0))
                self._ungeocoded_count = int(
                    existing.get("ungeocodedCount", max(0, self._total_count - self._geocoded_count))
                )
                manifest_generated_at = existing.get("generatedAt")
                if initial:
                    self._last_sync_at = manifest_generated_at
                    self._last_sync_status = "ready"
                elif self._last_sync_status == "idle":
                    self._last_sync_at = manifest_generated_at
                    self._last_sync_status = "ready"
                elif self._last_sync_status == "failed":
                    # 외부 CLI 등이 정상적으로 번들을 최신 갱신한 경우 failed 상태를 자동 복구
                    manifest_dt = BackgroundSyncScheduler._parse_kst_datetime(manifest_generated_at)
                    last_dt = BackgroundSyncScheduler._parse_kst_datetime(self._last_sync_at)
                    if manifest_dt is not None and (last_dt is None or manifest_dt >= last_dt):
                        self._last_sync_at = manifest_generated_at
                        self._last_sync_status = "ready"
                        self._last_error = None
                else:
                    # S-1: 이미 success/ready 상태여도 외부 CLI가 번들을 최신 갱신했다면 lastSyncAt 동기화
                    manifest_dt = BackgroundSyncScheduler._parse_kst_datetime(manifest_generated_at)
                    last_dt = BackgroundSyncScheduler._parse_kst_datetime(self._last_sync_at)
                    if manifest_dt is not None and (last_dt is None or manifest_dt > last_dt):
                        self._last_sync_at = manifest_generated_at

    def _refresh_external_state(self) -> None:
        """디스크 manifest 갱신을 반영하고, failed 상태 시 락 외부에서 경량 DB 조회로 외부 CLI 복구를 감지한다."""
        need_history_check = False
        with self._lock:
            if not self._sync_in_progress:
                self._refresh_from_disk_locked(initial=False)
                need_history_check = (
                    self._last_sync_status == "failed" and self._history_store is not None
                )

        if not need_history_check or self._history_store is None:
            return

        # H-3: SyncState._lock 외부에서 경량 단일 행 쿼리만 실행해 스레드 락 블로킹·전체 집계를 제거
        try:
            if hasattr(self._history_store, "get_latest_completed_run"):
                latest_completed = self._history_store.get_latest_completed_run()
            else:
                latest_completed = self._history_store.get_overview_stats().get("latestCompletedRun")
        except Exception:
            latest_completed = None
        if not latest_completed:
            return

        completed_at = latest_completed.get("finishedAt") or latest_completed.get("startedAt")
        completed_dt = BackgroundSyncScheduler._parse_kst_datetime(completed_at)
        if completed_dt is None:
            return

        with self._lock:
            if self._sync_in_progress or self._last_sync_status != "failed":
                return
            last_dt = BackgroundSyncScheduler._parse_kst_datetime(self._last_sync_at)
            if last_dt is None or completed_dt >= last_dt:
                self._last_sync_at = completed_at
                self._last_sync_status = "ready"
                self._last_error = None

    def set_schedule_meta(
        self,
        *,
        interval_hours: Optional[float] = None,
        geocoder_provider: Optional[str] = None,
    ) -> None:
        with self._lock:
            if interval_hours is not None:
                self._interval_hours = float(interval_hours)
            if geocoder_provider is not None:
                self._geocoder_provider = geocoder_provider

    def set_next_sync_at(self, next_at: Optional[datetime]) -> None:
        with self._lock:
            self._next_sync_at = (
                next_at.astimezone(KST).isoformat(timespec="seconds")
                if next_at is not None
                else None
            )

    def mark_started(self) -> None:
        with self._lock:
            self._sync_in_progress = True
            self._sync_phase = "starting"
            self._sync_processed = 0
            self._sync_total = 0
            self._sync_progress_detail = None
            now = time.monotonic()
            self._sync_started_monotonic = now
            self._sync_phase_started_monotonic = now

    def set_progress(
        self,
        phase: Optional[str],
        processed: int = 0,
        total: int = 0,
        detail: Optional[str] = None,
    ) -> None:
        """현재 진행 중인 수집·지오코딩 단계와 처리 건수를 스레드 안전하게 갱신한다."""
        with self._lock:
            if phase != self._sync_phase or self._sync_phase_started_monotonic is None:
                self._sync_phase_started_monotonic = time.monotonic()
            self._sync_phase = phase
            self._sync_processed = max(0, int(processed))
            self._sync_total = max(0, int(total))
            self._sync_progress_detail = detail

    def clear_in_progress(self) -> None:
        """락 경합(busy) 스킵 시 기존 상태·오류 플래그를 오염시키지 않고 진행 중 플래그만 해제한다."""
        with self._lock:
            self._sync_in_progress = False
            self._sync_phase = None
            self._sync_processed = 0
            self._sync_total = 0
            self._sync_progress_detail = None
            self._sync_started_monotonic = None
            self._sync_phase_started_monotonic = None

    def mark_succeeded(
        self,
        manifest: dict,
        outcome: Optional[SyncRunOutcome] = None,
    ) -> None:
        with self._lock:
            self._sync_in_progress = False
            self._sync_phase = None
            self._sync_processed = 0
            self._sync_total = 0
            self._sync_progress_detail = None
            self._sync_started_monotonic = None
            self._sync_phase_started_monotonic = None
            self._last_sync_at = datetime.now(KST).isoformat(timespec="seconds")
            self._last_sync_status = "success"
            self._last_error = None
            self._dataset_version = manifest.get("version")
            self._total_count = int(manifest.get("totalCount", 0))
            self._geocoded_count = int(manifest.get("geocodedCount", 0))
            self._ungeocoded_count = int(
                manifest.get(
                    "ungeocodedCount",
                    max(0, self._total_count - self._geocoded_count),
                )
            )
            self._manifest_mtime_ns = self._current_manifest_mtime_ns()
            if outcome is not None:
                self._last_run_mode = outcome.mode
                self._last_run_elapsed_seconds = round(outcome.elapsed_seconds, 2)
                self._last_run_changed = outcome.changed
                self._last_added_count = outcome.added_count
                self._last_updated_count = outcome.updated_count
                self._last_removed_count = outcome.removed_count
                self._last_geocode_api_calls = outcome.geocode_stats.api_calls
                self._last_geocode_cache_hits = outcome.geocode_stats.cache_hits
                self._last_geocode_failed = outcome.geocode_stats.failed

    def refresh_bundle_manifest(self, manifest: Optional[dict] = None) -> None:
        """수동 좌표 반영 등 즉시 번들 재빌드 직후 SyncState의 번들 통계를 즉시 동기화한다."""
        with self._lock:
            if manifest is not None:
                self._dataset_version = manifest.get("version")
                self._total_count = int(manifest.get("totalCount", 0))
                self._geocoded_count = int(manifest.get("geocodedCount", 0))
                self._ungeocoded_count = int(
                    manifest.get(
                        "ungeocodedCount",
                        max(0, self._total_count - self._geocoded_count),
                    )
                )
                self._manifest_mtime_ns = self._current_manifest_mtime_ns()
            else:
                self._manifest_mtime_ns = None
                self._refresh_from_disk_locked(initial=False)

    def mark_failed(self, error_message: str) -> None:
        with self._lock:
            self._sync_in_progress = False
            self._sync_phase = None
            self._sync_processed = 0
            self._sync_total = 0
            self._sync_progress_detail = None
            self._sync_started_monotonic = None
            self._sync_phase_started_monotonic = None
            self._last_sync_at = datetime.now(KST).isoformat(timespec="seconds")
            self._last_sync_status = "failed"
            self._last_error = error_message

    def snapshot(self) -> dict:
        self._refresh_external_state()
        with self._lock:
            return {
                "syncInProgress": self._sync_in_progress,
                "lastSyncAt": self._last_sync_at,
                "lastSyncStatus": self._last_sync_status,
                "lastError": self._last_error,
                "datasetVersion": self._dataset_version,
                "totalCount": self._total_count,
                "geocodedCount": self._geocoded_count,
            }

    def admin_snapshot(self) -> dict:
        self._refresh_external_state()
        with self._lock:
            return {
                "syncInProgress": self._sync_in_progress,
                "lastSyncAt": self._last_sync_at,
                "lastSyncStatus": self._last_sync_status,
                "lastError": self._last_error,
                "datasetVersion": self._dataset_version,
                "totalCount": self._total_count,
                "geocodedCount": self._geocoded_count,
                "ungeocodedCount": self._ungeocoded_count,
                "nextSyncAt": self._next_sync_at,
                "intervalHours": self._interval_hours,
                "geocoderProvider": self._geocoder_provider,
                "lastRunMode": self._last_run_mode,
                "lastRunElapsedSeconds": self._last_run_elapsed_seconds,
                "lastRunChanged": self._last_run_changed,
                "lastAddedCount": self._last_added_count,
                "lastUpdatedCount": self._last_updated_count,
                "lastRemovedCount": self._last_removed_count,
                "lastGeocodeApiCalls": self._last_geocode_api_calls,
                "lastGeocodeCacheHits": self._last_geocode_cache_hits,
                "lastGeocodeFailed": self._last_geocode_failed,
                "syncPhase": self._sync_phase,
                "syncProcessed": self._sync_processed,
                "syncTotal": self._sync_total,
                "syncProgressDetail": self._sync_progress_detail,
                "syncElapsedSeconds": (
                    round(time.monotonic() - self._sync_started_monotonic, 1)
                    if self._sync_in_progress and self._sync_started_monotonic is not None
                    else None
                ),
                "syncPhaseElapsedSeconds": (
                    round(time.monotonic() - self._sync_phase_started_monotonic, 1)
                    if self._sync_in_progress and self._sync_phase_started_monotonic is not None
                    else None
                ),
            }


def _store_fingerprint(s: NormalizedStore) -> tuple:
    """단일 가맹점 내용 변동(추가·삭제·분류·주소·좌표) 비교용 튜플 지문."""
    return (
        s.id,
        s.name,
        s.category,
        s.raw_category,
        s.sigungu,
        s.address,
        s.phone,
        s.latitude,
        s.longitude,
    )


def _stores_fingerprint(stores: list[NormalizedStore]) -> set[tuple]:
    """실제 데이터 내용 변동(추가·삭제·분류·주소·좌표) 비교용 지문 집합."""
    return {_store_fingerprint(s) for s in stores}


def execute_sync(
    fetcher: JgeFetcher,
    geocoder: StoreGeocoder,
    public_dir: Path,
    notifier: Optional[BaseNotifier] = None,
    notify_on_success: bool = True,
    geocode_fail_rate_threshold: float = 0.10,
    max_pages: Optional[int] = None,
    min_retention_ratio: float = DEFAULT_MIN_RETENTION_RATIO,
    history_store: Optional["HistoryStore"] = None,
    trigger_source: str = "scheduler",
    use_process_lock: bool = True,
    progress_callback: Optional[Callable[[str, int, int, Optional[str]], None]] = None,
) -> SyncRunOutcome:
    """공식 12개 카테고리 전체 수집 -> 정규화 -> 지오코딩 -> 원자적 번들 생성 -> 알림 발송을 수행한다."""
    lock_ctx = (
        SyncProcessLock(public_dir.parent / ".sync.lock")
        if use_process_lock
        else nullcontext()
    )
    with lock_ctx:
        return _execute_sync_locked(
            fetcher=fetcher,
            geocoder=geocoder,
            public_dir=public_dir,
            notifier=notifier,
            notify_on_success=notify_on_success,
            geocode_fail_rate_threshold=geocode_fail_rate_threshold,
            max_pages=max_pages,
            min_retention_ratio=min_retention_ratio,
            history_store=history_store,
            trigger_source=trigger_source,
            progress_callback=progress_callback,
        )


def _complete_history_run_safely(
    history_store: "HistoryStore",
    run_id: int,
    *,
    notifier: BaseNotifier,
    mode: str,
    version: str,
    max_attempts: int = 3,
    retry_delay_seconds: float = 0.5,
    **kwargs,
) -> bool:
    """이력 DB 완료 기록을 SQLite 일시 잠금 재시도와 함께 수행하고, 이미 배포된 번들을 실패로 덮어쓰지 않도록 격리한다."""
    attempts = max(1, int(max_attempts))
    final_exc: Optional[Exception] = None
    for attempt in range(1, attempts + 1):
        try:
            history_store.complete_run(run_id, version=version, **kwargs)
            return True
        except sqlite3.OperationalError as exc:
            final_exc = exc
            if attempt < attempts:
                delay = retry_delay_seconds * (2 ** (attempt - 1))
                logger.warning(
                    "이력 DB 완료 기록 일시 오류 (시도 %d/%d, run_id=%d): %s — %.1f초 후 재시도",
                    attempt,
                    attempts,
                    run_id,
                    exc,
                    delay,
                )
                time.sleep(delay)
                continue
            logger.exception(
                "번들 반영은 완료되었으나 이력 DB 완료 기록에 최종 실패했습니다 (run_id=%d, version=%s): %s",
                run_id,
                version,
                exc,
            )
            break
        except Exception as exc:
            final_exc = exc
            logger.exception(
                "번들 반영은 완료되었으나 이력 DB 완료 기록 중 예외가 발생했습니다 (run_id=%d, version=%s): %s",
                run_id,
                version,
                exc,
            )
            break

    if final_exc is not None:
        # running 고아 회차로 남아 10초 뒤 외부 비정상 종료로 오표시되는 것을 막기 위해 단건 폴백 기록을 시도한다.
        try:
            history_store.fail_run(
                run_id,
                error_type=type(final_exc).__name__,
                error_message=(
                    f"번들({version}) 배포는 완료되었으나 이력 DB 완료 기록에 실패했습니다: {final_exc}"
                ),
                elapsed_seconds=float(kwargs.get("elapsed_seconds", 0.0) or 0.0),
            )
        except Exception:
            logger.exception(
                "이력 DB 완료 기록 실패 후 폴백 fail_run 기록에도 실패했습니다 (run_id=%d).",
                run_id,
            )
        try:
            notifier.notify_error(
                f"[전남학생교육수당 이력 DB 기록 경고]\n"
                f"모드: {_mode_label(mode)}\n"
                f"번들 버전: {version}\n"
                f"오류: {type(final_exc).__name__}: {final_exc}"
            )
        except Exception:
            logger.exception("이력 DB 기록 경고 알림 발송 중 추가 오류가 발생했습니다.")
    return False


def _execute_sync_locked(
    *,
    fetcher: JgeFetcher,
    geocoder: StoreGeocoder,
    public_dir: Path,
    notifier: Optional[BaseNotifier],
    notify_on_success: bool,
    geocode_fail_rate_threshold: float,
    max_pages: Optional[int],
    min_retention_ratio: float,
    history_store: Optional["HistoryStore"],
    trigger_source: str,
    progress_callback: Optional[Callable[[str, int, int, Optional[str]], None]] = None,
) -> SyncRunOutcome:
    started_at = time.monotonic()
    active_notifier = notifier or NoOpNotifier()

    existing_manifest = load_existing_manifest(public_dir)
    existing_stores = load_existing_stores(public_dir) if existing_manifest else []
    is_initial = existing_manifest is None or not existing_stores
    mode = "initial" if is_initial else "full"
    existing_version = (
        str(existing_manifest.get("version", "")) if existing_manifest else "none"
    )

    run_id: Optional[int] = None
    if history_store is not None:
        run_id = history_store.start_run(mode=mode, trigger_source=trigger_source)

    logger.info(
        "데이터 수집 시작 (모드=%s, 트리거=%s, 기존건수=%d, 기존버전=%s)",
        _mode_label(mode),
        trigger_source,
        len(existing_stores),
        existing_version or "none",
    )

    def _report_progress(
        phase: str,
        processed: int = 0,
        total: int = 0,
        detail: Optional[str] = None,
    ) -> None:
        if progress_callback is not None:
            try:
                progress_callback(phase, processed, total, detail)
            except Exception:
                pass

    try:
        _report_progress("fetching", 0, 0, "교육청(jge.go.kr) 사용처 목록 수집 중")
        raw_records = fetcher.fetch_full_with_categories(
            max_pages_per_category=max_pages
        )
        _report_progress("normalizing", len(raw_records), len(raw_records), "수집 데이터 정규화 중")
        normalized = normalize_records(raw_records)

        # 비정상 빈 수집 또는 기존 정상 데이터 대비 급감 시 기존 번들 덮어쓰기 차단
        if not normalized:
            raise JgeFetchError(
                "수집된 유효 가맹점이 0건이어서 기존 번들 보호를 위해 동기화를 중단합니다."
            )
        if (
            max_pages is None
            and len(existing_stores) >= 100
            and len(normalized) < int(len(existing_stores) * min_retention_ratio)
        ):
            raise JgeFetchError(
                f"수집 건수가 비정상 급감했습니다 "
                f"(기존={len(existing_stores):,}건 -> 신규={len(normalized):,}건). "
                f"기존 번들을 보호합니다."
            )
        source_total = getattr(fetcher, "last_source_total_count", None)
        if (
            max_pages is None
            and isinstance(source_total, int)
            and source_total >= 100
            and len(normalized) < int(source_total * min_retention_ratio)
        ):
            raise JgeFetchError(
                f"원본 전체 건수 대비 수집 건수가 비정상적으로 부족합니다 "
                f"(원본={source_total:,}건, 수집={len(normalized):,}건, 최소비율={min_retention_ratio:.0%}). "
                f"불완전 번들 배포를 차단합니다."
            )

        # 관리자 영구 수동 좌표 조회 (자동 수집 시 덮어쓰기 방지)
        manual_coordinates: dict[str, tuple[float, float]] = {}
        if history_store is not None and hasattr(history_store, "get_manual_coordinates_map"):
            raw_manual = history_store.get_manual_coordinates_map()
            for sid, info in raw_manual.items():
                manual_coordinates[sid] = (float(info["latitude"]), float(info["longitude"]))

        # 기존 좌표를 동일 ID·동일 주소 기준으로 재활용해 불필요한 API 재호출 방지
        prev_by_id = {s.id: s for s in existing_stores}
        for s in normalized:
            if s.id in manual_coordinates:
                s.latitude, s.longitude = manual_coordinates[s.id]
                continue
            prev = prev_by_id.get(s.id)
            if (
                prev
                and prev.address == s.address
                and prev.latitude is not None
                and prev.longitude is not None
            ):
                s.latitude = prev.latitude
                s.longitude = prev.longitude

        merged_stores = normalized
        new_ids = {s.id for s in merged_stores}
        added_ids = {sid for sid in new_ids if sid not in prev_by_id}
        removed_stores = [prev_by_id[sid] for sid in prev_by_id if sid not in new_ids]
        added_count = len(added_ids)
        removed_count = len(removed_stores)

        prev_total = len(existing_stores)
        prev_geocoded = int(existing_manifest.get("geocodedCount", 0)) if existing_manifest else 0

        # 지오코딩 실행 (신규/미좌표/실패 캐시 재시도 대상; 수동 좌표는 최우선 유지)
        _report_progress("geocoding", 0, len(merged_stores), "좌표 변환(지오코딩) 중")
        geo_sig = inspect.signature(geocoder.geocode_all)
        geo_kwargs: dict[str, object] = {}
        if "progress_callback" in geo_sig.parameters:
            geo_kwargs["progress_callback"] = lambda done, total: _report_progress(
                "geocoding", done, total, "좌표 변환(지오코딩) 중"
            )
        if "prune_stale" in geo_sig.parameters:
            geo_kwargs["prune_stale"] = max_pages is None
        if "manual_coordinates" in geo_sig.parameters and manual_coordinates:
            geo_kwargs["manual_coordinates"] = manual_coordinates
        geocode_stats = geocoder.geocode_all(merged_stores, **geo_kwargs)  # type: ignore[arg-type]

        # 실제 지오코더 활성 상태에서 대규모 수집 전건(100건 이상)의 좌표 변환이 0건이면 잘못된 번들 배포 차단
        if (
            not isinstance(geocoder.client, NoOpGeocoderClient)
            and len(merged_stores) >= 100
            and geocode_stats.succeeded == 0
        ):
            raise GeocoderError(
                f"전체 {len(merged_stores):,}건 중 좌표 변환 성공이 0건이어서 "
                f"좌표 미확인 번들 배포를 차단합니다."
            )

        # 정기 전체 재동기화 후에도 매장·카테고리·주소·좌표 변화가 전혀 없으면 번들 재빌드 생략
        if (
            not is_initial
            and existing_manifest is not None
            and existing_stores
            and _stores_fingerprint(merged_stores) == _stores_fingerprint(existing_stores)
        ):
            elapsed = time.monotonic() - started_at
            kept_version = str(existing_manifest.get("version", ""))
            kept_total = int(existing_manifest.get("totalCount", prev_total))
            kept_ungeocoded = int(
                existing_manifest.get("ungeocodedCount", max(0, kept_total - prev_geocoded))
            )
            if history_store is not None and run_id is not None:
                _complete_history_run_safely(
                    history_store,
                    run_id,
                    notifier=active_notifier,
                    mode=mode,
                    version=kept_version,
                    changed=False,
                    total_count=kept_total,
                    added_count=0,
                    updated_count=0,
                    removed_count=0,
                    geocoded_count=prev_geocoded,
                    ungeocoded_count=kept_ungeocoded,
                    elapsed_seconds=elapsed,
                    geocode_stats=geocode_stats,
                    merged_stores=merged_stores,
                    added_ids=set(),
                    updated_ids=set(),
                    removed_stores=[],
                )
            logger.info(
                "데이터 수집 종료 - 변동 없음 (모드=%s, 신규=+0, 삭제=-0, 수정=0, 증감=0, 전체=%d, 위치확인=%d, 미확인=%d, 캐시적중=%d, API호출=%d, 지오코딩실패=%d, 버전=%s, 소요=%.1f초)",
                _mode_label(mode),
                kept_total,
                prev_geocoded,
                kept_ungeocoded,
                geocode_stats.cache_hits,
                geocode_stats.api_calls,
                geocode_stats.failed,
                kept_version,
                elapsed,
            )
            return SyncRunOutcome(
                mode=mode,
                changed=False,
                added_count=0,
                total_count=kept_total,
                geocoded_count=prev_geocoded,
                ungeocoded_count=kept_ungeocoded,
                version=kept_version,
                elapsed_seconds=elapsed,
                geocode_stats=geocode_stats,
                removed_count=0,
                updated_count=0,
            )

        updated_ids = {
            s.id
            for s in merged_stores
            if s.id in prev_by_id
            and _store_fingerprint(s) != _store_fingerprint(prev_by_id[s.id])
        }
        updated_count = len(updated_ids)

        _report_progress("building", len(merged_stores), len(merged_stores), "정적 번들 및 이력 DB 반영 중")
        artifact: BuildArtifact = build_atomic_bundle(
            merged_stores,
            public_dir,
            source_total_count=getattr(fetcher, "last_source_total_count", None),
        )
        elapsed = time.monotonic() - started_at

        manifest = artifact.manifest
        outcome = SyncRunOutcome(
            mode=mode,
            changed=True,
            added_count=added_count,
            total_count=int(manifest["totalCount"]),
            geocoded_count=int(manifest["geocodedCount"]),
            ungeocoded_count=int(manifest["ungeocodedCount"]),
            version=str(manifest["version"]),
            elapsed_seconds=elapsed,
            geocode_stats=geocode_stats,
            removed_count=removed_count,
            updated_count=updated_count,
        )
        if history_store is not None and run_id is not None:
            _complete_history_run_safely(
                history_store,
                run_id,
                notifier=active_notifier,
                mode=mode,
                version=outcome.version,
                changed=True,
                total_count=outcome.total_count,
                added_count=outcome.added_count,
                updated_count=outcome.updated_count,
                removed_count=outcome.removed_count,
                geocoded_count=outcome.geocoded_count,
                ungeocoded_count=outcome.ungeocoded_count,
                elapsed_seconds=elapsed,
                geocode_stats=geocode_stats,
                merged_stores=merged_stores,
                added_ids=added_ids,
                updated_ids=updated_ids,
                removed_stores=removed_stores,
            )
        delta = outcome.total_count - prev_total
        delta_str = f"+{delta}" if delta >= 0 else str(delta)
        logger.info(
            "데이터 수집 종료 - 번들 갱신 완료 (모드=%s, 신규=+%d, 삭제=-%d, 수정=%d, 증감=%s, 전체=%d, 위치확인=%d, 미확인=%d, 캐시적중=%d, API호출=%d, 지오코딩실패=%d, 버전=%s, 소요=%.1f초)",
            _mode_label(mode),
            outcome.added_count,
            outcome.removed_count,
            outcome.updated_count,
            delta_str,
            outcome.total_count,
            outcome.geocoded_count,
            outcome.ungeocoded_count,
            geocode_stats.cache_hits,
            geocode_stats.api_calls,
            geocode_stats.failed,
            outcome.version,
            elapsed,
        )

        # 지오코딩 실패율 임계치 초과 시 경고(오류) 로그 및 알림 (알림 실패가 이미 배포된 회차를 실패로 덮어쓰지 않도록 격리)
        if (
            geocode_stats.total > 0
            and geocode_stats.fail_rate > geocode_fail_rate_threshold
        ):
            logger.error(
                "지오코딩 실패율 임계치 초과 (모드=%s, 실패율=%.1f%%, 임계치=%.1f%%, 실패=%d/%d, 버전=%s)",
                _mode_label(mode),
                geocode_stats.fail_rate * 100,
                geocode_fail_rate_threshold * 100,
                geocode_stats.failed,
                geocode_stats.total,
                outcome.version,
            )
            warn_msg = (
                f"[전남학생교육수당 지오코딩 실패율 경고]\n"
                f"모드: {_mode_label(mode)}\n"
                f"실패율: {geocode_stats.fail_rate * 100:.1f}% "
                f"(실패 {geocode_stats.failed} / 전체 {geocode_stats.total})\n"
                f"버전: {outcome.version}"
            )
            try:
                active_notifier.notify_error(warn_msg)
            except Exception:
                logger.exception("지오코딩 실패율 경고 알림 발송 중 오류가 발생했습니다.")

        # 실제 번들이 갱신(changed=True)되었으면 갱신 요약 알림 발송
        if notify_on_success:
            change_parts: list[str] = []
            if added_count > 0 or (removed_count == 0 and updated_count == 0):
                change_parts.append(f"신규 +{added_count}건")
            if updated_count > 0 and not is_initial:
                change_parts.append(f"정보수정 {updated_count}건")
            if removed_count > 0:
                change_parts.append(f"삭제 -{removed_count}건")
            change_parts.append(f"증감 {delta_str}건")
            change_detail = " / ".join(change_parts)
            summary_msg = (
                f"[전남학생교육수당 데이터 갱신 완료]\n"
                f"모드: {_mode_label(mode)} ({change_detail})\n"
                f"전체: {outcome.total_count:,}건 "
                f"(위치확인 {outcome.geocoded_count:,} / 미확인 {outcome.ungeocoded_count:,})\n"
                f"버전: {outcome.version} (소요 {elapsed:.1f}초)"
            )
            try:
                active_notifier.notify(summary_msg)
            except Exception:
                logger.exception("데이터 갱신 완료 알림 발송 중 오류가 발생했습니다.")

        return outcome
    except InterruptedError as exc:
        elapsed = time.monotonic() - started_at
        if history_store is not None and run_id is not None:
            try:
                history_store.fail_run(
                    run_id,
                    error_type=type(exc).__name__,
                    error_message=str(exc),
                    elapsed_seconds=elapsed,
                )
            except Exception:
                logger.exception("수집 중단 이력 DB 기록 중 추가 오류가 발생했습니다.")
        logger.warning(
            "데이터 수집 중단 (모드=%s, 소요=%.1f초, 사유=%s) — 정상 종료 중단으로 오류 알림을 생략합니다.",
            _mode_label(mode),
            elapsed,
            exc,
        )
        raise
    except Exception as exc:
        elapsed = time.monotonic() - started_at
        if history_store is not None and run_id is not None:
            try:
                history_store.fail_run(
                    run_id,
                    error_type=type(exc).__name__,
                    error_message=str(exc),
                    elapsed_seconds=elapsed,
                )
            except Exception:
                logger.exception("수집 실패 이력 DB 기록 중 추가 오류가 발생했습니다.")
        err_msg = (
            f"[전남학생교육수당 데이터 수집 오류]\n"
            f"모드: {_mode_label(mode)}\n"
            f"오류: {type(exc).__name__}: {exc}\n"
            f"소요: {elapsed:.1f}초"
        )
        logger.exception(
            "데이터 수집 실패 (모드=%s, 소요=%.1f초, 오류=%s: %s)",
            _mode_label(mode),
            elapsed,
            type(exc).__name__,
            exc,
        )
        try:
            active_notifier.notify_error(err_msg)
        except Exception:
            logger.exception("수집 오류 알림 발송 중 추가 오류가 발생했습니다.")
        raise


def _mode_label(mode: str) -> str:
    return {
        "initial": "최초 전체 수집",
        "full": "정기 전체 재동기화",
    }.get(mode, mode)


class BackgroundSyncScheduler:
    """단일 컨테이너 내부에서 주기적으로 전체 재동기화를 실행하는 데몬 스레드 스케줄러."""

    def __init__(
        self,
        sync_fn: Callable[[], SyncRunOutcome],
        state: SyncState,
        public_dir: Path,
        interval_hours: float = 168.0,
        run_on_startup_if_empty: bool = True,
        history_store: Optional["HistoryStore"] = None,
    ) -> None:
        self.sync_fn = sync_fn
        self.state = state
        self.public_dir = public_dir
        self.interval_seconds = max(60.0, interval_hours * 3600.0)
        self.run_on_startup_if_empty = run_on_startup_if_empty
        self.history_store = history_store
        self._stop_event = threading.Event()
        self._wakeup_cond = threading.Condition()
        self._reschedule_requested = False
        self._reschedule_wait_seconds: Optional[float] = None
        self._last_observed_completed_at: Optional[datetime] = self._get_latest_completed_at()
        self._run_lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._manual_thread: Optional[threading.Thread] = None
        self._run_count = 0
        self._consecutive_failures = 0
        self.state.set_schedule_meta(interval_hours=self.interval_seconds / 3600.0)

    def _has_valid_bundle(self, *, deep_verify: bool = False) -> bool:
        """manifest.json 및 stores.json.gz 존재·헤더를 경량 검증한다(deep_verify=True 시 전체 복원 검증)."""
        manifest = load_existing_manifest(self.public_dir)
        if manifest is None:
            return False
        try:
            if int(manifest.get("totalCount", 0)) <= 0:
                return False
        except (TypeError, ValueError):
            return False
        data_path = self.public_dir / DATA_FILE_NAME
        if not data_path.is_file():
            return False
        try:
            if data_path.stat().st_size < 18:
                return False
            with data_path.open("rb") as fp:
                if fp.read(2) != b"\x1f\x8b":
                    return False
        except OSError:
            return False
        if deep_verify:
            return bool(load_existing_stores(self.public_dir))
        return True

    def _compute_next_wait_seconds(self, outcome: Optional[SyncRunOutcome]) -> float:
        """수집 성공 시 정규 주기, 실패 시 번들 유무에 따른 지수 백오프 대기 시간(초)을 반환한다."""
        if outcome is not None:
            self._consecutive_failures = 0
            return self.interval_seconds
        self._consecutive_failures += 1
        has_bundle = self._has_valid_bundle()
        if not has_bundle:
            # 최초 번들이 없는 상태에서 실패하면 10분 -> 20분 -> 40분 -> 최대 80분 간격으로 재시도
            backoff = 600.0 * (2 ** min(self._consecutive_failures - 1, 3))
        else:
            # 기존 번들이 있으면 1시간 -> 2시간 -> 최대 4시간 간격으로 재시도
            backoff = 3600.0 * (2 ** min(self._consecutive_failures - 1, 2))
        return min(self.interval_seconds, backoff)

    def _compute_next_wait_for_result(self, result: SyncDispatchResult) -> float:
        """실행 결과 상태(ok / busy / failed)에 따라 다음 대기 시간(초)을 계산한다."""
        if result.status == "ok":
            return self._compute_next_wait_seconds(result.outcome)
        if result.status == "busy":
            # 다른 프로세스/수동 수집 진행 중 스킵은 실패로 간주하지 않고 짧은 유예 후 재확인
            return min(self.interval_seconds, 300.0)
        return self._compute_next_wait_seconds(None)

    def _notify_manual_sync_succeeded(self) -> None:
        """관리자 즉시 수집 성공 시 백오프 카운터를 초기화하고 정기 스케줄러 대기 타이머를 재설정한다."""
        latest_at = self._get_latest_completed_at() or datetime.now(KST)
        with self._wakeup_cond:
            self._consecutive_failures = 0
            self._last_observed_completed_at = latest_at
            self._reschedule_wait_seconds = self.interval_seconds
            self._reschedule_requested = True
            self.state.set_next_sync_at(
                datetime.now(KST) + timedelta(seconds=self.interval_seconds)
            )
            self._wakeup_cond.notify_all()

    def refresh_schedule_if_external_completed(
        self,
        now: Optional[datetime] = None,
    ) -> bool:
        """외부 CLI 수집 등으로 최근 완료 시각이 갱신되었으면 스케줄러 대기 타이머와 nextSyncAt을 재동기화한다."""
        if self.is_running_locally():
            return False
        latest_at = self._get_latest_completed_at()
        if latest_at is None:
            return False
        current = (now or datetime.now(KST)).astimezone(KST)
        with self._wakeup_cond:
            if (
                self._last_observed_completed_at is not None
                and latest_at <= self._last_observed_completed_at
            ):
                return False
            self._last_observed_completed_at = latest_at
            self._consecutive_failures = 0
            elapsed = (current - latest_at).total_seconds()
            remaining = (
                self.interval_seconds
                if elapsed < 0
                else max(0.0, self.interval_seconds - elapsed)
            )
            self._reschedule_wait_seconds = remaining
            self._reschedule_requested = True
            self.state.set_next_sync_at(current + timedelta(seconds=remaining))
            self._wakeup_cond.notify_all()
            return True

    def _wait_interruptible(self, timeout_seconds: float) -> str:
        """정지 시그널 또는 수동 수집 완료 재스케줄링 신호까지 대기한다. ('stopped'|'rescheduled'|'timeout')"""
        deadline = time.monotonic() + max(0.0, timeout_seconds)
        with self._wakeup_cond:
            while not self._stop_event.is_set() and not self._reschedule_requested:
                remaining = deadline - time.monotonic()
                if remaining <= 0.0:
                    return "timeout"
                self._wakeup_cond.wait(timeout=remaining)
            if self._stop_event.is_set():
                return "stopped"
            self._reschedule_requested = False
            return "rescheduled"

    @property
    def stop_event(self) -> threading.Event:
        """종료 요청(SIGTERM 등) 시 진행 중인 수집·지오코딩에 전달할 취소 이벤트."""
        return self._stop_event

    def _invoke_sync_fn(self, trigger_source: str) -> SyncRunOutcome:
        sig = inspect.signature(self.sync_fn)
        kwargs: dict[str, object] = {}
        if "trigger_source" in sig.parameters:
            kwargs["trigger_source"] = trigger_source
        if "stop_event" in sig.parameters:
            kwargs["stop_event"] = self._stop_event
        if "progress_callback" in sig.parameters:
            kwargs["progress_callback"] = self.state.set_progress
        return self.sync_fn(**kwargs)  # type: ignore[call-arg]

    def _run_with_lock_held(self, trigger_source: str) -> SyncDispatchResult:
        try:
            self.state.mark_started()
            outcome = self._invoke_sync_fn(trigger_source)
            manifest = load_existing_manifest(self.public_dir) or {
                "version": outcome.version,
                "totalCount": outcome.total_count,
                "geocodedCount": outcome.geocoded_count,
                "ungeocodedCount": outcome.ungeocoded_count,
            }
            self.state.mark_succeeded(manifest, outcome=outcome)
            return SyncDispatchResult(status="ok", outcome=outcome)
        except SyncAlreadyRunningError as exc:
            logger.info("외부 프로세스(CLI 등)에서 수집이 진행 중이어서 이번 실행을 건너뜁니다: %s", exc)
            self.state.clear_in_progress()
            return SyncDispatchResult(status="busy", outcome=None)
        except InterruptedError as exc:
            logger.info("종료 요청으로 진행 중이던 동기화가 안전하게 중단되었습니다: %s", exc)
            self.state.clear_in_progress()
            return SyncDispatchResult(status="busy", outcome=None)
        except Exception as exc:
            self.state.mark_failed(f"{type(exc).__name__}: {exc}")
            return SyncDispatchResult(status="failed", outcome=None)
        finally:
            self._run_lock.release()

    def _dispatch_once(self, trigger_source: str = "scheduler") -> SyncDispatchResult:
        if not self._run_lock.acquire(blocking=False):
            logger.info("이미 동기화가 진행 중이어서 이번 실행을 건너뜁니다.")
            return SyncDispatchResult(status="busy", outcome=None)
        return self._run_with_lock_held(trigger_source)

    def is_running_locally(self) -> bool:
        """현재 서버 프로세스 내부에서 스케줄러 또는 관리자 수동 수집이 실행 중인지 반환한다."""
        return self._run_lock.locked()

    def trigger_once(self, trigger_source: str = "scheduler") -> Optional[SyncRunOutcome]:
        return self._dispatch_once(trigger_source).outcome

    def trigger_async(self, trigger_source: str = "admin") -> bool:
        """관리자 대시보드 등에서 백그라운드로 즉시 수집을 실행한다. 이미 실행 중이면 False."""
        if not self._run_lock.acquire(blocking=False):
            logger.info("이미 동기화가 진행 중이어서 수동 즉시 수집 요청을 건너뜁니다.")
            return False

        # 스레드 스케줄링 직전 /api/overview 폴링이 inProgress=false로 오판하지 않도록 선행 표시
        self.state.mark_started()

        def _worker() -> None:
            result = self._run_with_lock_held(trigger_source)
            if result.status == "ok":
                self._notify_manual_sync_succeeded()

        worker = threading.Thread(
            target=_worker,
            name=f"edumap-sync-{trigger_source}",
            daemon=True,
        )
        try:
            worker.start()
        except Exception:
            self.state.clear_in_progress()
            self._run_lock.release()
            raise
        self._manual_thread = worker
        return True

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        with self._wakeup_cond:
            self._stop_event.clear()
            self._reschedule_requested = False
        self._thread = threading.Thread(
            target=self._loop,
            name="edumap-sync-scheduler",
            daemon=True,
        )
        self._thread.start()
        logger.info(
            "백그라운드 수집 스케줄러 시작 (주기=%.1f시간, 방식=전체 재동기화)",
            self.interval_seconds / 3600.0,
        )

    def stop(self, timeout: float = 10.0) -> None:
        with self._wakeup_cond:
            self._stop_event.set()
            self._wakeup_cond.notify_all()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
        if self._manual_thread is not None and self._manual_thread.is_alive():
            self._manual_thread.join(timeout=timeout)

    @staticmethod
    def _parse_kst_datetime(raw: Optional[str]) -> Optional[datetime]:
        if not raw:
            return None
        try:
            dt = datetime.fromisoformat(str(raw))
        except ValueError:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=KST)
        return dt.astimezone(KST)

    def _get_latest_completed_at(self) -> Optional[datetime]:
        """manifest.json 생성 시각과 최근 완료 회차(no_change 포함) 중 최신 완료 시각을 반환한다."""
        candidates: list[datetime] = []

        manifest = load_existing_manifest(self.public_dir)
        if manifest and manifest.get("generatedAt") and not manifest.get("manualRebuild"):
            parsed_manifest = self._parse_kst_datetime(str(manifest["generatedAt"]))
            if parsed_manifest is not None:
                candidates.append(parsed_manifest)

        if self.history_store is not None:
            try:
                if hasattr(self.history_store, "get_latest_completed_run"):
                    latest_completed = self.history_store.get_latest_completed_run()
                else:
                    latest_completed = self.history_store.get_overview_stats().get(
                        "latestCompletedRun"
                    )
            except Exception:
                latest_completed = None
            if latest_completed:
                parsed_run = self._parse_kst_datetime(
                    latest_completed.get("finishedAt") or latest_completed.get("startedAt")
                )
                if parsed_run is not None:
                    candidates.append(parsed_run)

        return max(candidates) if candidates else None

    def _compute_initial_wait_seconds(self, now: Optional[datetime] = None) -> float:
        """manifest.json 생성 시각과 최근 완료 회차(no_change 포함) 중 최신 시각 기준으로 남은 대기 시간(초)을 계산한다."""
        last_completed_at = self._get_latest_completed_at()
        if last_completed_at is None:
            return self.interval_seconds
        current = (now or datetime.now(KST)).astimezone(KST)
        elapsed = (current - last_completed_at).total_seconds()
        if elapsed < 0:
            return self.interval_seconds
        return max(0.0, self.interval_seconds - elapsed)

    def _loop(self) -> None:
        if self.run_on_startup_if_empty and not self._has_valid_bundle(deep_verify=True):
            logger.info("초기 정상 번들(manifest.json/stores.json.gz)이 없어 최초 전체 수집을 시작합니다.")
            self.state.set_next_sync_at(None)
            result = self._dispatch_once(trigger_source="scheduler")
            if result.status == "ok":
                with self._wakeup_cond:
                    self._last_observed_completed_at = self._get_latest_completed_at() or datetime.now(KST)
            wait_seconds = self._compute_next_wait_for_result(result)
            self.state.set_next_sync_at(datetime.now(KST) + timedelta(seconds=wait_seconds))
            logger.info(
                "다음 %s까지 대기: %.1f분 (%.2f시간)",
                "정기 전체 재동기화" if result.status == "ok" else ("상태 재확인" if result.status == "busy" else "재시도 수집"),
                wait_seconds / 60.0,
                wait_seconds / 3600.0,
            )
        else:
            wait_seconds = self._compute_initial_wait_seconds()
            if wait_seconds <= 0.0:
                logger.info(
                    "마지막 수집 이후 주기(%.1f시간)가 경과하여 즉시 전체 재동기화를 시작합니다.",
                    self.interval_seconds / 3600.0,
                )
                self._run_count += 1
                self.state.set_next_sync_at(None)
                result = self._dispatch_once(trigger_source="scheduler")
                if result.status == "ok":
                    with self._wakeup_cond:
                        self._last_observed_completed_at = self._get_latest_completed_at() or datetime.now(KST)
                wait_seconds = self._compute_next_wait_for_result(result)
                self.state.set_next_sync_at(datetime.now(KST) + timedelta(seconds=wait_seconds))
                logger.info(
                    "다음 %s까지 대기: %.1f분 (%.2f시간)",
                    "정기 전체 재동기화" if result.status == "ok" else ("상태 재확인" if result.status == "busy" else "재시도 수집"),
                    wait_seconds / 60.0,
                    wait_seconds / 3600.0,
                )
            else:
                with self._wakeup_cond:
                    self._last_observed_completed_at = self._get_latest_completed_at()
                self.state.set_next_sync_at(datetime.now(KST) + timedelta(seconds=wait_seconds))
                logger.info(
                    "다음 정기 전체 재동기화까지 남은 대기 시간: %.1f시간",
                    wait_seconds / 3600.0,
                )

        while True:
            wake_reason = self._wait_interruptible(wait_seconds)
            if wake_reason == "stopped":
                break
            if wake_reason == "rescheduled":
                with self._wakeup_cond:
                    wait_seconds = (
                        self._reschedule_wait_seconds
                        if self._reschedule_wait_seconds is not None
                        else self.interval_seconds
                    )
                    self._reschedule_wait_seconds = None
                self.state.set_next_sync_at(datetime.now(KST) + timedelta(seconds=wait_seconds))
                logger.info(
                    "수동/외부 수집 완료로 다음 정기 전체 재동기화를 %.1f시간 후로 재설정했습니다.",
                    wait_seconds / 3600.0,
                )
                continue

            # 대기 중 외부 CLI 수집이 완료되었으면 중복 실행 대신 남은 주기로 재설정
            if self.refresh_schedule_if_external_completed():
                with self._wakeup_cond:
                    self._reschedule_requested = False
                    rem = (
                        self._reschedule_wait_seconds
                        if self._reschedule_wait_seconds is not None
                        else self.interval_seconds
                    )
                    self._reschedule_wait_seconds = None
                if rem > 0.0:
                    wait_seconds = rem
                    logger.info(
                        "대기 중 외부 CLI 수집 완료가 감지되어 다음 정기 전체 재동기화를 %.1f시간 후로 재설정했습니다.",
                        wait_seconds / 3600.0,
                    )
                    continue

            self._run_count += 1
            logger.info("정기 전체 재동기화 실행 #%d", self._run_count)
            self.state.set_next_sync_at(None)
            result = self._dispatch_once(trigger_source="scheduler")
            if result.status == "ok":
                with self._wakeup_cond:
                    self._last_observed_completed_at = self._get_latest_completed_at() or datetime.now(KST)
            wait_seconds = self._compute_next_wait_for_result(result)
            self.state.set_next_sync_at(datetime.now(KST) + timedelta(seconds=wait_seconds))
            logger.info(
                "다음 %s까지 대기: %.1f분 (%.2f시간)",
                "정기 전체 재동기화" if result.status == "ok" else ("상태 재확인" if result.status == "busy" else "재시도 수집"),
                wait_seconds / 60.0,
                wait_seconds / 3600.0,
            )
