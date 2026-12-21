"""scheduler.py 단위 테스트."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
import os
from pathlib import Path
from typing import Optional

import pytest

from pipeline.builder import KST, build_atomic_bundle, load_existing_stores
from pipeline.geocoder import BaseGeocoderClient, GeocodeCache, GeocodeStats, StoreGeocoder
from pipeline.history_store import HistoryStore
from pipeline.jge_fetcher import DomStructureError, JgeFetcher, JgeFetchError, RawStoreRecord
from pipeline.normalizer import NormalizedStore
from pipeline.notifier import BaseNotifier
from pipeline.scheduler import BackgroundSyncScheduler, SyncRunOutcome, SyncState, execute_sync


class SpyNotifier(BaseNotifier):
    def __init__(self) -> None:
        self.info_messages: list[str] = []
        self.error_messages: list[str] = []

    def notify(self, message: str) -> bool:
        self.info_messages.append(message)
        return True

    def notify_error(self, message: str) -> bool:
        self.error_messages.append(message)
        return True


class FakeFetcher(JgeFetcher):
    def __init__(self, batches: list[list[RawStoreRecord]], fail: bool = False) -> None:
        super().__init__(delay_seconds=0.0)
        self._batches = list(batches)
        self._fail = fail

    def fetch_full_with_categories(self, max_pages_per_category=None):
        if self._fail:
            raise DomStructureError("테이블 구조 변경")
        batch = self._batches.pop(0)
        self.last_source_total_count = len(batch)
        return batch


class FakeGeoClient(BaseGeocoderClient):
    def __init__(self, fail_all: bool = False) -> None:
        self.fail_all = fail_all
        self.calls = 0

    def geocode_address(self, query: str) -> Optional[tuple[float, float]]:
        self.calls += 1
        if self.fail_all:
            return None
        return (34.7604, 127.6622)


def test_execute_sync_initial_unchanged_added_and_replaced_flow(tmp_path: Path):
    """최초 수집 -> 무변경 스킵 -> 신규 추가(기존 좌표 재활용) -> 삭제+신규 동시 감지 전체 흐름 검증."""
    public_dir = tmp_path / "public"
    cache_dir = tmp_path / "cache"
    notifier = SpyNotifier()

    batch1_initial = [
        RawStoreRecord(1, "여수", "비티알골프", "스포츠용품점", "여수시 망마로 61", "체육용품"),
    ]
    batch2_unchanged = [
        RawStoreRecord(99, "여수", "비티알골프", "스포츠용품점", "전라남도 여수시 망마로 61", "체육용품"),
    ]
    batch3_added = [
        RawStoreRecord(2, "여수", "여수서점", "서점", "여수시 중앙로 10", "교육활동"),
        RawStoreRecord(1, "여수", "비티알골프", "스포츠용품점", "여수시 망마로 61", "체육용품"),
    ]
    batch4_replaced = [
        RawStoreRecord(2, "순천", "순천서점", "서점", "순천시 중앙로 20", "교육활동"),
        RawStoreRecord(1, "여수", "여수서점", "서점", "여수시 중앙로 10", "교육활동"),
    ]

    fetcher = FakeFetcher([batch1_initial, batch2_unchanged, batch3_added, batch4_replaced])
    geo_client = FakeGeoClient()
    geocoder = StoreGeocoder(
        client=geo_client,
        cache=GeocodeCache(cache_dir / "geocode_cache.json"),
        request_delay_seconds=0.0,
        retry_failed_cache=True,
    )

    # 1. 최초 전체 수집 -> 요약 알림 발송
    out1 = execute_sync(fetcher, geocoder, public_dir, notifier=notifier)
    assert out1.mode == "initial"
    assert out1.changed is True
    assert out1.added_count == 1
    assert out1.total_count == 1
    assert geo_client.calls == 1
    assert len(notifier.info_messages) == 1
    assert "최초 전체 수집" in notifier.info_messages[0]

    # 2. 순번·접두사만 달라지고 실제 내용이 동일하면 재빌드·알림 생략 + API 0호출
    geo_client.calls = 0
    out2 = execute_sync(fetcher, geocoder, public_dir, notifier=notifier)
    assert out2.mode == "full"
    assert out2.changed is False
    assert out2.version == out1.version
    assert geo_client.calls == 0
    assert len(notifier.info_messages) == 1

    # 3. 신규 1건 추가 -> 기존 매장 좌표 재활용(신규 1건만 지오코딩) + 요약 알림 발송
    geo_client.calls = 0
    out3 = execute_sync(fetcher, geocoder, public_dir, notifier=notifier)
    assert out3.mode == "full"
    assert out3.changed is True
    assert out3.added_count == 1
    assert out3.removed_count == 0
    assert out3.total_count == 2
    assert geo_client.calls == 1
    assert len(notifier.info_messages) == 2
    assert "신규 +1건" in notifier.info_messages[1]

    # 4. 1건 폐업 삭제 + 1건 신규로 총 건수 동일(2 -> 2) -> 신규 +1 / 삭제 -1 정확 감지 및 알림
    out4 = execute_sync(fetcher, geocoder, public_dir, notifier=notifier)
    assert out4.changed is True
    assert out4.added_count == 1
    assert out4.removed_count == 1
    assert out4.total_count == 2
    assert len(notifier.info_messages) == 3
    assert "신규 +1건 / 삭제 -1건" in notifier.info_messages[2]
    assert {s.name for s in load_existing_stores(public_dir)} == {"여수서점", "순천서점"}
    assert len(notifier.error_messages) == 0


def test_execute_sync_notifies_error_on_fetch_failure_and_high_geocode_fail_rate(tmp_path: Path):
    public_dir = tmp_path / "public"
    cache_dir = tmp_path / "cache"
    notifier = SpyNotifier()

    # 1. 크롤링 DOM 변경 오류 시 notify_error 호출
    failing_fetcher = FakeFetcher([], fail=True)
    geocoder = StoreGeocoder(
        client=FakeGeoClient(),
        cache=GeocodeCache(cache_dir / "geocode_cache.json"),
        request_delay_seconds=0.0,
    )
    with pytest.raises(DomStructureError):
        execute_sync(failing_fetcher, geocoder, public_dir, notifier=notifier)
    assert len(notifier.error_messages) == 1
    assert "DomStructureError" in notifier.error_messages[0]

    # 2. 지오코딩 실패율 임계치(10%) 초과 시 경고(오류) 알림 발송
    ok_fetcher = FakeFetcher(
        [[RawStoreRecord(200, "여수", "실패매장", "서점", "알수없는곳", "교육활동")]]
    )
    failing_geocoder = StoreGeocoder(
        client=FakeGeoClient(fail_all=True),
        cache=GeocodeCache(cache_dir / "geocode_cache2.json"),
        request_delay_seconds=0.0,
    )
    execute_sync(
        ok_fetcher,
        failing_geocoder,
        public_dir,
        notifier=notifier,
        geocode_fail_rate_threshold=0.10,
    )
    assert len(notifier.error_messages) == 2
    assert "지오코딩 실패율 경고" in notifier.error_messages[1]


def test_background_scheduler_trigger_once_updates_state(tmp_path: Path):
    public_dir = tmp_path / "public"
    cache_dir = tmp_path / "cache"
    state = SyncState(public_dir)
    fetcher = FakeFetcher(
        [[RawStoreRecord(1, "여수", "여수문구", "문방구", "여수시 중앙로 1", "교육활동")]]
    )
    geocoder = StoreGeocoder(
        client=FakeGeoClient(),
        cache=GeocodeCache(cache_dir / "geocode_cache.json"),
        request_delay_seconds=0.0,
    )

    scheduler = BackgroundSyncScheduler(
        sync_fn=lambda: execute_sync(fetcher, geocoder, public_dir),
        state=state,
        public_dir=public_dir,
    )
    outcome = scheduler.trigger_once()
    assert outcome is not None
    assert outcome.total_count == 1
    snap = state.snapshot()
    assert snap["lastSyncStatus"] == "success"
    assert snap["totalCount"] == 1
    assert snap["geocodedCount"] == 1


def test_sync_state_refreshes_when_manifest_updated_externally(tmp_path: Path):
    """수동 CLI 등으로 manifest.json이 외부 갱신되면 SyncState.snapshot()이 최신 메타를 반영한다."""
    public_dir = tmp_path / "public"
    state = SyncState(public_dir)
    assert state.snapshot()["totalCount"] == 0

    artifact = build_atomic_bundle(
        stores=[
            NormalizedStore(
                id="ext1",
                source_seq_no=1,
                name="수동빌드서점",
                category="EDUCATION",
                raw_category="서점",
                sigungu="목포시",
                address="전남광주통합특별시 목포시 원산로 1",
                latitude=34.8118,
                longitude=126.3922,
            )
        ],
        output_dir=public_dir,
    )
    st = artifact.manifest_path.stat()
    os.utime(artifact.manifest_path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))

    snap = state.snapshot()
    assert snap["totalCount"] == 1
    assert snap["geocodedCount"] == 1
    assert snap["datasetVersion"] == artifact.manifest["version"]


def test_execute_sync_blocks_empty_and_sudden_drop_protecting_bundle(tmp_path: Path):
    """수집 결과가 0건이거나 기존 대비 50% 미만 급감 시 기존 정상 번들을 덮어쓰지 않고 오류를 알린다."""
    public_dir = tmp_path / "public"
    cache_dir = tmp_path / "cache"
    notifier = SpyNotifier()

    initial_120 = [
        RawStoreRecord(i, "여수", f"여수매장{i}", "서점", f"여수시 중앙로 {i}", "교육활동")
        for i in range(1, 121)
    ]
    sudden_drop_10 = initial_120[:10]

    fetcher = FakeFetcher([initial_120, [], sudden_drop_10])
    geocoder = StoreGeocoder(
        client=FakeGeoClient(),
        cache=GeocodeCache(cache_dir / "geocode_cache.json"),
        request_delay_seconds=0.0,
    )

    out1 = execute_sync(fetcher, geocoder, public_dir, notifier=notifier)
    assert out1.total_count == 120

    # 1. 빈 수집(0건) 차단
    with pytest.raises(JgeFetchError):
        execute_sync(fetcher, geocoder, public_dir, notifier=notifier)
    assert len(load_existing_stores(public_dir)) == 120

    # 2. 급감(120 -> 10건) 차단
    with pytest.raises(JgeFetchError):
        execute_sync(fetcher, geocoder, public_dir, notifier=notifier)
    assert len(load_existing_stores(public_dir)) == 120
    assert len(notifier.error_messages) == 2


def test_execute_sync_recovers_corrupted_bundle_and_notifies_category_update(tmp_path: Path):
    """stores.json.gz 손상 시 자가 복구하고, 카테고리 수정만 발생해도 요약 알림을 발송한다."""
    public_dir = tmp_path / "public"
    cache_dir = tmp_path / "cache"
    notifier = SpyNotifier()

    batch1 = [
        RawStoreRecord(1, "여수", "여수매장", "기타업종", "여수시 중앙로 1", None),
    ]
    batch2_category_updated = [
        RawStoreRecord(1, "여수", "여수매장", "서점", "여수시 중앙로 1", "교육활동"),
    ]

    fetcher = FakeFetcher([batch1, batch2_category_updated, batch2_category_updated])
    geocoder = StoreGeocoder(
        client=FakeGeoClient(),
        cache=GeocodeCache(cache_dir / "geocode_cache.json"),
        request_delay_seconds=0.0,
    )

    execute_sync(fetcher, geocoder, public_dir, notifier=notifier)
    assert len(notifier.info_messages) == 1

    # 1. 카테고리만 변경(OTHER -> EDUCATION)돼도 번들 갱신 + 정보수정 요약 알림 발송
    out2 = execute_sync(fetcher, geocoder, public_dir, notifier=notifier)
    assert out2.changed is True
    assert out2.added_count == 0
    assert out2.removed_count == 0
    assert out2.updated_count == 1
    assert len(notifier.info_messages) == 2
    assert "정보수정 1건" in notifier.info_messages[1]

    # 2. stores.json.gz 가 손상되어도 다음 전체 재동기화에서 예외 없이 자가 복구
    (public_dir / "stores.json.gz").write_bytes(b"corrupted-gzip")
    out3 = execute_sync(fetcher, geocoder, public_dir, notifier=notifier)
    assert out3.changed is True
    assert len(load_existing_stores(public_dir)) == 1


def test_background_scheduler_preserves_remaining_wait_across_restarts(tmp_path: Path):
    """컨테이너 재시작 시 manifest.json 생성 시각 기준으로 남은 대기 시간만 계산한다."""
    public_dir = tmp_path / "public"
    state = SyncState(public_dir)
    scheduler = BackgroundSyncScheduler(
        sync_fn=lambda: None,  # type: ignore[arg-type, return-value]
        state=state,
        public_dir=public_dir,
        interval_hours=168.0,
    )

    # manifest 없으면 전체 주기 반환
    assert scheduler._compute_initial_wait_seconds() == pytest.approx(168.0 * 3600.0)

    generated_at = datetime(2026, 12, 1, 12, 0, 0, tzinfo=KST)
    build_atomic_bundle(
        stores=[
            NormalizedStore(
                id="t1",
                source_seq_no=1,
                name="여수서점",
                category="EDUCATION",
                raw_category="서점",
                sigungu="여수시",
                address="전남광주통합특별시 여수시 중앙로 1",
                latitude=34.7604,
                longitude=127.6622,
            )
        ],
        output_dir=public_dir,
        now=generated_at,
    )

    # 3일(72시간) 경과 -> 남은 시간 4일(96시간)
    now_after_3d = generated_at + timedelta(hours=72)
    assert scheduler._compute_initial_wait_seconds(now=now_after_3d) == pytest.approx(
        96.0 * 3600.0
    )

    # 8일(192시간) 경과 -> 즉시 실행(0초)
    now_after_8d = generated_at + timedelta(hours=192)
    assert scheduler._compute_initial_wait_seconds(now=now_after_8d) == 0.0

    # 단, 7일째에 변동 없음(no_change) 완료 회차가 HistoryStore에 있으면 남은 시간은 6일(144시간)
    history = HistoryStore(tmp_path / "history" / "edumap_history.db")
    no_change_at = generated_at + timedelta(hours=168)
    run_id = history.start_run(mode="full", trigger_source="scheduler", started_at=no_change_at)
    history.complete_run(
        run_id,
        changed=False,
        version="v1",
        total_count=1,
        added_count=0,
        updated_count=0,
        removed_count=0,
        geocoded_count=1,
        ungeocoded_count=0,
        elapsed_seconds=1.0,
        geocode_stats=GeocodeStats(total=1, cache_hits=1, api_calls=0, succeeded=1, failed=0),
        merged_stores=[],
        added_ids=set(),
        updated_ids=set(),
        removed_stores=[],
        finished_at=no_change_at,
    )
    scheduler_with_history = BackgroundSyncScheduler(
        sync_fn=lambda: None,  # type: ignore[arg-type, return-value]
        state=state,
        public_dir=public_dir,
        interval_hours=168.0,
        history_store=history,
    )
    assert scheduler_with_history._compute_initial_wait_seconds(now=now_after_8d) == pytest.approx(
        144.0 * 3600.0
    )


def test_execute_sync_emits_start_finish_change_counts_and_error_logs(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    """수집 시작/종료, 변동 건수(신규·삭제·수정), 실패율 경고 및 예외 에러 로그 기록을 검증한다."""
    public_dir = tmp_path / "public"
    cache_dir = tmp_path / "cache"

    batch1 = [
        RawStoreRecord(1, "여수", "여수서점", "서점", "여수시 중앙로 1", "교육활동"),
    ]
    batch2_unchanged = [
        RawStoreRecord(1, "여수", "여수서점", "서점", "여수시 중앙로 1", "교육활동"),
    ]
    batch3_changed = [
        RawStoreRecord(1, "여수", "여수서점", "문방구", "여수시 중앙로 1", "교육활동"),
        RawStoreRecord(2, "순천", "순천서점", "서점", "순천시 중앙로 2", "교육활동"),
    ]

    fetcher = FakeFetcher([batch1, batch2_unchanged, batch3_changed])
    geocoder = StoreGeocoder(
        client=FakeGeoClient(),
        cache=GeocodeCache(cache_dir / "geocode_cache.json"),
        request_delay_seconds=0.0,
    )

    with caplog.at_level(logging.INFO, logger="pipeline.scheduler"):
        # 1. 최초 수집
        execute_sync(fetcher, geocoder, public_dir)
        assert any("데이터 수집 시작" in r.message for r in caplog.records)
        assert any(
            "데이터 수집 종료 - 번들 갱신 완료" in r.message and "신규=+1" in r.message
            for r in caplog.records
        )

        # 2. 변동 없음
        caplog.clear()
        execute_sync(fetcher, geocoder, public_dir)
        assert any("데이터 수집 시작" in r.message for r in caplog.records)
        assert any("데이터 수집 종료 - 변동 없음" in r.message for r in caplog.records)

        # 3. 신규 +1, 수정 1
        caplog.clear()
        execute_sync(fetcher, geocoder, public_dir)
        assert any(
            "데이터 수집 종료 - 번들 갱신 완료" in r.message
            and "신규=+1" in r.message
            and "수정=1" in r.message
            for r in caplog.records
        )

        # 4. 크롤링 오류 -> ERROR 로그
        caplog.clear()
        with pytest.raises(DomStructureError):
            execute_sync(FakeFetcher([], fail=True), geocoder, public_dir)
        assert any(
            r.levelno == logging.ERROR and "데이터 수집 실패" in r.message
            for r in caplog.records
        )

        # 5. 지오코딩 실패율 임계치 초과 -> ERROR 로그
        caplog.clear()
        fail_fetcher = FakeFetcher(
            [[RawStoreRecord(10, "목포", "미확인매장", "서점", "알수없는주소", "교육활동")]]
        )
        fail_geocoder = StoreGeocoder(
            client=FakeGeoClient(fail_all=True),
            cache=GeocodeCache(cache_dir / "geocode_cache_fail.json"),
            request_delay_seconds=0.0,
        )
        execute_sync(
            fail_fetcher,
            fail_geocoder,
            tmp_path / "public_fail",
            geocode_fail_rate_threshold=0.10,
        )
        assert any(
            r.levelno == logging.ERROR and "지오코딩 실패율 임계치 초과" in r.message
            for r in caplog.records
        )


def test_execute_sync_records_to_history_store_for_changed_unchanged_and_failed(tmp_path: Path):
    """execute_sync 실행 결과가 HistoryStore에 최초·무변경·실패까지 정확히 누적 기록된다."""
    public_dir = tmp_path / "public"
    cache_dir = tmp_path / "cache"
    history = HistoryStore(tmp_path / "history" / "edumap_history.db")

    batch1 = [RawStoreRecord(1, "여수", "여수서점", "서점", "여수시 중앙로 1", "교육활동")]
    batch2 = [RawStoreRecord(1, "여수", "여수서점", "서점", "여수시 중앙로 1", "교육활동")]

    fetcher = FakeFetcher([batch1, batch2])
    geocoder = StoreGeocoder(
        client=FakeGeoClient(),
        cache=GeocodeCache(cache_dir / "geocode_cache.json"),
        request_delay_seconds=0.0,
    )

    execute_sync(fetcher, geocoder, public_dir, history_store=history, trigger_source="scheduler")
    execute_sync(fetcher, geocoder, public_dir, history_store=history, trigger_source="admin")
    with pytest.raises(DomStructureError):
        execute_sync(FakeFetcher([], fail=True), geocoder, public_dir, history_store=history, trigger_source="cli")

    runs = history.list_runs()["items"]
    assert len(runs) == 3
    assert [r["status"] for r in runs] == ["failed", "no_change", "success"]
    assert [r["triggerSource"] for r in runs] == ["cli", "admin", "scheduler"]


def test_scheduler_backoff_process_lock_and_notifier_error_isolation(tmp_path: Path):
    """실패 시 지수 백오프, 프로세스 락 중복 차단, 알림 예외 시 성공 회차 보호를 검증한다."""
    from pipeline.scheduler import SyncAlreadyRunningError, SyncProcessLock

    public_dir = tmp_path / "public"
    cache_dir = tmp_path / "cache"
    history = HistoryStore(tmp_path / "history" / "edumap_history.db")

    # 1. 프로세스 락 중복 획득 차단
    lock_path = tmp_path / ".sync.lock"
    lock1 = SyncProcessLock(lock_path)
    lock2 = SyncProcessLock(lock_path)
    with lock1:
        with pytest.raises(SyncAlreadyRunningError):
            lock2.acquire()
    # 해제 후 재획득 가능
    with lock2:
        pass

    # 2. 알림 발송에서 예외가 발생해도 이미 배포된 회차는 success 유지
    class BrokenNotifier(BaseNotifier):
        def notify(self, message: str) -> bool:
            raise RuntimeError("알림 서버 장애")

        def notify_error(self, message: str) -> bool:
            raise RuntimeError("알림 서버 장애")

    fetcher = FakeFetcher([[RawStoreRecord(1, "여수", "여수서점", "서점", "여수시 중앙로 1", "교육활동")]])
    geocoder = StoreGeocoder(
        client=FakeGeoClient(),
        cache=GeocodeCache(cache_dir / "geocode_cache.json"),
        request_delay_seconds=0.0,
    )
    outcome = execute_sync(
        fetcher,
        geocoder,
        public_dir,
        notifier=BrokenNotifier(),
        history_store=history,
    )
    assert outcome.changed is True
    assert history.list_runs()["items"][0]["status"] == "success"

    # 3. 스케줄러 실패 시 지수 백오프 계산 (빈 번들 10분->20분, 기존 번들 1시간->2시간)
    empty_dir = tmp_path / "empty_public"
    sched_empty = BackgroundSyncScheduler(
        sync_fn=lambda: outcome,
        state=SyncState(empty_dir),
        public_dir=empty_dir,
        interval_hours=168.0,
    )
    assert sched_empty._compute_next_wait_seconds(None) == 600.0
    assert sched_empty._compute_next_wait_seconds(None) == 1200.0
    assert sched_empty._compute_next_wait_seconds(outcome) == 168.0 * 3600.0

    sched_existing = BackgroundSyncScheduler(
        sync_fn=lambda: outcome,
        state=SyncState(public_dir),
        public_dir=public_dir,
        interval_hours=168.0,
    )
    assert sched_existing._compute_next_wait_seconds(None) == 3600.0
    assert sched_existing._compute_next_wait_seconds(None) == 7200.0


def test_s01_s02_s04_busy_skip_external_recovery_manual_reschedule_and_lock_size(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """S-01(락 경합 busy 분리·외부 갱신 자동 복구), S-02(수동 수집 성공 시 백오프·타이머 리셋),
    S-03(MIN_RETENTION_RATIO env), S-04(락 파일 크기 고정·is_locked) 검증."""
    import threading
    from pipeline.scheduler import (
        SyncAlreadyRunningError,
        SyncProcessLock,
        SyncRunOutcome,
        load_min_retention_ratio_from_env,
    )

    public_dir = tmp_path / "public"
    lock_path = tmp_path / ".sync.lock"

    # S-04: 반복 락 획득/해제 시 파일 크기가 무한 증가하지 않고 is_locked가 정확히 판별됨
    lock = SyncProcessLock(lock_path)
    for _ in range(5):
        assert SyncProcessLock.is_locked(lock_path) is False
        with lock:
            assert SyncProcessLock.is_locked(lock_path) is True
        assert SyncProcessLock.is_locked(lock_path) is False
    assert lock_path.stat().st_size <= 1

    # S-01(1): SyncAlreadyRunningError는 failed가 아닌 busy로 처리(lastError/백오프 오염 없음)
    state = SyncState(public_dir)

    def _raise_busy(trigger_source: str = "scheduler"):
        raise SyncAlreadyRunningError("CLI 실행 중")

    sched_busy = BackgroundSyncScheduler(
        sync_fn=_raise_busy,
        state=state,
        public_dir=public_dir,
        interval_hours=168.0,
    )
    res = sched_busy._dispatch_once("scheduler")
    assert res.status == "busy"
    assert sched_busy._consecutive_failures == 0
    assert state.snapshot()["lastError"] is None
    assert state.snapshot()["syncInProgress"] is False
    assert sched_busy._compute_next_wait_for_result(res) == 300.0

    # S-01(2): failed 상태에서 외부 CLI가 최신 manifest.json을 작성하면 자동 복구됨
    state.mark_failed("RuntimeError: transient")
    assert state.snapshot()["lastSyncStatus"] == "failed"
    build_atomic_bundle(
        stores=[
            NormalizedStore("s1", 1, "여수서점", "EDUCATION", "서점", "여수시", "전남광주통합특별시 여수시 중앙로 1", latitude=34.76, longitude=127.66)
        ],
        output_dir=public_dir,
        now=datetime.now(KST) + timedelta(minutes=1),
    )
    snap_recovered = state.snapshot()
    assert snap_recovered["lastSyncStatus"] == "ready"
    assert snap_recovered["lastError"] is None

    # S-02: 실패 백오프 상태에서 trigger_async() 성공 시 _consecutive_failures=0 리셋 및 nextSyncAt 갱신
    done_evt = threading.Event()
    ok_outcome = SyncRunOutcome(
        mode="full",
        changed=False,
        added_count=0,
        total_count=1,
        geocoded_count=1,
        ungeocoded_count=0,
        version="v-ok",
        elapsed_seconds=0.1,
        geocode_stats=GeocodeStats(total=1, cache_hits=1, api_calls=0, succeeded=1, failed=0),
    )

    def _ok_sync(trigger_source: str = "admin") -> SyncRunOutcome:
        done_evt.set()
        return ok_outcome

    sched_manual = BackgroundSyncScheduler(
        sync_fn=_ok_sync,
        state=state,
        public_dir=public_dir,
        interval_hours=24.0,
        run_on_startup_if_empty=False,
    )
    sched_manual._consecutive_failures = 3
    assert sched_manual.trigger_async(trigger_source="admin") is True
    assert done_evt.wait(timeout=3.0)
    if sched_manual._manual_thread is not None:
        sched_manual._manual_thread.join(timeout=3.0)
    assert sched_manual._consecutive_failures == 0
    assert state.admin_snapshot()["nextSyncAt"] is not None

    # S-03: MIN_RETENTION_RATIO 환경변수 파싱 및 범위 클램프 검증
    monkeypatch.setenv("MIN_RETENTION_RATIO", "0.85")
    assert load_min_retention_ratio_from_env() == pytest.approx(0.85)
    monkeypatch.setenv("MIN_RETENTION_RATIO", "1.5")
    assert load_min_retention_ratio_from_env() == pytest.approx(1.0)
    monkeypatch.setenv("MIN_RETENTION_RATIO", "invalid")
    assert load_min_retention_ratio_from_env() == pytest.approx(0.70)


def test_d2_build_dataset_empty_env_vars_and_d3_no_change_ungeocoded_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """D-2(build_dataset.py 빈 환경변수 안전 파싱) 및 D-3(no_change 구버전 manifest ungeocodedCount 폴백) 검증."""
    import json
    from scripts.build_dataset import parse_args

    # D-2: 빈 문자열/잘못된 환경변수가 있어도 크래시 없이 기본값으로 폴백
    monkeypatch.setenv("FETCH_DELAY_SECONDS", "")
    monkeypatch.setenv("CHECKPOINT_EVERY", "")
    monkeypatch.setenv("GEOCODE_FAILED_RETRY_DAYS", "not-a-number")
    monkeypatch.setenv("GEOCODER_PROVIDER", "")
    args = parse_args([])
    assert args.delay == pytest.approx(0.4)
    assert args.checkpoint_every == 100
    assert args.retry_failed_days == 14
    assert args.geocoder == "kakao"

    # D-3: 기존 manifest.json에 ungeocodedCount 키가 없어도 total - geocoded로 정확히 폴백
    public_dir = tmp_path / "public"
    cache_dir = tmp_path / "cache"
    records = [
        RawStoreRecord(1, "여수", "여수서점", "서점", "전남광주통합특별시 여수시 중앙로 1", "교육활동"),
        RawStoreRecord(2, "전남 외", "온라인티켓", "예매", "https://example.com", "예술 체험활동"),
    ]

    class SimpleFetcher:
        last_source_total_count = 2

        def fetch_full_with_categories(self, max_pages_per_category=None):
            return records

    class SimpleGeoClient(BaseGeocoderClient):
        def geocode_address(self, query: str, expected_sigungu=None):
            if "여수시 중앙로 1" in query:
                return (34.7604, 127.6622)
            return None

    geocoder = StoreGeocoder(
        client=SimpleGeoClient(),
        cache=GeocodeCache(cache_dir / "geocode_cache.json"),
        request_delay_seconds=0.0,
    )
    execute_sync(SimpleFetcher(), geocoder, public_dir)  # type: ignore[arg-type]

    manifest_path = public_dir / "manifest.json"
    manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_data.pop("ungeocodedCount", None)
    manifest_path.write_text(json.dumps(manifest_data, ensure_ascii=False), encoding="utf-8")

    outcome = execute_sync(SimpleFetcher(), geocoder, public_dir)  # type: ignore[arg-type]
    assert outcome.changed is False
    assert outcome.total_count == 2
    assert outcome.geocoded_count == 1
    assert outcome.ungeocoded_count == 1


def test_sync_state_recovers_on_cli_no_change_and_zero_geocoded_guard(tmp_path: Path):
    """외부 CLI no_change 복구 시 SyncState failed->ready 자동 복구 및 대규모 좌표 0건 번들 배포 차단 검증."""
    from pipeline.geocoder import GeocoderError

    public_dir = tmp_path / "public"
    history = HistoryStore(tmp_path / "history" / "edumap_history.db")
    state = SyncState(public_dir, history_store=history)

    # 1. failed 상태에서 외부 CLI가 no_change 회차를 성공적으로 완료(manifest mtime 불변)
    state.mark_failed("RuntimeError: transient")
    assert state.snapshot()["lastSyncStatus"] == "failed"

    r_ok = history.start_run(mode="full", trigger_source="cli")
    history.complete_run(
        r_ok,
        changed=False,
        version="v1",
        total_count=1,
        added_count=0,
        updated_count=0,
        removed_count=0,
        geocoded_count=1,
        ungeocoded_count=0,
        elapsed_seconds=0.5,
        geocode_stats=GeocodeStats(total=1, cache_hits=1, api_calls=0, succeeded=1, failed=0),
        merged_stores=[],
        added_ids=set(),
        updated_ids=set(),
        removed_stores=[],
        finished_at=datetime.now(KST) + timedelta(seconds=5),
    )
    recovered = state.snapshot()
    assert recovered["lastSyncStatus"] == "ready"
    assert recovered["lastError"] is None

    # 2. 실지오코더로 100건 이상 수집했는데 좌표 성공이 0건이면 배포 차단
    bulk_records = [
        RawStoreRecord(i, "여수", f"테스트매장{i}", "서점", f"전남광주통합특별시 여수시 중앙로 {i}", "교육활동")
        for i in range(1, 105)
    ]
    bulk_fetcher = FakeFetcher([bulk_records])
    bulk_geocoder = StoreGeocoder(
        client=FakeGeoClient(fail_all=True),
        cache=GeocodeCache(tmp_path / "cache" / "bulk.json"),
        request_delay_seconds=0.0,
    )
    with pytest.raises(GeocoderError, match="좌표 변환 성공이 0건"):
        execute_sync(bulk_fetcher, bulk_geocoder, public_dir)
    assert not (public_dir / "manifest.json").exists()


def test_s1_s4_sync_state_cli_last_sync_at_and_scheduler_stop_event_propagation(tmp_path: Path):
    """S-1(success 상태에서 외부 CLI 갱신 시 lastSyncAt 동기화) 및 S-4(stop_event 전달) 검증."""
    import os
    import threading
    from pipeline.builder import build_atomic_bundle

    public_dir = tmp_path / "public"
    s1 = NormalizedStore("id1", 1, "여수서점", "EDUCATION", "서점", "여수시", "전남광주통합특별시 여수시 중앙로 1", latitude=34.7604, longitude=127.6622)
    t1 = datetime(2026, 12, 1, 9, 0, 0, tzinfo=KST)
    t2 = datetime(2026, 12, 2, 12, 30, 0, tzinfo=KST)

    art1 = build_atomic_bundle([s1], public_dir, now=t1)
    state = SyncState(public_dir)
    state.mark_succeeded(art1.manifest)
    state._last_sync_at = t1.isoformat(timespec="seconds")

    # 외부 CLI가 t2 시각으로 새 번들을 배포 (mtime_ns 강제 증가)
    art2 = build_atomic_bundle([s1], public_dir, now=t2)
    manifest_path = public_dir / "manifest.json"
    st = manifest_path.stat()
    os.utime(manifest_path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))

    snap = state.snapshot()
    assert snap["datasetVersion"] == art2.manifest["version"]
    assert snap["lastSyncAt"] == t2.isoformat(timespec="seconds")

    # S-4: BackgroundSyncScheduler._invoke_sync_fn이 stop_event 파라미터를 전달
    received_stop_event: list[threading.Event] = []

    def _sync_with_stop(trigger_source: str = "scheduler", stop_event: threading.Event | None = None):
        assert stop_event is not None
        received_stop_event.append(stop_event)
        return SyncRunOutcome(
            mode="full",
            changed=False,
            added_count=0,
            total_count=1,
            geocoded_count=1,
            ungeocoded_count=0,
            version=art2.manifest["version"],
            elapsed_seconds=0.1,
            geocode_stats=GeocodeStats(total=1, cache_hits=1, api_calls=0, succeeded=1, failed=0),
        )

    sched = BackgroundSyncScheduler(
        sync_fn=_sync_with_stop,
        state=state,
        public_dir=public_dir,
    )
    assert sched.trigger_once() is not None
    assert len(received_stop_event) == 1
    assert received_stop_event[0] is sched.stop_event
    sched.stop(timeout=1.0)
    assert sched.stop_event.is_set()


def test_h3_h4_l4_lightweight_history_recovery_missing_gz_detection_and_empty_data_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """H-3(SyncState 경량 get_latest_completed_run 사용), H-4(stores.json.gz 유실/손상 감지),
    L-4(빈 DATA_DIR='' 안전 폴백) 검증."""
    from pipeline.logging_config import load_log_config_from_env
    from scripts.build_dataset import _load_env_file_if_present

    public_dir = tmp_path / "public"
    history = HistoryStore(tmp_path / "history" / "edumap_history.db")

    # H-3: failed 상태 외부 복구 시 get_overview_stats() 대신 경량 get_latest_completed_run()만 호출
    overview_called = False
    orig_overview = history.get_overview_stats

    def _forbid_overview():
        nonlocal overview_called
        overview_called = True
        return orig_overview()

    history.get_overview_stats = _forbid_overview  # type: ignore[method-assign]
    state = SyncState(public_dir, history_store=history)
    state.mark_failed("RuntimeError: fail")

    r_ok = history.start_run(mode="full", trigger_source="cli")
    history.complete_run(
        r_ok,
        changed=False,
        version="v-light",
        total_count=1,
        added_count=0,
        updated_count=0,
        removed_count=0,
        geocoded_count=1,
        ungeocoded_count=0,
        elapsed_seconds=0.2,
        geocode_stats=GeocodeStats(total=1, cache_hits=1, api_calls=0, succeeded=1, failed=0),
        merged_stores=[],
        added_ids=set(),
        updated_ids=set(),
        removed_stores=[],
        finished_at=datetime.now(KST) + timedelta(seconds=5),
    )
    snap = state.snapshot()
    assert snap["lastSyncStatus"] == "ready"
    assert overview_called is False

    # H-4: manifest.json은 존재하지만 stores.json.gz가 유실/손상되면 _has_valid_bundle() == False
    build_atomic_bundle(
        stores=[
            NormalizedStore("s1", 1, "여수서점", "EDUCATION", "서점", "여수시", "전남광주통합특별시 여수시 중앙로 1", latitude=34.76, longitude=127.66)
        ],
        output_dir=public_dir,
    )
    sched = BackgroundSyncScheduler(
        sync_fn=lambda: None,  # type: ignore[arg-type, return-value]
        state=state,
        public_dir=public_dir,
        history_store=history,
    )
    assert sched._has_valid_bundle() is True
    (public_dir / "stores.json.gz").unlink()
    assert sched._has_valid_bundle() is False
    # _compute_initial_wait_seconds 역시 get_overview_stats()를 호출하지 않아야 함
    _ = sched._compute_initial_wait_seconds()
    assert overview_called is False

    # L-4: DATA_DIR="" 빈 문자열일 때 현재 디렉터리(".")가 아닌 "/data"로 안전 폴백
    monkeypatch.setenv("DATA_DIR", "")
    monkeypatch.delenv("LOG_DIR", raising=False)
    log_cfg = load_log_config_from_env()
    assert log_cfg.log_dir == Path("/data") / "logs"
    # 파일 없는 기본 경로에서도 예외 없이 종료
    _load_env_file_if_present()


def test_lightweight_bundle_check_and_sync_progress_reporting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """_has_valid_bundle() 경량 헤더 검증(전체 JSON 파싱 생략) 및 실시간 진행률 콜백 전파를 검증한다."""
    import pipeline.scheduler as sched_mod

    public_dir = tmp_path / "public"
    cache_dir = tmp_path / "cache"
    build_atomic_bundle(
        stores=[
            NormalizedStore("s1", 1, "여수서점", "EDUCATION", "서점", "여수시", "전남광주통합특별시 여수시 중앙로 1", latitude=34.76, longitude=127.66)
        ],
        output_dir=public_dir,
    )

    state = SyncState(public_dir)
    sched = BackgroundSyncScheduler(
        sync_fn=lambda: None,  # type: ignore[arg-type, return-value]
        state=state,
        public_dir=public_dir,
    )

    # 1. 기본 경량 _has_valid_bundle()은 load_existing_stores()를 호출하지 않고 True 반환
    called_full_load = False
    orig_load_stores = sched_mod.load_existing_stores

    def _spy_load_stores(p: Path):
        nonlocal called_full_load
        called_full_load = True
        return orig_load_stores(p)

    monkeypatch.setattr(sched_mod, "load_existing_stores", _spy_load_stores)
    assert sched._has_valid_bundle() is True
    assert called_full_load is False
    # deep_verify=True일 때만 복원 검증 수행
    assert sched._has_valid_bundle(deep_verify=True) is True
    assert called_full_load is True

    # 손상된 gzip 매직 바이트 파일은 경량 검증에서도 즉시 False
    (public_dir / "stores.json.gz").write_bytes(b"not-a-gzip-file-at-all-123456")
    assert sched._has_valid_bundle() is False

    # 2. execute_sync 진행률 콜백 및 SyncState admin_snapshot 노출 검증
    phases: list[tuple[str, int, int]] = []
    pub2 = tmp_path / "public2"
    fetcher = FakeFetcher([[RawStoreRecord(1, "여수", "여수서점", "서점", "여수시 중앙로 1", "교육활동")]])
    geocoder = StoreGeocoder(
        client=FakeGeoClient(),
        cache=GeocodeCache(cache_dir / "prog.db"),
        request_delay_seconds=0.0,
    )
    state.mark_started()
    assert state.admin_snapshot()["syncPhase"] == "starting"

    def _on_progress(phase: str, processed: int, total: int, detail: str | None) -> None:
        phases.append((phase, processed, total))
        state.set_progress(phase, processed, total, detail)

    execute_sync(fetcher, geocoder, pub2, progress_callback=_on_progress)
    phase_names = [p[0] for p in phases]
    assert "fetching" in phase_names
    assert "normalizing" in phase_names
    assert "geocoding" in phase_names
    assert "building" in phase_names
    assert ("geocoding", 1, 1) in phases

    state.mark_succeeded({"version": "v1", "totalCount": 1, "geocodedCount": 1})
    assert state.admin_snapshot()["syncPhase"] is None
    assert state.admin_snapshot()["syncProcessed"] == 0


def test_cli_max_pages_guard_and_interrupted_sync_no_error_notification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """⑤ CLI --max-pages 기본 운영 경로 덮어쓰기 차단 및 ⑥ InterruptedError 정상 종료 시 오류 알림 생략 검증."""
    from scripts.build_dataset import main as cli_main

    # 1. --max-pages로 기본 운영 DATA_DIR/public 덮어쓰기 시도 시 차단
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("LOG_ENABLED", "false")
    with pytest.raises(SystemExit, match="allow-partial-overwrite"):
        cli_main(["--max-pages", "1", "--geocoder", "none"])

    with pytest.raises(SystemExit, match="1 이상"):
        cli_main(["--max-pages", "0", "--output-dir", str(tmp_path / "out"), "--geocoder", "none"])

    # 2. execute_sync 중 InterruptedError 발생 시 이력 DB에는 기록하되 오류 텔레그램 알림은 생략
    class InterruptFetcher:
        last_source_total_count = None

        def fetch_full_with_categories(self, max_pages_per_category=None):
            raise InterruptedError("서버 종료 요청으로 수집 중단")

    public_dir = tmp_path / "public_int"
    history = HistoryStore(tmp_path / "history" / "int.db")
    notifier = SpyNotifier()
    geocoder = StoreGeocoder(
        client=FakeGeoClient(),
        cache=GeocodeCache(tmp_path / "cache" / "int.db"),
        request_delay_seconds=0.0,
    )

    with pytest.raises(InterruptedError):
        execute_sync(
            InterruptFetcher(),  # type: ignore[arg-type]
            geocoder,
            public_dir,
            notifier=notifier,
            history_store=history,
        )
    assert notifier.error_messages == []
    assert notifier.info_messages == []
    runs = history.list_runs()["items"]
    assert len(runs) == 1
    assert runs[0]["status"] == "failed"
    assert runs[0]["errorType"] == "InterruptedError"

    # BackgroundSyncScheduler._run_with_lock_held도 InterruptedError 시 lastSyncStatus='failed'로 오염시키지 않음
    state = SyncState(public_dir)
    sched = BackgroundSyncScheduler(
        sync_fn=lambda trigger_source="scheduler": (_ for _ in ()).throw(InterruptedError("종료")),
        state=state,
        public_dir=public_dir,
    )
    res = sched._dispatch_once("scheduler")
    assert res.status == "busy"
    assert state.snapshot()["lastSyncStatus"] != "failed"
    assert state.snapshot()["lastError"] is None


def test_execute_sync_blocks_incomplete_initial_fetch_against_source_total_count(tmp_path: Path):
    """2-1: 최초 수집(is_initial)에서도 원본 총 건수 대비 수집 건수가 최소 비율 미만이면 불완전 번들 배포를 차단한다."""
    public_dir = tmp_path / "public_incomplete"
    cache_dir = tmp_path / "cache_incomplete"

    class TruncatedInitialFetcher(JgeFetcher):
        def __init__(self) -> None:
            super().__init__(delay_seconds=0.0)

        def fetch_full_with_categories(self, max_pages_per_category=None):
            self.last_source_total_count = 1000
            return [
                RawStoreRecord(i, "여수", f"여수매장{i}", "서점", f"여수시 중앙로 {i}", "교육활동")
                for i in range(1, 51)
            ]

    geocoder = StoreGeocoder(
        client=FakeGeoClient(),
        cache=GeocodeCache(cache_dir / "geocode_cache.db"),
        request_delay_seconds=0.0,
    )

    # max_pages=None 전체 수집에서는 1000건 중 50건(5%)만 수집되어 차단
    with pytest.raises(JgeFetchError, match="원본 전체 건수 대비"):
        execute_sync(TruncatedInitialFetcher(), geocoder, public_dir)
    assert not (public_dir / "manifest.json").exists()

    # max_pages 명시 테스트 수집에서는 부분 수집 허용
    outcome = execute_sync(TruncatedInitialFetcher(), geocoder, public_dir, max_pages=1)
    assert outcome.total_count == 50


def test_cli_partial_guards_history_and_cache_complete_run_retry_and_external_schedule_sync(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """P0 #2(부분 수집 운영 DB/캐시 차단·prune_stale=False), P1 #13(complete_run 재시도/격리),
    P2 #5(외부 CLI 완료 시 스케줄러 타이머 재동기화) 검증."""
    import sqlite3
    from scripts.build_dataset import main as cli_main

    # 1. --max-pages 시 --output-dir을 /data/test_public으로 주더라도 운영 history.db/cache 접근을 차단
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("LOG_ENABLED", "false")
    with pytest.raises(SystemExit, match="운영 이력 DB"):
        cli_main(
            [
                "--max-pages",
                "1",
                "--output-dir",
                str(tmp_path / "test_public"),
                "--cache",
                str(tmp_path / "test_cache" / "c.db"),
                "--geocoder",
                "none",
            ]
        )
    with pytest.raises(SystemExit, match="운영 지오코딩 캐시"):
        cli_main(
            [
                "--max-pages",
                "1",
                "--output-dir",
                str(tmp_path / "isolated" / "public"),
                "--geocoder",
                "none",
            ]
        )

    # 2. build_atomic_bundle 성공 후 history_store.complete_run() 일시 잠금 재시도 및 최종 실패 격리
    public_dir = tmp_path / "split_public"
    history = HistoryStore(tmp_path / "split_history" / "edumap_history.db")
    notifier = SpyNotifier()
    orig_complete = history.complete_run
    attempts = {"count": 0}

    def flaky_complete(*args, **kwargs):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise sqlite3.OperationalError("database is locked")
        return orig_complete(*args, **kwargs)

    monkeypatch.setattr(history, "complete_run", flaky_complete)
    monkeypatch.setattr("pipeline.scheduler.time.sleep", lambda _s: None)

    batch = [RawStoreRecord(1, "여수", "재시도서점", "서점", "여수시 중앙로 1", "교육활동")]
    geocoder = StoreGeocoder(
        client=FakeGeoClient(),
        cache=GeocodeCache(tmp_path / "split_cache" / "c.db"),
        request_delay_seconds=0.0,
    )
    out = execute_sync(
        FakeFetcher([batch]),
        geocoder,
        public_dir,
        notifier=notifier,
        history_store=history,
    )
    assert out.changed is True
    assert attempts["count"] == 2
    assert history.list_runs()["items"][0]["status"] == "success"
    assert notifier.error_messages == []

    # 최종 실패하더라도 이미 교체된 번들과 SyncRunOutcome은 정상 반환되고 별도 경고 알림만 발송
    def always_fail_complete(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked permanently")

    monkeypatch.setattr(history, "complete_run", always_fail_complete)
    batch2 = [
        RawStoreRecord(1, "여수", "재시도서점", "서점", "여수시 중앙로 1", "교육활동"),
        RawStoreRecord(2, "순천", "신규서점", "서점", "순천시 중앙로 2", "교육활동"),
    ]
    out2 = execute_sync(
        FakeFetcher([batch2]),
        geocoder,
        public_dir,
        notifier=notifier,
        history_store=history,
    )
    assert out2.total_count == 2
    assert len(load_existing_stores(public_dir)) == 2
    assert any("이력 DB 기록 경고" in msg for msg in notifier.error_messages)
    latest_after_fail = history.list_runs()["items"][0]
    assert latest_after_fail["status"] == "failed"
    assert "완료 기록에 실패" in (latest_after_fail["errorMessage"] or "")

    # 3. 외부 CLI 수집 완료 시 BackgroundSyncScheduler.refresh_schedule_if_external_completed()가 nextSyncAt 재설정
    ext_public = tmp_path / "ext_public"
    ext_state = SyncState(ext_public)
    sched = BackgroundSyncScheduler(
        sync_fn=lambda: out2,
        state=ext_state,
        public_dir=ext_public,
        interval_hours=168.0,
    )
    now_dt = datetime(2026, 12, 7, 12, 0, 0, tzinfo=KST)
    build_atomic_bundle(
        stores=[
            NormalizedStore(
                id="ext_sync",
                source_seq_no=1,
                name="외부수집서점",
                category="EDUCATION",
                raw_category="서점",
                sigungu="여수시",
                address="전남광주통합특별시 여수시 중앙로 1",
                latitude=34.7604,
                longitude=127.6622,
            )
        ],
        output_dir=ext_public,
        now=now_dt,
    )
    assert sched.refresh_schedule_if_external_completed(now=now_dt + timedelta(hours=1)) is True
    next_sync_str = ext_state.admin_snapshot()["nextSyncAt"]
    assert next_sync_str == (now_dt + timedelta(hours=168)).isoformat(timespec="seconds")
    # 동일 완료 시각 재호출 시 중복 재스케줄링 없음
    assert sched.refresh_schedule_if_external_completed(now=now_dt + timedelta(hours=2)) is False
