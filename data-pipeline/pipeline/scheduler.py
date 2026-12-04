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
    MANIFEST_FILE_NAME,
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
    removed_count: int = 0


class SyncState:
    """/health 엔드포인트 및 스케줄러가 공유하는 스레드 안전 동기화 상태."""

    def __init__(self, public_dir: Path) -> None:
        self._lock = threading.Lock()
        self._public_dir = public_dir
        self._manifest_mtime_ns: Optional[int] = None
        self._sync_in_progress = False
        self._last_sync_at: Optional[str] = None
        self._last_sync_status: str = "idle"
        self._last_error: Optional[str] = None
        self._dataset_version: Optional[str] = None
        self._total_count: int = 0
        self._geocoded_count: int = 0
        self._refresh_from_disk_locked(initial=True)

    def _current_manifest_mtime_ns(self) -> Optional[int]:
        manifest_path = self._public_dir / MANIFEST_FILE_NAME
        try:
            return manifest_path.stat().st_mtime_ns
        except OSError:
            return None

    def _refresh_from_disk_locked(self, initial: bool = False) -> None:
        mtime_ns = self._current_manifest_mtime_ns()
        if mtime_ns is None:
            return
        if not initial and mtime_ns == self._manifest_mtime_ns:
            return
        existing = load_existing_manifest(self._public_dir)
        if not existing:
            return
        self._manifest_mtime_ns = mtime_ns
        self._dataset_version = existing.get("version")
        self._total_count = int(existing.get("totalCount", 0))
        self._geocoded_count = int(existing.get("geocodedCount", 0))
        if initial:
            self._last_sync_at = existing.get("generatedAt")
            self._last_sync_status = "ready"
        elif self._last_sync_status == "idle":
            self._last_sync_at = existing.get("generatedAt")
            self._last_sync_status = "ready"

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
            self._manifest_mtime_ns = self._current_manifest_mtime_ns()

    def mark_failed(self, error_message: str) -> None:
        with self._lock:
            self._sync_in_progress = False
            self._last_sync_at = datetime.now(KST).isoformat(timespec="seconds")
            self._last_sync_status = "failed"
            self._last_error = error_message

    def snapshot(self) -> dict:
        with self._lock:
            if not self._sync_in_progress:
                self._refresh_from_disk_locked(initial=False)
            return {
                "syncInProgress": self._sync_in_progress,
                "lastSyncAt": self._last_sync_at,
                "lastSyncStatus": self._last_sync_status,
                "lastError": self._last_error,
                "datasetVersion": self._dataset_version,
                "totalCount": self._total_count,
                "geocodedCount": self._geocoded_count,
            }


def _stores_fingerprint(stores: list[NormalizedStore]) -> set[tuple]:
    """실제 데이터 내용 변동(추가·삭제·분류·주소·좌표) 비교용 지문 집합."""
    return {
        (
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
        for s in stores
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
        removed_count = 0
        if mode in ("initial", "full"):
            raw_records = fetcher.fetch_full_with_categories(
                max_pages_per_category=max_pages
            )
            normalized = normalize_records(raw_records)
            # 기존 좌표를 동일 ID 기준으로 재활용해 불필요한 지오코딩 방지
            prev_by_id = {s.id: s for s in existing_stores}
            for s in normalized:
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
            added_count = sum(1 for sid in new_ids if sid not in prev_by_id)
            removed_count = sum(1 for sid in prev_by_id if sid not in new_ids)
        else:
            prev_max_seq = int(existing_manifest.get("maxSeqNo", 0)) if existing_manifest else 0
            existing_ids = {s.id for s in existing_stores}
            new_raw = fetcher.fetch_incremental(
                since_seq_no=prev_max_seq,
                max_pages=max_pages,
                existing_keys=existing_ids or None,
            )
            new_normalized = normalize_records(new_raw)
            merged_by_id: dict[str, NormalizedStore] = {s.id: s for s in existing_stores}
            added_count = 0
            for s in new_normalized:
                # 이미 존재하는 매장은 기존 공식 카테고리·좌표를 보존하고 신규 매장만 추가
                if s.id in merged_by_id:
                    continue
                merged_by_id[s.id] = s
                added_count += 1
            merged_stores = sorted(
                merged_by_id.values(),
                key=lambda s: (s.sigungu, s.name, s.address, s.id),
            )

        prev_total = len(existing_stores)
        prev_geocoded = int(existing_manifest.get("geocodedCount", 0)) if existing_manifest else 0

        if mode == "incremental" and added_count == 0 and existing_manifest is not None:
            elapsed = time.monotonic() - started_at
            logger.info("신규/변경 가맹점이 없어 번들 재빌드를 건너뜁니다 (total=%d).", prev_total)
            return SyncRunOutcome(
                mode=mode,
                changed=False,
                added_count=0,
                total_count=int(existing_manifest.get("totalCount", prev_total)),
                geocoded_count=prev_geocoded,
                ungeocoded_count=int(existing_manifest.get("ungeocodedCount", 0)),
                version=str(existing_manifest.get("version", "")),
                elapsed_seconds=elapsed,
                geocode_stats=GeocodeStats(
                    total=0, cache_hits=0, api_calls=0, succeeded=0, failed=0
                ),
                removed_count=0,
            )

        # 지오코딩 실행 (신규/미좌표 레코드 중심, full_sync 시 실패 캐시 재시도 포함 가능)
        geocode_stats = geocoder.geocode_all(merged_stores)

        # full_sync 후에도 매장·카테고리·주소·좌표 변화가 전혀 없으면 번들 재빌드 생략
        if (
            mode == "full"
            and existing_manifest is not None
            and _stores_fingerprint(merged_stores) == _stores_fingerprint(existing_stores)
        ):
            elapsed = time.monotonic() - started_at
            logger.info(
                "정기 전체 재동기화 결과 데이터 변동이 없어 기존 번들을 유지합니다 (total=%d).",
                prev_total,
            )
            return SyncRunOutcome(
                mode=mode,
                changed=False,
                added_count=0,
                total_count=int(existing_manifest.get("totalCount", prev_total)),
                geocoded_count=prev_geocoded,
                ungeocoded_count=int(existing_manifest.get("ungeocodedCount", 0)),
                version=str(existing_manifest.get("version", "")),
                elapsed_seconds=elapsed,
                geocode_stats=geocode_stats,
                removed_count=0,
            )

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

        # 신규·삭제·좌표개선·건수 변동 또는 최초 수집 완료 시 갱신 요약 알림 발송
        should_notify_summary = notify_on_success and (
            is_initial
            or added_count > 0
            or removed_count > 0
            or outcome.total_count != prev_total
            or outcome.geocoded_count != prev_geocoded
        )
        if should_notify_summary:
            delta = outcome.total_count - prev_total
            delta_str = f"+{delta}" if delta >= 0 else str(delta)
            change_detail = (
                f"신규 +{added_count}건 / 삭제 -{removed_count}건 / 증감 {delta_str}건"
                if removed_count > 0
                else f"신규 +{added_count}건 / 증감 {delta_str}건"
            )
            summary_msg = (
                f"[전남학생교육수당 데이터 갱신 완료]\n"
                f"모드: {_mode_label(mode)} ({change_detail})\n"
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
