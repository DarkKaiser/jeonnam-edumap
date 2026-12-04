"""geocoder.py 단위 테스트."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import pytest

from pipeline.geocoder import (
    BaseGeocoderClient,
    GeocodeCache,
    GeocoderAuthError,
    KakaoGeocoderClient,
    StoreGeocoder,
    build_fallback_address_queries,
    is_valid_coordinate,
)
from pipeline.normalizer import NormalizedStore


def test_build_fallback_address_queries_three_stages():
    queries = build_fallback_address_queries(
        "전남광주통합특별시 여수시 망마로61 1층 비티알골프 (학동)", "여수시"
    )
    stages = [s for s, _ in queries]
    texts = [q for _, q in queries]
    assert stages[0] == "stage1_official"
    assert stages[1] == "stage2_legacy_prefix"
    assert texts[1].startswith("전라남도 여수시 망마로61")
    assert any("여수시 망마로61" == t for t in texts)

    # 복수 지번·통반(15/1)·URL 주소 처리 검증
    lot_queries = [
        q for _, q in build_fallback_address_queries(
            "전남광주통합특별시 순천시 덕월동 15-25, 15-26, 15-27", "순천시"
        )
    ]
    assert "순천시 덕월동 15-25" in lot_queries

    tong_queries = [
        q for _, q in build_fallback_address_queries(
            "전남광주통합특별시 함평군 함평읍 수호리 130-2 15/1", "함평군"
        )
    ]
    assert "함평군 함평읍 수호리 130-2" in tong_queries

    assert build_fallback_address_queries("https://www.ticketlink.co.kr/sports", "전남 외") == []


def test_is_valid_coordinate_jeonnam_vs_outside():
    assert is_valid_coordinate(34.7604, 127.6622, "여수시") is True
    assert is_valid_coordinate(37.5665, 126.9780, "여수시") is False
    assert is_valid_coordinate(37.5665, 126.9780, "전남 외") is True


def test_store_geocoder_fallback_checkpoint_and_preserve_failed(tmp_path: Path):
    class FakeClient(BaseGeocoderClient):
        def __init__(self) -> None:
            self.address_queries: list[str] = []
            self.keyword_queries: list[str] = []

        def geocode_address(self, query: str) -> Optional[tuple[float, float]]:
            self.address_queries.append(query)
            if query.startswith("전라남도 여수시 망마로61"):
                return (34.7568, 127.6612)
            return None

        def geocode_keyword(self, keyword: str) -> Optional[tuple[float, float]]:
            self.keyword_queries.append(keyword)
            if "하늘피아노" in keyword:
                return (34.8118, 126.3922)
            return None

    cache_path = tmp_path / "cache" / "geocode_cache.json"
    failed_csv = tmp_path / "cache" / "failed_geocodes.csv"
    cache = GeocodeCache(cache_path)

    save_calls = 0
    original_save = cache.save

    def counting_save() -> None:
        nonlocal save_calls
        save_calls += 1
        original_save()

    cache.save = counting_save  # type: ignore[method-assign]

    stores = [
        NormalizedStore(
            id="s1",
            source_seq_no=1,
            name="비티알골프",
            category="SPORTS_GOODS",
            raw_category="스포츠용품점",
            sigungu="여수시",
            address="전남광주통합특별시 여수시 망마로61 1층",
        ),
        NormalizedStore(
            id="s2",
            source_seq_no=2,
            name="하늘피아노",
            category="CAREER_APTITUDE",
            raw_category="예체능계 학원",
            sigungu="목포시",
            address="전남광주통합특별시 목포시 알수없는주소",
        ),
        NormalizedStore(
            id="s3",
            source_seq_no=3,
            name="온라인예매처",
            category="ARTS_EXPERIENCE",
            raw_category="공연예매",
            sigungu="전남 외",
            address="온라인 예매",
        ),
    ]

    geocoder = StoreGeocoder(
        client=FakeClient(),
        cache=cache,
        failed_csv_path=failed_csv,
        checkpoint_every=2,  # 2건마다 중간 체크포인트 검증
        request_delay_seconds=0.0,
    )
    stats = geocoder.geocode_all(stores)

    assert stats.total == 3
    assert stats.succeeded == 2
    assert stats.failed == 1
    assert stores[0].latitude == pytest.approx(34.7568)
    assert stores[1].latitude == pytest.approx(34.8118)
    # 실패 레코드는 버리지 않고 None 좌표로 보존
    assert stores[2].latitude is None
    assert stores[2].longitude is None
    # 중간 체크포인트(2건째) + 최종 저장 최소 2회 호출
    assert save_calls >= 2
    assert cache_path.exists()
    assert failed_csv.exists()
    assert "온라인예매처" in failed_csv.read_text(encoding="utf-8-sig")

    # 재실행 시 캐시 히트로 API 호출 0회 검증
    reloaded_cache = GeocodeCache(cache_path)
    fresh_client = FakeClient()
    fresh_stores = [
        NormalizedStore(
            id="s1",
            source_seq_no=1,
            name="비티알골프",
            category="SPORTS_GOODS",
            raw_category="스포츠용품점",
            sigungu="여수시",
            address="전남광주통합특별시 여수시 망마로61 1층",
        )
    ]
    stats2 = StoreGeocoder(
        client=fresh_client,
        cache=reloaded_cache,
        request_delay_seconds=0.0,
    ).geocode_all(fresh_stores)
    assert stats2.cache_hits == 1
    assert stats2.api_calls == 0
    assert fresh_stores[0].latitude == pytest.approx(34.7568)
    assert json.loads(cache_path.read_text(encoding="utf-8"))


def test_kakao_client_raises_on_401():
    class FakeResp:
        status_code = 401

        def json(self):
            return {}

    class FakeSession:
        def get(self, *args, **kwargs):
            return FakeResp()

    client = KakaoGeocoderClient("bad-key", session=FakeSession())  # type: ignore[arg-type]
    with pytest.raises(GeocoderAuthError):
        client.geocode_address("전라남도 여수시 망마로61")
