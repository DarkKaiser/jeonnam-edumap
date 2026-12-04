"""scheduler.py 단위 테스트."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

import pytest

from pipeline.builder import build_atomic_bundle, load_existing_stores
from pipeline.geocoder import BaseGeocoderClient, GeocodeCache, StoreGeocoder
from pipeline.jge_fetcher import DomStructureError, JgeFetcher, RawStoreRecord
from pipeline.normalizer import NormalizedStore, compute_raw_record_id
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
        return self._batches.pop(0)

    def fetch_incremental(
        self,
        since_seq_no=0,
        max_pages=None,
        existing_keys=None,
        consecutive_known_stop=10,
    ):
        if self._fail:
            raise DomStructureError("테이블 구조 변경")
        batch = self._batches.pop(0)
        if existing_keys:
            return [r for r in batch if compute_raw_record_id(r) not in existing_keys]
        return [r for r in batch if r.source_seq_no > since_seq_no]


class FakeGeoClient(BaseGeocoderClient):
    def __init__(self, fail_all: bool = False) -> None:
        self.fail_all = fail_all

    def geocode_address(self, query: str) -> Optional[tuple[float, float]]:
        if self.fail_all:
            return None
        return (34.7604, 127.6622)


def test_execute_sync_initial_incremental_and_noop_skip_notifications(tmp_path: Path):
    public_dir = tmp_path / "public"
    cache_dir = tmp_path / "cache"
    notifier = SpyNotifier()

    batch1 = [
        RawStoreRecord(100, "여수", "비티알골프", "스포츠용품점", "여수시 망마로 61", "체육용품"),
    ]
    batch2_no_change = [
        RawStoreRecord(100, "여수", "비티알골프", "스포츠용품점", "여수시 망마로 61", "체육용품"),
    ]
    batch3_new = [
        RawStoreRecord(101, "여수", "여수서점", "서점", "여수시 중앙로 10", "교육활동"),
        RawStoreRecord(100, "여수", "비티알골프", "스포츠용품점", "여수시 망마로 61", "체육용품"),
    ]

    fetcher = FakeFetcher([batch1, batch2_no_change, batch3_new])
    geocoder = StoreGeocoder(
        client=FakeGeoClient(),
        cache=GeocodeCache(cache_dir / "geocode_cache.json"),
        request_delay_seconds=0.0,
    )

    # 1. 최초 수집 -> 요약 알림 발송
    out1 = execute_sync(fetcher, geocoder, public_dir, notifier=notifier)
    assert out1.mode == "initial"
    assert out1.total_count == 1
    assert len(notifier.info_messages) == 1
    assert "최초 전체 수집" in notifier.info_messages[0]

    # 2. 변동 0건 증분 -> 알림 스킵
    out2 = execute_sync(fetcher, geocoder, public_dir, full_sync=False, notifier=notifier)
    assert out2.mode == "incremental"
    assert out2.changed is False
    assert len(notifier.info_messages) == 1

    # 3. 신규 1건 증분 -> 갱신 요약 알림 발송
    out3 = execute_sync(fetcher, geocoder, public_dir, full_sync=False, notifier=notifier)
    assert out3.changed is True
    assert out3.added_count == 1
    assert out3.total_count == 2
    assert len(notifier.info_messages) == 2
    assert "신규 +1건" in notifier.info_messages[1]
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


def test_background_scheduler_full_sync_cadence(tmp_path: Path):
    state = SyncState(tmp_path)
    scheduler = BackgroundSyncScheduler(
        sync_fn=lambda full: None,  # type: ignore[arg-type, return-value]
        state=state,
        public_dir=tmp_path,
        full_sync_every_n_runs=4,
    )
    assert scheduler.should_run_full_sync(1) is False
    assert scheduler.should_run_full_sync(3) is False
    assert scheduler.should_run_full_sync(4) is True
    assert scheduler.should_run_full_sync(8) is True


def test_incremental_preserves_existing_category_and_coords_when_overlapping(tmp_path: Path):
    """증분 수집 결과에 기존 매장이 섞여 있어도 공식 카테고리·좌표가 덮어써지지 않고, 순번이 같아도 신규 매장을 수집한다."""

    class OverlappingIncrementalFetcher(JgeFetcher):
        def __init__(self) -> None:
            super().__init__(delay_seconds=0.0)

        def fetch_full_with_categories(self, max_pages_per_category=None):
            return [
                RawStoreRecord(1, "여수", "비티알골프", "특수업종", "여수시 망마로 61", "체육용품"),
            ]

        def fetch_incremental(
            self,
            since_seq_no=0,
            max_pages=None,
            existing_keys=None,
            consecutive_known_stop=10,
        ):
            # 전체 목록 조회 결과라 official_category_label=None 이며 기존 매장도 함께 반환된 상황
            return [
                RawStoreRecord(1, "여수", "비티알골프", "특수업종", "여수시 망마로 61", None),
                RawStoreRecord(1, "순천", "순천새서점", "서점", "순천시 중앙로 10", None),
            ]

    public_dir = tmp_path / "public"
    cache_dir = tmp_path / "cache"
    fetcher = OverlappingIncrementalFetcher()
    geocoder = StoreGeocoder(
        client=FakeGeoClient(),
        cache=GeocodeCache(cache_dir / "geocode_cache.json"),
        request_delay_seconds=0.0,
    )

    out1 = execute_sync(fetcher, geocoder, public_dir)
    assert out1.total_count == 1

    out2 = execute_sync(fetcher, geocoder, public_dir, full_sync=False)
    assert out2.changed is True
    assert out2.added_count == 1
    assert out2.total_count == 2

    stores_by_name = {s.name: s for s in load_existing_stores(public_dir)}
    # 기존 매장의 공식 카테고리(SPORTS_GOODS)와 좌표가 OTHER/None 으로 덮어써지지 않아야 함
    assert stores_by_name["비티알골프"].category == "SPORTS_GOODS"
    assert stores_by_name["비티알골프"].latitude == pytest.approx(34.7604)
    assert stores_by_name["순천새서점"].category == "EDUCATION"


def test_full_sync_tracks_added_removed_and_skips_unchanged_rebuild(tmp_path: Path):
    """정기 전체 재동기화 시 변동 없으면 재빌드를 생략하고, 삭제+신규 동시 발생 시 정확히 알림을 보낸다."""
    public_dir = tmp_path / "public"
    cache_dir = tmp_path / "cache"
    notifier = SpyNotifier()

    batch_initial = [
        RawStoreRecord(1, "여수", "기존서점", "서점", "여수시 중앙로 1", "교육활동"),
    ]
    batch_unchanged = [
        RawStoreRecord(99, "여수", "기존서점", "서점", "여수시 중앙로 1", "교육활동"),
    ]
    batch_replaced = [
        RawStoreRecord(1, "순천", "신규서점", "서점", "순천시 중앙로 2", "교육활동"),
    ]

    fetcher = FakeFetcher([batch_initial, batch_unchanged, batch_replaced])
    geocoder = StoreGeocoder(
        client=FakeGeoClient(),
        cache=GeocodeCache(cache_dir / "geocode_cache.json"),
        request_delay_seconds=0.0,
    )

    out1 = execute_sync(fetcher, geocoder, public_dir, full_sync=True, notifier=notifier)
    assert out1.changed is True
    assert len(notifier.info_messages) == 1

    # 화면 순번만 달라지고 내용이 동일하면 재빌드 생략
    out2 = execute_sync(fetcher, geocoder, public_dir, full_sync=True, notifier=notifier)
    assert out2.changed is False
    assert out2.version == out1.version
    assert len(notifier.info_messages) == 1

    # 1건 삭제 + 1건 신규로 총 건수가 1건으로 동일해도 added=1, removed=1 감지 및 알림 발송
    out3 = execute_sync(fetcher, geocoder, public_dir, full_sync=True, notifier=notifier)
    assert out3.changed is True
    assert out3.added_count == 1
    assert out3.removed_count == 1
    assert out3.total_count == 1
    assert len(notifier.info_messages) == 2
    assert "신규 +1건 / 삭제 -1건" in notifier.info_messages[1]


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
    # mtime 해상도가 낮은 파일시스템에서도 변경이 감지되도록 1초 앞당김 보정
    st = artifact.manifest_path.stat()
    os.utime(artifact.manifest_path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))

    snap = state.snapshot()
    assert snap["totalCount"] == 1
    assert snap["geocodedCount"] == 1
    assert snap["datasetVersion"] == artifact.manifest["version"]
