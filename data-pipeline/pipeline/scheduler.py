"""백그라운드 주기 수집·지오코딩·번들 갱신 스케줄러 및 notify-server 알림 연동."""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from pipeline.builder import (
    KST,
    BuildArtifact,
    build_atomic_bundle,
    load_existing_manifest,
    load_existing_stores,
)
from pipeline.geocoder import GeocodeStats, StoreGeocoder
from pipeline.jge_fetcher import JgeFetcher
from pipeline.normalizer import NormalizedStore, normalize_records
from pipeline.notifier import BaseNotifier, NoOpNotifier

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SyncRunOutcome:
    mode: str  # "initial" | "incremental" | "full"
    changed: bool
    added_count: int
    total_count: int
    geocoded_count: int
    ungeocoded_count: int
    version: str
    elapsed_seconds: float
    geocode_stats: GeocodeStats


class SyncState:
    """/health 엔드포인트 및 스케줄러가 공유하는 스레드 안전 동기화 상태."""

    def __init__(self, public_dir: Path) -> None:
        self._lock = threading.Lock()
        existing = load_existing_manifest(public_dir)
        self._sync_in_progress = False
        self._last_sync_at: Optional[str] = existing.get("generatedAt") if existing else None
        self._last_sync_status: str = "ready" if existing else "idle"
        self._last_error: Optional[str] = None
        self._dataset_version: Optional[str] = existing.get("version") if existing else None
        self._total_count: int = int(existing.get("totalCount", 0)) if existing else 0
        self._geocoded_count: int = int(existing.get("geocodedCount", 0)) if existing else 0

    def mark_started(self) -> None:
        with self._lock:
            self._sync_in_progress = True

    def mark_succeeded(self, manifest: dict) -> None:
        with self._lock:
            self._sync_in_progress = False
            self._last_sync_at = datetime.now(KST).isoformat(timespec="seconds")
            self._last_sync_status = "success"
            self._last_error = None
            self._dataset_version = manifest.get("version")
            self._total_count = int(manifest.get("totalCount", 0))
            self._geocoded_count = int(manifest.get("geocodedCount", 0))

    def mark_failed(self, error_message: str) -> None:
        with self._lock:
            self._sync_in_progress = False
            self._last_sync_at = datetime.now(KST).isoformat(timespec="seconds")
            self._last_sync_status = "failed"
            self._last_error = error_message

    def snapshot(self) -> dict:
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


def execute_sync(
    fetcher: JgeFetcher,
    geocoder: StoreGeocoder,
    public_dir: Path,
    full_sync: bool = False,
    notifier: Optional[BaseNotifier] = None,
    notify_on_success: bool = True,
    geocode_fail_rate_threshold: float = 0.10,
    max_pages: Optional[int] = None,
) -> SyncRunOutcome:
    """1회 수집 -> 정규화 -> 지오코딩 -> 원자적 번들 생성 -> 알림 발송을 수행한다."""
    started_at = time.monotonic()
    active_notifier = notifier or NoOpNotifier()

    existing_manifest = load_existing_manifest(public_dir)
    existing_stores = load_existing_stores(public_dir) if existing_manifest else []
    is_initial = existing_manifest is None

    if is_initial:
        mode = "initial"
    elif full_sync:
        mode = "full"
    else:
        mode = "incremental"

    try:
        if mode in ("initial", "full"):
            raw_records = fetcher.fetch_full_with_categories(
                max_pages_per_category=max_pages
            )
            normalized = normalize_records(raw_records)
            # 기존 좌표를 동일 ID 기준으로 재활용해 불필요한 지오코딩 방지
            prev_by_id = {s.id: s for s in existing_stores}
            for s in normalized:
                prev = prev_by_id.get(s.id)
                if prev and prev.address == s.address and prev.latitude is not None:
                    s.latitude = prev.latitude
                    s.longitude = prev.longitude
            merged_stores = normalized
            added_count = max(0, len(merged_stores) - len(existing_stores))
        else:
            prev_max_seq = int(existing_manifest.get("maxSeqNo", 0)) if existing_manifest else 0
            new_raw = fetcher.fetch_incremental(
                since_seq_no=prev_max_seq,
                max_pages=max_pages,
            )
            new_normalized = normalize_records(new_raw)
            merged_by_id: dict[str, NormalizedStore] = {s.id: s for s in existing_stores}
            added_count = 0
            for s in new_normalized:
                if s.id not in merged_by_id:
                    added_count += 1
                merged_by_id[s.id] = s
            merged_stores = sorted(
                merged_by_id.values(), key=lambda s: (-s.source_seq_no, s.name)
            )

        prev_total = len(existing_stores)
        changed = is_initial or full_sync or added_count > 0 or len(merged_stores) != prev_total

        if not changed and existing_manifest is not None:
            elapsed = time.monotonic() - started_at
            logger.info("신규/변경 가맹점이 없어 번들 재빌드를 건너뜁니다 (total=%d).", prev_total)
            return SyncRunOutcome(
                mode=mode,
                changed=False,
                added_count=0,
                total_count=int(existing_manifest.get("totalCount", prev_total)),
                geocoded_count=int(existing_manifest.get("geocodedCount", 0)),
                ungeocoded_count=int(existing_manifest.get("ungeocodedCount", 0)),
                version=str(existing_manifest.get("version", "")),
                elapsed_seconds=elapsed,
                geocode_stats=GeocodeStats(
                    total=0, cache_hits=0, api_calls=0, succeeded=0, failed=0
                ),
            )

        # 지오코딩 실행 (신규/미좌표 레코드 중심)
        geocode_stats = geocoder.geocode_all(merged_stores)
        artifact: BuildArtifact = build_atomic_bundle(merged_stores, public_dir)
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
        )

        # 지오코딩 실패율 임계치 초과 시 경고(오류) 알림
        if (
            geocode_stats.total > 0
            and geocode_stats.fail_rate > geocode_fail_rate_threshold
        ):
            warn_msg = (
                f"[전남학생교육수당 지오코딩 실패율 경고]\n"
                f"모드: {_mode_label(mode)}\n"
                f"실패율: {geocode_stats.fail_rate * 100:.1f}% "
                f"(실패 {geocode_stats.failed} / 전체 {geocode_stats.total})\n"
                f"버전: {outcome.version}"
            )
            active_notifier.notify_error(warn_msg)

        # 신규 가맹점·건수 변동 또는 최초 수집 완료 시 갱신 요약 알림 발송
        should_notify_summary = notify_on_success and (
            is_initial or added_count > 0 or outcome.total_count != prev_total
        )
        if should_notify_summary:
            delta = outcome.total_count - prev_total
            delta_str = f"+{delta}" if delta >= 0 else str(delta)
            summary_msg = (
                f"[전남학생교육수당 데이터 갱신 완료]\n"
                f"모드: {_mode_label(mode)} (신규 +{added_count}건 / 증감 {delta_str}건)\n"
                f"전체: {outcome.total_count:,}건 "
                f"(위치확인 {outcome.geocoded_count:,} / 미확인 {outcome.ungeocoded_count:,})\n"
                f"버전: {outcome.version} (소요 {elapsed:.1f}초)"
            )
            active_notifier.notify(summary_msg)

        return outcome
    except Exception as exc:
        elapsed = time.monotonic() - started_at
        err_msg = (
            f"[전남학생교육수당 데이터 수집 오류]\n"
            f"모드: {_mode_label(mode)}\n"
            f"오류: {type(exc).__name__}: {exc}\n"
            f"소요: {elapsed:.1f}초"
        )
        logger.exception("데이터 동기화 실패: %s", exc)
        active_notifier.notify_error(err_msg)
        raise


def _mode_label(mode: str) -> str:
    return {
        "initial": "최초 전체 수집",
        "full": "정기 전체 재동기화",
        "incremental": "증분 수집",
    }.get(mode, mode)


class BackgroundSyncScheduler:
    """단일 컨테이너 내부에서 주기적으로 수집을 실행하는 데몬 스레드 스케줄러."""

    def __init__(
        self,
        sync_fn: Callable[[bool], SyncRunOutcome],
        state: SyncState,
        public_dir: Path,
        interval_hours: float = 168.0,
        run_on_startup_if_empty: bool = True,
        full_sync_every_n_runs: int = 4,
    ) -> None:
        self.sync_fn = sync_fn
        self.state = state
        self.public_dir = public_dir
        self.interval_seconds = max(60.0, interval_hours * 3600.0)
        self.run_on_startup_if_empty = run_on_startup_if_empty
        self.full_sync_every_n_runs = max(1, full_sync_every_n_runs)
        self._stop_event = threading.Event()
        self._run_lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._run_count = 0

    def should_run_full_sync(self, next_run_number: int) -> bool:
        return next_run_number % self.full_sync_every_n_runs == 0

    def trigger_once(self, full_sync: bool = False) -> Optional[SyncRunOutcome]:
        if not self._run_lock.acquire(blocking=False):
            logger.info("이미 동기화가 진행 중이어서 이번 실행을 건너뜁니다.")
            return None

        self.state.mark_started()
        try:
            outcome = self.sync_fn(full_sync)
            manifest = load_existing_manifest(self.public_dir) or {
                "version": outcome.version,
                "totalCount": outcome.total_count,
                "geocodedCount": outcome.geocoded_count,
            }
            self.state.mark_succeeded(manifest)
            return outcome
        except Exception as exc:
            self.state.mark_failed(f"{type(exc).__name__}: {exc}")
            return None
        finally:
            self._run_lock.release()

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._loop,
            name="edumap-sync-scheduler",
            daemon=True,
        )
        self._thread.start()
        logger.info(
            "백그라운드 수집 스케줄러 시작 (주기=%.1f시간, 전체재동기화=%d회마다)",
            self.interval_seconds / 3600.0,
            self.full_sync_every_n_runs,
        )

    def stop(self, timeout: float = 10.0) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)

    def _loop(self) -> None:
        if self.run_on_startup_if_empty and load_existing_manifest(self.public_dir) is None:
            logger.info("초기 manifest.json이 없어 최초 수집을 시작합니다.")
            self.trigger_once(full_sync=True)

        while not self._stop_event.wait(self.interval_seconds):
            self._run_count += 1
            is_full = self.should_run_full_sync(self._run_count)
            logger.info("정기 동기화 실행 #%d (full=%s)", self._run_count, is_full)
            self.trigger_once(full_sync=is_full)
