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
from pipeline.scheduler import BackgroundSyncScheduler, SyncState, execute_sync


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
