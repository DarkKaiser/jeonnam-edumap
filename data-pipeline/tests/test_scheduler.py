"""scheduler.py 단위 테스트."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import pytest

from pipeline.geocoder import BaseGeocoderClient, GeocodeCache, StoreGeocoder
from pipeline.jge_fetcher import DomStructureError, JgeFetcher, RawStoreRecord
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

    def fetch_incremental(self, since_seq_no=0, max_pages=None):
        if self._fail:
            raise DomStructureError("테이블 구조 변경")
        batch = self._batches.pop(0)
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
