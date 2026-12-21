"""geocoder.py 단위 테스트."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import pytest

from pipeline.geocoder import (
    FAIL_REASON_EMPTY_ADDRESS,
    FAIL_REASON_NO_RESULT,
    FAIL_REASON_NOOP_GEOCODER,
    FAIL_REASON_ONLINE_URL,
    FAIL_REASON_OUT_OF_BOUNDS,
    FAIL_REASON_TRANSIENT_ERROR,
    BaseGeocoderClient,
    GeocodeCache,
    GeocoderAuthError,
    GeocoderTransientError,
    KakaoGeocoderClient,
    NoOpGeocoderClient,
    StoreGeocoder,
    build_fallback_address_queries,
    clean_store_name_for_keyword,
    extract_building_keyword,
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


def test_transient_error_not_cached_and_retry_failed_cache_recovers(tmp_path: Path):
    """일시적 오류(5xx/네트워크)는 실패 캐시에 저장하지 않고, retry_failed_cache=True 시 기존 실패만 재시도한다."""

    class FlakyClient(BaseGeocoderClient):
        def __init__(self) -> None:
            self.mode = "transient"
            self.calls = 0

        def geocode_address(self, query: str) -> Optional[tuple[float, float]]:
            self.calls += 1
            if self.mode == "transient":
                raise GeocoderTransientError("일시 장애")
            if self.mode == "fail":
                return None
            return (34.9506, 127.4872)

        def geocode_keyword(self, keyword: str) -> Optional[tuple[float, float]]:
            if self.mode == "transient":
                raise GeocoderTransientError("일시 장애")
            return None

    cache_path = tmp_path / "geocode_cache.json"
    cache = GeocodeCache(cache_path)
    client = FlakyClient()

    store = NormalizedStore(
        id="t1",
        source_seq_no=1,
        name="덕월서점",
        category="EDUCATION",
        raw_category="서점",
        sigungu="순천시",
        address="전남광주통합특별시 순천시 덕월동 15-25",
    )
    online_store = NormalizedStore(
        id="t2",
        source_seq_no=2,
        name="티켓링크",
        category="ARTS_EXPERIENCE",
        raw_category="공연예매",
        sigungu="전남 외",
        address="https://www.ticketlink.co.kr/sports",
    )

    # 1. 일시적 오류 발생 시 캐시에 영구 실패로 저장되지 않아야 함
    geocoder = StoreGeocoder(client=client, cache=cache, request_delay_seconds=0.0)
    stats1 = geocoder.geocode_all([store, online_store])
    assert stats1.failed == 2
    assert cache.get(geocoder._cache_key(store)) is None
    assert cache.get(geocoder._cache_key(online_store)) is not None

    # 2. 일반 실패 후 retry_failed_cache=True 로 재시도 시 복구되고, online_url 은 API 0회 호출
    client.mode = "fail"
    geocoder.geocode_all([store])
    assert cache.get(geocoder._cache_key(store)) is not None

    client.mode = "ok"
    client.calls = 0
    retry_geocoder = StoreGeocoder(
        client=client,
        cache=cache,
        request_delay_seconds=0.0,
        retry_failed_cache=True,
    )
    stats_retry = retry_geocoder.geocode_all([store, online_store])
    assert stats_retry.succeeded == 1
    assert stats_retry.failed == 1
    assert store.latitude == pytest.approx(34.9506)
    assert client.calls == 1


def test_geocode_failure_reason_codes_and_extended_csv(tmp_path: Path):
    """실패 사유 코드(EMPTY/ONLINE_URL/OUT_OF_BOUNDS/TRANSIENT/NO_RESULT/NOOP) 및 CSV 컬럼을 검증한다."""

    class MixedClient(BaseGeocoderClient):
        def geocode_address(self, query: str) -> Optional[tuple[float, float]]:
            if "범위이탈" in query:
                return (37.5665, 126.9780)  # 여수시인데 서울 좌표 반환
            if "일시오류" in query:
                raise GeocoderTransientError("HTTP 503")
            return None

    failed_csv = tmp_path / "failed_geocodes.csv"
    stores = [
        NormalizedStore("f1", 1, "빈주소매장", "EDUCATION", "서점", "여수시", ""),
        NormalizedStore("f2", 2, "온라인매장", "ARTS_EXPERIENCE", "예매", "전남 외", "https://example.com"),
        NormalizedStore("f3", 3, "범위이탈매장", "EDUCATION", "서점", "여수시", "전남광주통합특별시 여수시 범위이탈로 1"),
        NormalizedStore("f4", 4, "일시오류매장", "EDUCATION", "서점", "여수시", "전남광주통합특별시 여수시 일시오류로 1"),
        NormalizedStore("f5", 5, "결과없음매장", "EDUCATION", "서점", "여수시", "전남광주통합특별시 여수시 없는길 999"),
    ]
    geocoder = StoreGeocoder(
        client=MixedClient(),
        cache=GeocodeCache(tmp_path / "cache.json"),
        failed_csv_path=failed_csv,
        request_delay_seconds=0.0,
    )
    stats = geocoder.geocode_all(stores)
    by_id = {rec.store_id: rec for rec in stats.failures}
    assert by_id["f1"].reason_code == FAIL_REASON_EMPTY_ADDRESS
    assert by_id["f2"].reason_code == FAIL_REASON_ONLINE_URL
    assert by_id["f3"].reason_code == FAIL_REASON_OUT_OF_BOUNDS
    assert by_id["f4"].reason_code == FAIL_REASON_TRANSIENT_ERROR
    assert by_id["f5"].reason_code == FAIL_REASON_NO_RESULT
    assert len(by_id["f5"].attempted_queries) >= 2

    csv_text = failed_csv.read_text(encoding="utf-8-sig")
    assert "reasonCode,reasonDetail,attemptedQueries" in csv_text
    assert FAIL_REASON_OUT_OF_BOUNDS in csv_text

    # NoOpGeocoderClient 는 NOOP_GEOCODER 로 분류되고 영속 캐시에 오염 저장되지 않음
    noop_cache = GeocodeCache(tmp_path / "noop_cache.json")
    noop_store = NormalizedStore("f6", 6, "노옵매장", "EDUCATION", "서점", "여수시", "전남광주통합특별시 여수시 중앙로 1")
    noop_stats = StoreGeocoder(
        client=NoOpGeocoderClient(),
        cache=noop_cache,
        request_delay_seconds=0.0,
    ).geocode_all([noop_store])
    assert noop_stats.failures[0].reason_code == FAIL_REASON_NOOP_GEOCODER
    assert noop_cache.get(f"{noop_store.sigungu}|{noop_store.address}|{noop_store.name}") is None


def test_road_core_beongil_typos_and_building_keyword_fallback(tmp_path: Path):
    """~번길/길 도로명 추출, 실측 읍면·도로명 오타 보정 및 아파트명 키워드 폴백을 검증한다."""
    # 1. ~번길 / ~길 뒷부분 건물번호까지 온전 추출
    q_beongil = dict(
        build_fallback_address_queries(
            "전남광주통합특별시 목포시 텃골로13번길 70 2-2305", "목포시"
        )
    )
    assert q_beongil["stage3_core_road"] == "목포시 텃골로13번길 70"

    q_gil = dict(
        build_fallback_address_queries(
            "전남광주통합특별시 영광군 영광읍 천년로11길 14 2,3층", "영광군"
        )
    )
    assert q_gil["stage3_core_road"] == "영광군 영광읍 천년로11길 14"

    # 2. 실측 오타 보정 (상향읍 -> 삼향읍, 웅천 중앙로 -> 웅천중앙로)
    q_typo1 = dict(
        build_fallback_address_queries(
            "전남광주통합특별시 무안군 상향읍 남악5로 72번길18-1 2층", "무안군"
        )
    )
    assert q_typo1["stage3_core_road"] == "무안군 삼향읍 남악5로 72번길18-1"

    q_typo2 = dict(
        build_fallback_address_queries(
            "전남광주통합특별시 여수시 웅천 중앙로 71, 2층", "여수시"
        )
    )
    assert q_typo2["stage3_core_road"] == "여수시 웅천중앙로 71"

    # 3. 아파트명 기반 키워드 추출 및 3단계 보조 폴백 성공
    assert (
        extract_building_keyword("전남광주통합특별시 광양시 마동 금광블루빌아파트 상가202호")
        == "광양시 마동 금광블루빌아파트"
    )
    assert (
        extract_building_keyword("전남광주통합특별시 목포시 용해동 포미타운103동106호")
        == "목포시 용해동 포미타운"
    )

    class BuildingKeywordClient(BaseGeocoderClient):
        def geocode_address(self, query: str) -> Optional[tuple[float, float]]:
            return None

        def geocode_keyword(self, keyword: str) -> Optional[tuple[float, float]]:
            if keyword == "광양시 마동 금광블루빌아파트":
                return (34.9407, 127.6959)
            return None

    apt_store = NormalizedStore(
        id="apt1",
        source_seq_no=1,
        name="어린음악대마동원음악학원",
        category="CAREER_APTITUDE",
        raw_category="학원",
        sigungu="광양시",
        address="전남광주통합특별시 광양시 마동 금광블루빌아파트 상가202호",
    )
    stats = StoreGeocoder(
        client=BuildingKeywordClient(),
        cache=GeocodeCache(tmp_path / "apt_cache.json"),
        request_delay_seconds=0.0,
    ).geocode_all([apt_store])
    assert stats.succeeded == 1
    assert stats.store_results["apt1"].stage == "stage3_building_keyword"
    assert apt_store.latitude == pytest.approx(34.9407)

    # 4. 도로명 + 지번 병기 보조 추출, 도로명 뒤 건물명, 정제 상호 키워드 검증
    q_emb = dict(
        build_fallback_address_queries(
            "전남광주통합특별시 여수시 시청로 249-10 여천동887-8", "여수시"
        )
    )
    assert q_emb["stage3_embedded_lot"] == "여수시 여천동 887-8"

    q_emb2 = dict(
        build_fallback_address_queries(
            "전남광주통합특별시 고흥군 도화면 천마로 2234-4 당오리 1147-12", "고흥군"
        )
    )
    assert q_emb2["stage3_embedded_lot"] == "고흥군 도화면 당오리 1147-12"

    assert (
        extract_building_keyword(
            "전남광주통합특별시 목포시 청호로219번길 노을N플레이스 2층", "목포시"
        )
        == "목포시 노을N플레이스"
    )
    assert (
        extract_building_keyword(
            "전남광주통합특별시 광양시 광양읍 덕례리 수시아이파트 106동 1001호", "광양시"
        )
        == "광양시 광양읍 덕례리 수시아파트"
    )
    assert clean_store_name_for_keyword("주원디앤씨주식회사-이든호스텔") == "이든호스텔"
    assert clean_store_name_for_keyword("간식대장석현초점(문방구)") == "간식대장석현초점"
    assert clean_store_name_for_keyword("목포피아노조율센타, 삼성에어커튼") == "목포피아노조율센타"
    assert clean_store_name_for_keyword("(사)여수진남거북선축제보존회") == "여수진남거북선축제보존회"


def test_kakao_keyword_filters_by_sigungu_and_handles_corrupt_json_and_cache_cooldown(tmp_path: Path):
    """카카오 키워드 검색 시·군 검증, 비정상 JSON 일시오류 변환, 손상 캐시 백업, 실패 캐시 쿨다운을 검증한다."""

    class SigunguResp:
        status_code = 200

        def json(self):
            return {
                "documents": [
                    {
                        "x": "127.6622",
                        "y": "34.7604",
                        "address_name": "전남 여수시 중앙동 1",
                        "road_address_name": "전남 여수시 중앙로 1",
                    },
                    {
                        "x": "126.3922",
                        "y": "34.8118",
                        "address_name": "전남 목포시 상동 1",
                        "road_address_name": "전남 목포시 영산로 1",
                    },
                ]
            }

    class BadJsonResp:
        status_code = 200

        def json(self):
            raise ValueError("not json")

    class FakeSession:
        def __init__(self, resp) -> None:
            self.resp = resp

        def get(self, *args, **kwargs):
            return self.resp

    # 1. 목포시 기대 시 여수시 첫 번째 결과를 건너뛰고 목포시 결과를 채택
    kakao = KakaoGeocoderClient("key", session=FakeSession(SigunguResp()), max_retries=0)  # type: ignore[arg-type]
    coords = kakao.geocode_keyword("목포시 동명상호", expected_sigungu="목포시")
    assert coords == pytest.approx((34.8118, 126.3922))

    # 2. 비정상 JSON 본문은 GeocoderTransientError로 변환
    bad_kakao = KakaoGeocoderClient("key", session=FakeSession(BadJsonResp()), max_retries=0)  # type: ignore[arg-type]
    with pytest.raises(GeocoderTransientError):
        bad_kakao.geocode_address("전라남도 여수시 중앙로 1")

    # 3. 손상된 캐시 파일 로드 시 .corrupt.<ts> 백업 후 초기화
    cache_path = tmp_path / "geocode_cache.json"
    cache_path.write_text("{corrupted-json", encoding="utf-8")
    cache = GeocodeCache(cache_path)
    assert list(tmp_path.glob("geocode_cache.json.corrupt.*"))

    # 4. 실패 캐시 쿨다운(14일) 내에는 retry_failed_cache=True여도 API 재호출을 건너뜀
    class CountingFailClient(BaseGeocoderClient):
        def __init__(self) -> None:
            self.calls = 0

        def geocode_address(self, query: str) -> Optional[tuple[float, float]]:
            self.calls += 1
            return None

    client = CountingFailClient()
    s = NormalizedStore("cd1", 1, "미확인매장", "EDUCATION", "서점", "여수시", "전남광주통합특별시 여수시 없는길 1")
    StoreGeocoder(client=client, cache=cache, request_delay_seconds=0.0).geocode_all([s])
    assert client.calls > 0

    client.calls = 0
    stats_cd = StoreGeocoder(
        client=client,
        cache=cache,
        request_delay_seconds=0.0,
        retry_failed_cache=True,
        failed_cache_retry_days=14,
    ).geocode_all([s])
    assert client.calls == 0
    assert stats_cd.cache_hits == 1


def test_g01_kakao_address_filters_by_structured_sigungu_and_g03_no_naju_eup_typo():
    """G-01: 주소 검색 시 region_2depth_name 기반 시·군 검증으로 광주/타 시·군 오매핑을 차단한다.
    G-03: '나주시 나주읍' 전역 치환 제거를 확인한다."""

    class AddressResp:
        status_code = 200
        headers: dict[str, str] = {}

        def json(self):
            return {
                "documents": [
                    {
                        "x": "126.9150",
                        "y": "35.1460",
                        "address_name": "광주 동구 중앙로 10",
                        "road_address": {"region_2depth_name": "동구"},
                    },
                    {
                        "x": "126.7108",
                        "y": "35.0158",
                        "address_name": "전남 나주시 중앙로 10",
                        "road_address": {"region_2depth_name": "나주시"},
                    },
                ]
            }

    class FakeSession:
        def __init__(self) -> None:
            self.last_params: dict = {}

        def get(self, url, headers=None, params=None, timeout=None):
            self.last_params = dict(params or {})
            return AddressResp()

    sess = FakeSession()
    kakao = KakaoGeocoderClient("key", session=sess, max_retries=0)  # type: ignore[arg-type]
    coords = kakao.geocode_address("전라남도 나주시 중앙로 10", expected_sigungu="나주시")
    assert coords == pytest.approx((35.0158, 126.7108))
    assert sess.last_params["size"] == 5

    # 목포시 기대 시 광주/나주 문서 모두 거부 -> None 반환
    assert kakao.geocode_address("전라남도 목포시 중앙로 10", expected_sigungu="목포시") is None

    # G-03: '나주시 나주읍'이 '남평읍'으로 오치환되지 않아야 함
    naju_queries = [q for _, q in build_fallback_address_queries("전남광주통합특별시 나주시 나주읍 금남동 10", "나주시")]
    assert all("남평읍" not in q for q in naju_queries)


def test_g02_transient_error_stops_fallback_and_triggers_circuit_breaker(tmp_path: Path):
    """G-02: 일시 오류 시 키워드 폴백으로 내려가지 않고, 연속 일시 오류 임계치 도달 시 회로 차단기가 작동한다."""

    class AlwaysTransientClient(BaseGeocoderClient):
        supports_keyword_search = True

        def __init__(self) -> None:
            self.addr_calls = 0
            self.kw_calls = 0

        def geocode_address(self, query: str, expected_sigungu: Optional[str] = None):
            self.addr_calls += 1
            if "정상길" in query:
                return (34.7604, 127.6622)
            raise GeocoderTransientError("HTTP 503")

        def geocode_keyword(self, keyword: str, expected_sigungu: Optional[str] = None):
            self.kw_calls += 1
            return (34.7604, 127.6622)

    cache_path = tmp_path / "cb_cache.json"
    cache = GeocodeCache(cache_path)
    client = AlwaysTransientClient()
    stores = [
        NormalizedStore("ok1", 1, "정상매장", "EDUCATION", "서점", "여수시", "전남광주통합특별시 여수시 정상길 1"),
        NormalizedStore("er1", 2, "장애매장1", "EDUCATION", "서점", "여수시", "전남광주통합특별시 여수시 장애길 1"),
        NormalizedStore("er2", 3, "장애매장2", "EDUCATION", "서점", "여수시", "전남광주통합특별시 여수시 장애길 2"),
        NormalizedStore("er3", 4, "장애매장3", "EDUCATION", "서점", "여수시", "전남광주통합특별시 여수시 장애길 3"),
    ]
    geocoder = StoreGeocoder(
        client=client,
        cache=cache,
        request_delay_seconds=0.0,
        max_consecutive_transient_errors=2,
    )
    with pytest.raises(GeocoderTransientError, match="회로 차단기|연속 일시 오류"):
        geocoder.geocode_all(stores)

    # er1, er2 각각 주소 1차 호출에서만 중단되고 키워드 폴백(kw_calls) 및 er3는 전혀 호출되지 않아야 함
    assert client.kw_calls == 0
    assert client.addr_calls == 3  # ok1(1) + er1(1) + er2(1)
    # 회로 차단기 중단 시에도 앞서 성공한 ok1 캐시는 안전하게 저장되어야 함
    reloaded = GeocodeCache(cache_path)
    assert reloaded.get(geocoder._cache_key(stores[0])) is not None


def test_g04_compact_cache_and_prune_stale_and_g06_floor_naver_retry_after(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """G-04(컴팩트 JSON·오래된 비활성 키 GC) 및 G-06(붙여쓴 층/호수·네이버 키워드 스킵·429 Retry-After) 검증."""
    from datetime import datetime, timedelta
    from pipeline.geocoder import NaverGeocoderClient, _KST

    # G-04: 컴팩트 직렬화 + 180일 초과 비활성 키 정리
    cache_path = tmp_path / "compact_cache.json"
    cache = GeocodeCache(cache_path, gc_max_age_days=180)
    old_ts = (datetime.now(_KST) - timedelta(days=200)).isoformat(timespec="seconds")
    recent_ts = (datetime.now(_KST) - timedelta(days=10)).isoformat(timespec="seconds")
    cache._data = {
        "여수시|전남광주통합특별시 여수시 옛주소 1|폐업매장": {"lat": 34.7, "lng": 127.6, "updated_at": old_ts},
        "여수시|전남광주통합특별시 여수시 활성주소 1|활성매장": {"lat": 34.7, "lng": 127.6, "updated_at": old_ts},
        "여수시|전남광주통합특별시 여수시 최근주소 1|최근매장": {"lat": 34.7, "lng": 127.6, "updated_at": recent_ts},
    }
    cache._dirty = True
    removed = cache.prune_stale(active_keys={"여수시|전남광주통합특별시 여수시 활성주소 1|활성매장"})
    assert removed == 1
    cache.save()
    raw_json = cache_path.read_text(encoding="utf-8")
    assert "\n" not in raw_json  # 컴팩트 JSON 확인
    loaded = json.loads(raw_json)
    assert "여수시|전남광주통합특별시 여수시 옛주소 1|폐업매장" not in loaded
    assert "여수시|전남광주통합특별시 여수시 활성주소 1|활성매장" in loaded
    assert "여수시|전남광주통합특별시 여수시 최근주소 1|최근매장" in loaded

    # G-06(1): 한글 뒤 공백 없이 붙은 층/호수 제거 및 '2호점' 보존
    q1 = dict(build_fallback_address_queries("전남광주통합특별시 순천시 옥천길 가동1층", "순천시"))
    assert "1층" not in q1.get("stage3_core_stripped", "")
    q2 = dict(build_fallback_address_queries("전남광주통합특별시 목포시 상동 건물301호", "목포시"))
    assert "301호" not in q2.get("stage3_core_stripped", "")
    q3 = dict(build_fallback_address_queries("전남광주통합특별시 광양시 중마동 상가B1층", "광양시"))
    assert "B1층" not in q3.get("stage3_core_stripped", "")
    q4 = dict(build_fallback_address_queries("전남광주통합특별시 여수시 학동 꿈나무서점 2호점", "여수시"))
    assert "2호점" in q4.get("stage3_core_stripped", "")

    # G-06(2): NaverGeocoderClient는 키워드 폴백 루프를 실행하지 않아야 함
    class EmptyNaverSession:
        def __init__(self) -> None:
            self.calls = 0

        def get(self, *args, **kwargs):
            self.calls += 1

            class R:
                status_code = 200
                headers: dict[str, str] = {}

                def json(self):
                    return {"addresses": []}

            return R()

    naver_sess = EmptyNaverSession()
    naver_client = NaverGeocoderClient("id", "secret", session=naver_sess, max_retries=0)  # type: ignore[arg-type]
    naver_store = NormalizedStore("nv1", 1, "네이버테스트매장", "EDUCATION", "서점", "여수시", "전남광주통합특별시 여수시 없는길 1")
    nv_res, nv_calls = StoreGeocoder(
        client=naver_client,
        cache=GeocodeCache(tmp_path / "nv_cache.json"),
        request_delay_seconds=0.0,
    ).geocode_store(naver_store)
    assert nv_res.latitude is None
    assert nv_calls == naver_sess.calls  # 키워드 폴백으로 부풀려진 가짜 호출이 없어야 함
    assert all(not q.startswith("stage3_keyword") for q in nv_res.attempted_queries)

    # G-06(3): HTTP 429 Retry-After 헤더 반영 확인
    slept: list[float] = []
    monkeypatch.setattr("pipeline.geocoder.time.sleep", lambda s: slept.append(s))

    class RetryAfterSession:
        def __init__(self) -> None:
            self.count = 0

        def get(self, *args, **kwargs):
            self.count += 1
            if self.count == 1:
                class R429:
                    status_code = 429
                    headers = {"Retry-After": "3"}

                    def json(self):
                        return {}

                return R429()

            class R200:
                status_code = 200
                headers: dict[str, str] = {}

                def json(self):
                    return {"documents": [{"x": "127.6622", "y": "34.7604"}]}

            return R200()

    ra_kakao = KakaoGeocoderClient("key", session=RetryAfterSession(), max_retries=1, retry_backoff_seconds=0.5)  # type: ignore[arg-type]
    assert ra_kakao.geocode_address("전라남도 여수시 중앙로 1") == pytest.approx((34.7604, 127.6622))
    assert slept == [3.0]


def test_b1_b3_b4_b5_road_ho_preservation_emd_keyword_naver_sigungu_and_session_cache(tmp_path: Path):
    """B-1('1호광장로' 보존), B-3(동명 혼재 도로명 정리·읍면동 우선 키워드·일반명사 차단),
    B-4(네이버 SIGUGUN 검증), B-5(동일 주소 세션 캐시 및 캐시 미기록 체크포인트 생략) 검증."""
    from pipeline.geocoder import NaverGeocoderClient

    # B-1: '1호광장로 10'이 호수 정규식에 절단되지 않고, '201호실'은 정상 제거되어야 함
    q_ho_road = dict(
        build_fallback_address_queries("전남광주통합특별시 목포시 1호광장로 10 201호실", "목포시")
    )
    assert q_ho_road["stage3_core_road"] == "목포시 1호광장로 10"

    # B-3(1): 도로명 앞 법정동 혼재 주소('여수시 학동 시청로 10')에서 동명 제거 보조 도로명 추출
    q_dong_road = dict(
        build_fallback_address_queries("전남광주통합특별시 여수시 학동 시청로 10 2층", "여수시")
    )
    assert q_dong_road["stage3_core_road_clean"] == "여수시 시청로 10"

    # B-3(2): 카카오 키워드 검색에서 preferred_eupmyeondong 일치 문서를 최우선 선택
    class EmdResp:
        status_code = 200
        headers: dict[str, str] = {}

        def json(self):
            return {
                "documents": [
                    {
                        "x": "127.4900",
                        "y": "34.9500",
                        "address_name": "전남 순천시 조례동 10",
                        "road_address_name": "전남 순천시 백강로 10",
                    },
                    {
                        "x": "127.5150",
                        "y": "34.9480",
                        "address_name": "전남 순천시 연향동 20",
                        "road_address_name": "전남 순천시 연향번영길 20",
                    },
                ]
            }

    class FakeKakaoSess:
        def get(self, *args, **kwargs):
            return EmdResp()

    kakao = KakaoGeocoderClient("key", session=FakeKakaoSess(), max_retries=0)  # type: ignore[arg-type]
    coords = kakao.geocode_keyword("순천시 현대아파트", expected_sigungu="순천시", preferred_eupmyeondong="연향동")
    assert coords == pytest.approx((34.9480, 127.5150))

    # B-3(3): 일반명사 상호('서점')는 읍면동 없이 시·군 단독 키워드 매칭을 차단
    class KwSpyClient(BaseGeocoderClient):
        supports_keyword_search = True

        def __init__(self) -> None:
            self.kw_queries: list[str] = []

        def geocode_address(self, query: str, expected_sigungu: Optional[str] = None):
            return None

        def geocode_keyword(
            self,
            keyword: str,
            expected_sigungu: Optional[str] = None,
            preferred_eupmyeondong: Optional[str] = None,
        ):
            self.kw_queries.append(keyword)
            return (34.9506, 127.4872)

    kw_spy = KwSpyClient()
    generic_store = NormalizedStore(
        "gen1", 1, "서점", "EDUCATION", "서점", "순천시", "전남광주통합특별시 순천시 알수없는길 9"
    )
    gen_res, _ = StoreGeocoder(
        client=kw_spy,
        cache=GeocodeCache(tmp_path / "gen_cache.json"),
        request_delay_seconds=0.0,
    ).geocode_store(generic_store)
    assert gen_res.latitude is None
    assert kw_spy.kw_queries == []

    # B-4: NaverGeocoderClient가 expected_sigungu(SIGUGUN) 일치 주소를 선택하고 타 시·군을 차단
    class NaverResp:
        status_code = 200
        headers: dict[str, str] = {}

        def json(self):
            return {
                "addresses": [
                    {
                        "x": "126.9150",
                        "y": "35.1460",
                        "roadAddress": "광주광역시 동구 중앙로 10",
                        "addressElements": [{"types": ["SIGUGUN"], "longName": "동구", "shortName": "동구"}],
                    },
                    {
                        "x": "127.6622",
                        "y": "34.7604",
                        "roadAddress": "전라남도 여수시 중앙로 10",
                        "addressElements": [{"types": ["SIGUGUN"], "longName": "여수시", "shortName": "여수"}],
                    },
                ]
            }

    class FakeNaverSess:
        def get(self, *args, **kwargs):
            return NaverResp()

    naver = NaverGeocoderClient("id", "secret", session=FakeNaverSess(), max_retries=0)  # type: ignore[arg-type]
    assert naver.geocode_address("중앙로 10", expected_sigungu="여수시") == pytest.approx((34.7604, 127.6622))
    assert naver.geocode_address("중앙로 10", expected_sigungu="목포시") is None

    # B-5: 동일 주소(같은 상가 건물) 다수 매장은 세션 내 주소 캐시로 API 1회만 호출
    class CountingAddrClient(BaseGeocoderClient):
        def __init__(self) -> None:
            self.calls = 0

        def geocode_address(self, query: str, expected_sigungu: Optional[str] = None):
            self.calls += 1
            return (34.8165, 126.4634)

    addr_client = CountingAddrClient()
    same_bldg_stores = [
        NormalizedStore("b1", 1, "남악서점", "EDUCATION", "서점", "무안군", "전남광주통합특별시 무안군 삼향읍 남악3로 82 1층"),
        NormalizedStore("b2", 2, "남악피아노", "CAREER_APTITUDE", "학원", "무안군", "전남광주통합특별시 무안군 삼향읍 남악3로 82 1층"),
        NormalizedStore("b3", 3, "남악안경", "OPTICAL", "안경점", "무안군", "전남광주통합특별시 무안군 삼향읍 남악3로 82 1층"),
    ]
    b_stats = StoreGeocoder(
        client=addr_client,
        cache=GeocodeCache(tmp_path / "bldg_cache.json"),
        request_delay_seconds=0.0,
    ).geocode_all(same_bldg_stores)
    assert addr_client.calls == 1
    assert b_stats.succeeded == 3
    assert b_stats.cache_hits == 2
    assert all(s.latitude == pytest.approx(34.8165) for s in same_bldg_stores)


def test_strict_eupmyeondong_blocks_generic_name_wrong_dong_and_extended_road_building_regex(
    tmp_path: Path,
):
    """일반명사 상호 타 동네 오매핑 차단(strict_eupmyeondong) 및 확장 도로명·건물명 정규식 검증."""

    class WrongDongKakaoSession:
        def get(self, url, headers=None, params=None, timeout=None):
            class R:
                status_code = 200
                headers: dict[str, str] = {}

                def json(self):
                    if "address.json" in url:
                        return {"documents": []}
                    # 요청은 '여수시 학동 피아노'이지만 카카오는 다른 동('웅천동') 결과만 반환
                    return {
                        "documents": [
                            {
                                "x": "127.6700",
                                "y": "34.7450",
                                "address_name": "전남 여수시 웅천동 100",
                                "road_address_name": "전남 여수시 웅천중앙로 10",
                            }
                        ]
                    }

            return R()

    kakao = KakaoGeocoderClient("key", session=WrongDongKakaoSession(), max_retries=0)  # type: ignore[arg-type]
    generic_store = NormalizedStore(
        "gen_piano",
        1,
        "피아노",
        "CAREER_APTITUDE",
        "학원",
        "여수시",
        "전남광주통합특별시 여수시 학동 없는길 1",
    )
    res, _ = StoreGeocoder(
        client=kakao,
        cache=GeocodeCache(tmp_path / "strict_emd_cache.json"),
        request_delay_seconds=0.0,
    ).geocode_store(generic_store)
    # 읍·면·동('학동')과 일치하지 않는 타 동('웅천동') 좌표를 채택하지 않아야 함
    assert res.latitude is None
    assert res.fail_reason_code == FAIL_REASON_NO_RESULT

    # 확장 도로명 정규식: 영문 도로명, 가운데점 도로명, 읍면+리 혼재, 광역시 구 단위
    q_eng = dict(build_fallback_address_queries("전남광주통합특별시 나주시 KTX로 15 1층", "나주시"))
    assert q_eng["stage3_core_road"] == "나주시 KTX로 15"

    q_dot = dict(build_fallback_address_queries("전남광주통합특별시 순천시 3·1로 22", "순천시"))
    assert q_dot["stage3_core_road"] == "순천시 3·1로 22"

    q_ri = dict(build_fallback_address_queries("전남광주통합특별시 순천시 해룡면 신대리 매안로 10 2층", "순천시"))
    assert q_ri["stage3_core_road_clean"] == "순천시 해룡면 매안로 10"

    q_gu = dict(build_fallback_address_queries("광주광역시 북구 첨단과기로 235 1층", "전남 외"))
    assert q_gu["stage3_core_road"] == "광주광역시 북구 첨단과기로 235"

    # 확장 건물명 키워드 추출: 브랜드 단지·타워·상가·센터
    assert extract_building_keyword("전남광주통합특별시 무안군 삼향읍 남악중흥S클래스 101호", "무안군") == "무안군 삼향읍 남악중흥S클래스"
    assert extract_building_keyword("전남광주통합특별시 순천시 연향동 푸르지오 2차 상가", "순천시") == "순천시 연향동 푸르지오 2차"
    assert extract_building_keyword("전남광주통합특별시 여수시 학동 드림타워 3층", "여수시") == "여수시 학동 드림타워"


def test_h2_g1_g2_g5_region_center_reject_paren_building_embedded_lot_and_external_typos(
    tmp_path: Path,
):
    """H-2(카카오 REGION 중심점 차단), G-1(괄호 건물명 추출), G-2(병기 지번 동·리 중복 방지),
    G-5(외부 address_typos.json 오버라이드 로드) 검증."""

    # H-2: address_type='REGION' 및 본번 빈 문자열 응답을 거부하고 정확한 ROAD_ADDR만 채택
    class RegionAndRoadResp:
        status_code = 200
        headers: dict[str, str] = {}

        def json(self):
            return {
                "documents": [
                    {
                        "x": "127.6600",
                        "y": "34.7600",
                        "address_type": "REGION",
                        "address_name": "전남 여수시 학동",
                        "address": {"region_2depth_name": "여수시", "main_address_no": ""},
                        "road_address": None,
                    },
                    {
                        "x": "127.6622",
                        "y": "34.7568",
                        "address_type": "ROAD_ADDR",
                        "address_name": "전남 여수시 망마로 61",
                        "road_address": {"region_2depth_name": "여수시", "main_building_no": "61"},
                    },
                ]
            }

    class RegionOnlyResp:
        status_code = 200
        headers: dict[str, str] = {}

        def json(self):
            return {
                "documents": [
                    {
                        "x": "127.6600",
                        "y": "34.7600",
                        "address_type": "REGION",
                        "address_name": "전남 여수시 학동",
                        "address": {"region_2depth_name": "여수시", "main_address_no": ""},
                        "road_address": None,
                    }
                ]
            }

    class FakeSess:
        def __init__(self, resp) -> None:
            self.resp = resp

        def get(self, *args, **kwargs):
            return self.resp

    kakao_mixed = KakaoGeocoderClient("key", session=FakeSess(RegionAndRoadResp()), max_retries=0)  # type: ignore[arg-type]
    assert kakao_mixed.geocode_address("전라남도 여수시 망마로 61", expected_sigungu="여수시") == pytest.approx(
        (34.7568, 127.6622)
    )
    kakao_region_only = KakaoGeocoderClient("key", session=FakeSess(RegionOnlyResp()), max_retries=0)  # type: ignore[arg-type]
    assert kakao_region_only.geocode_address("전라남도 여수시 학동 없는길", expected_sigungu="여수시") is None

    # G-1: 본문에 건물명이 없어도 괄호 내부 건물명을 추출
    assert (
        extract_building_keyword(
            "전남광주통합특별시 여수시 시청로 10 (학동, 부영3차아파트상가)", "여수시"
        )
        == "여수시 부영3차아파트상가"
    )

    # G-2: 도로명 앞과 뒤에 동·리가 모두 있어도 stage3_embedded_lot에 동·리가 중복되지 않아야 함
    q_dup = dict(
        build_fallback_address_queries(
            "전남광주통합특별시 순천시 해룡면 신대리 매안로 10 신대리 123-4", "순천시"
        )
    )
    assert q_dup["stage3_embedded_lot"] == "순천시 해룡면 신대리 123-4"

    # G-5: 외부 address_typos.json 자동 로드 및 오타 보정 적용
    typos_file = tmp_path / "address_typos.json"
    typos_file.write_text(
        json.dumps({"여수시 망마오": "여수시 망마로"}, ensure_ascii=False),
        encoding="utf-8",
    )

    class SpyTypoClient(BaseGeocoderClient):
        def __init__(self) -> None:
            self.queries: list[str] = []

        def geocode_address(self, query: str, expected_sigungu: Optional[str] = None):
            self.queries.append(query)
            if query == "여수시 망마로 61":
                return (34.7568, 127.6622)
            return None

    spy = SpyTypoClient()
    typo_store = NormalizedStore(
        "typo1", 1, "오타테스트", "EDUCATION", "서점", "여수시", "전남광주통합특별시 여수시 망마오 61 1층"
    )
    res, _ = StoreGeocoder(
        client=spy,
        cache=GeocodeCache(tmp_path / "geocode_cache.db"),
        request_delay_seconds=0.0,
    ).geocode_store(typo_store)
    assert res.latitude == pytest.approx(34.7568)
    assert "여수시 망마로 61" in spy.queries


def test_g4_sqlite_cache_migration_incremental_save_prune_and_s4_stop_event(tmp_path: Path):
    """G-4(SQLite WAL 캐시·구 JSON 자동 마이그레이션·증분 저장·GC) 및 S-4(stop_event 즉시 중단·부분 캐시 보존) 검증."""
    import threading
    from datetime import datetime, timedelta
    from pipeline.geocoder import _KST

    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    legacy_json = cache_dir / "geocode_cache.json"
    old_ts = (datetime.now(_KST) - timedelta(days=200)).isoformat(timespec="seconds")
    recent_ts = (datetime.now(_KST) - timedelta(days=5)).isoformat(timespec="seconds")
    legacy_json.write_text(
        json.dumps(
            {
                "여수시|전남광주통합특별시 여수시 망마로 61|기존매장": {
                    "lat": 34.7568,
                    "lng": 127.6622,
                    "matched_query": "여수시 망마로 61",
                    "stage": "stage3_core_road",
                    "updated_at": recent_ts,
                },
                "여수시|전남광주통합특별시 여수시 옛길 1|오래된매장": {
                    "lat": 34.7500,
                    "lng": 127.6500,
                    "matched_query": "여수시 옛길 1",
                    "stage": "stage3_core_road",
                    "updated_at": old_ts,
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    # 1. SQLite 캐시 최초 로드 시 구 geocode_cache.json 자동 마이그레이션 + .migrated.* 백업
    db_path = cache_dir / "geocode_cache.db"
    sq_cache = GeocodeCache(db_path, gc_max_age_days=180)
    assert not legacy_json.exists()
    assert list(cache_dir.glob("geocode_cache.json.migrated.*"))
    migrated = sq_cache.get("여수시|전남광주통합특별시 여수시 망마로 61|기존매장")
    assert migrated is not None
    assert migrated.latitude == pytest.approx(34.7568)

    # 2. prune_stale 삭제 + save() 반영 후 재로드 시 삭제 유지 확인
    removed = sq_cache.prune_stale(active_keys={"여수시|전남광주통합특별시 여수시 망마로 61|기존매장"})
    assert removed == 1
    sq_cache.save()
    reloaded = GeocodeCache(db_path, gc_max_age_days=180)
    assert reloaded.get("여수시|전남광주통합특별시 여수시 옛길 1|오래된매장") is None
    assert reloaded.get("여수시|전남광주통합특별시 여수시 망마로 61|기존매장") is not None

    # 3. S-4: 1번째 매장 처리 후 stop_event 세트 -> InterruptedError 발생 및 1번째 매장 캐시 안전 저장
    stop_evt = threading.Event()

    class CancelAfterFirstClient(BaseGeocoderClient):
        def __init__(self) -> None:
            self.calls = 0

        def geocode_address(self, query: str, expected_sigungu: Optional[str] = None):
            self.calls += 1
            stop_evt.set()
            return (34.8118, 126.3922)

    cancel_stores = [
        NormalizedStore("c1", 1, "첫매장", "EDUCATION", "서점", "목포시", "전남광주통합특별시 목포시 원산로 1"),
        NormalizedStore("c2", 2, "둘째매장", "EDUCATION", "서점", "목포시", "전남광주통합특별시 목포시 원산로 2"),
    ]
    cancel_client = CancelAfterFirstClient()
    with pytest.raises(InterruptedError):
        StoreGeocoder(
            client=cancel_client,
            cache=reloaded,
            request_delay_seconds=0.0,
            stop_event=stop_evt,
        ).geocode_all(cancel_stores)

    assert cancel_client.calls == 1
    # 중단 직전 성공한 첫매장은 finally save()를 통해 SQLite에 영속 보관되어야 함
    after_cancel = GeocodeCache(db_path)
    assert after_cancel.get("목포시|전남광주통합특별시 목포시 원산로 1|첫매장") is not None
    assert after_cancel.get("목포시|전남광주통합특별시 목포시 원산로 2|둘째매장") is None


def test_h2_m2_m3_m4_l2_outside_keyword_hyphen_ho_reused_meta_warmup_stop_408_and_empty_cache(
    tmp_path: Path,
):
    """H-2(전남 외 지역 검증·101-2호 보존), M-2(재활용 실패메타 차단), M-3(주소 캐시 사전 워밍업),
    M-4(408 일시오류·클라이언트 stop_event), L-2(empty_address 재쓰기 방지·WAL 체크포인트) 검증."""
    import threading
    from pipeline.geocoder import GeocodeResult, extract_outside_region

    # H-2(1): 101-2호 같은 하이픈 결합 번호가 호수 정규식에 절단되지 않아야 함
    q_hyphen = dict(
        build_fallback_address_queries("전남광주통합특별시 순천시 중앙동 101-2호", "순천시")
    )
    assert q_hyphen.get("stage3_core_lot") == "순천시 중앙동 101-2"

    # H-2(2): 전남 외 주소에서 시·도/시·군·구 추출 및 키워드 폴백 지역 접두사/차단 검증
    assert extract_outside_region("서울특별시 강남구 테헤란로 1") == ("서울", "강남구")
    assert extract_outside_region("전남광주통합특별시 북구 첨단과기로 235") == ("광주", "북구")
    assert extract_outside_region("온라인 예매") is None

    class OutsideSpyClient(BaseGeocoderClient):
        supports_keyword_search = True

        def __init__(self) -> None:
            self.kw_calls: list[tuple[str, Optional[str], Optional[str]]] = []

        def geocode_address(self, query: str, expected_sigungu=None, expected_sido=None):
            return None

        def geocode_keyword(
            self,
            keyword: str,
            expected_sigungu=None,
            preferred_eupmyeondong=None,
            strict_eupmyeondong=False,
            expected_sido=None,
        ):
            self.kw_calls.append((keyword, expected_sido, expected_sigungu))
            if expected_sido == "광주" and expected_sigungu == "북구":
                return (35.2291, 126.8439)
            return None

    outside_spy = OutsideSpyClient()
    outside_geocoder = StoreGeocoder(
        client=outside_spy,
        cache=GeocodeCache(tmp_path / "outside.db"),
        request_delay_seconds=0.0,
    )
    # 시도 정보 없는 '전남 외' 비주소 매장은 키워드 폴백 자체를 실행하지 않음
    non_addr_store = NormalizedStore("o1", 1, "교보문고", "EDUCATION", "서점", "전남 외", "온라인 지정 예매처")
    res_non_addr, _ = outside_geocoder.geocode_store(non_addr_store)
    assert res_non_addr.latitude is None
    assert outside_spy.kw_calls == []

    # 광주 북구 주소가 있는 '전남 외' 매장은 '광주 북구' 접두사 + expected_sido='광주', expected_sigungu='북구'로 검색
    gj_store = NormalizedStore("o2", 2, "국립광주과학관", "OUTDOOR_EXPERIENCE", "과학관", "전남 외", "전남광주통합특별시 북구 첨단과기로 235")
    res_gj, _ = outside_geocoder.geocode_store(gj_store)
    assert res_gj.latitude == pytest.approx(35.2291)
    assert outside_spy.kw_calls[0] == ("광주 북구 국립광주과학관", "광주", "북구")

    # KakaoGeocoderClient._doc_matches_sigungu가 expected_sido 불일치 문서를 차단
    assert KakaoGeocoderClient._doc_matches_sigungu(
        {"address_name": "서울 강남구 역삼동 1"}, expected_sigungu="북구", expected_sido="광주"
    ) is False
    assert KakaoGeocoderClient._doc_matches_sigungu(
        {"address_name": "광주 북구 오룡동 1"}, expected_sigungu="북구", expected_sido="광주"
    ) is True

    # M-2: 기존 번들 좌표 재활용 시 캐시에 실패 기록(stage='failed')이 있어도 'reused'로 안전 유지
    m2_cache = GeocodeCache(tmp_path / "m2.db")
    reused_store = NormalizedStore(
        "m2", 1, "재활용서점", "EDUCATION", "서점", "여수시", "전남광주통합특별시 여수시 중앙로 1",
        latitude=34.7604, longitude=127.6622,
    )
    m2_cache.put(
        "여수시|전남광주통합특별시 여수시 중앙로 1|재활용서점",
        GeocodeResult(latitude=None, longitude=None, stage="failed", fail_reason_code=FAIL_REASON_NO_RESULT),
    )
    m2_stats = StoreGeocoder(client=NoOpGeocoderClient(), cache=m2_cache, request_delay_seconds=0.0).geocode_all([reused_store])
    assert m2_stats.store_results["m2"].stage == "reused"
    assert m2_stats.store_results["m2"].matched_query is None

    # M-3: 가나다순으로 신규 매장('가나다서점')이 기존 주소 캐시 매장('하늘학원')보다 먼저 나와도 API 0회 재활용
    m3_cache = GeocodeCache(tmp_path / "m3.db")
    shared_addr = "전남광주통합특별시 순천시 중앙로 99"
    m3_cache.put(
        f"순천시|{shared_addr}|하늘학원",
        GeocodeResult(latitude=34.9506, longitude=127.4872, matched_query="순천시 중앙로 99", stage="stage3_core_road"),
    )
    m3_cache.save()

    class FailIfCalledClient(BaseGeocoderClient):
        def __init__(self) -> None:
            self.calls = 0

        def geocode_address(self, query: str, expected_sigungu=None):
            self.calls += 1
            return None

    m3_client = FailIfCalledClient()
    s_new_first = NormalizedStore("n1", 1, "가나다서점", "EDUCATION", "서점", "순천시", shared_addr)
    s_old_second = NormalizedStore("o1", 2, "하늘학원", "CAREER_APTITUDE", "학원", "순천시", shared_addr)
    m3_stats = StoreGeocoder(client=m3_client, cache=m3_cache, request_delay_seconds=0.0).geocode_all([s_new_first, s_old_second])
    assert m3_client.calls == 0
    assert m3_stats.succeeded == 2
    assert s_new_first.latitude == pytest.approx(34.9506)

    # M-4: HTTP 408 -> GeocoderTransientError 및 stop_event 설정 시 재시도 대기 중 즉시 InterruptedError
    class Resp408:
        status_code = 408
        headers: dict[str, str] = {}

        def json(self):
            return {}

    class Sess408:
        def get(self, *args, **kwargs):
            return Resp408()

    kakao_408 = KakaoGeocoderClient("key", session=Sess408(), max_retries=0)  # type: ignore[arg-type]
    with pytest.raises(GeocoderTransientError):
        kakao_408.geocode_address("전라남도 여수시 중앙로 1")

    stop_evt = threading.Event()
    stop_evt.set()
    kakao_stop = KakaoGeocoderClient("key", session=Sess408(), max_retries=2, retry_backoff_seconds=5.0, stop_event=stop_evt)  # type: ignore[arg-type]
    with pytest.raises(InterruptedError):
        kakao_stop.geocode_address("전라남도 여수시 중앙로 1")

    # L-2: empty_address 캐시 항목은 retry_failed_cache=True, failed_cache_retry_days=0에서도 재쓰기 없이 캐시 히트
    l2_cache = GeocodeCache(tmp_path / "l2.db")
    empty_store = NormalizedStore("e1", 1, "빈주소매장", "EDUCATION", "서점", "여수시", "")
    StoreGeocoder(client=FailIfCalledClient(), cache=l2_cache, request_delay_seconds=0.0).geocode_all([empty_store])
    assert l2_cache._dirty is False
    l2_stats2 = StoreGeocoder(
        client=FailIfCalledClient(),
        cache=l2_cache,
        request_delay_seconds=0.0,
        retry_failed_cache=True,
        failed_cache_retry_days=0,
    ).geocode_all([empty_store])
    assert l2_stats2.cache_hits == 1
    assert l2_cache._dirty is False


def test_sqlite_lock_not_treated_as_corruption_emd_noise_filter_and_jeonnam_sido_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """SQLite database is locked 비초기화, extract_eupmyeondong 오추출·부분문자열 오매칭 차단,
    전남 22개 시·군 시·도 명시 검증 및 클라이언트 close() 컨텍스트 매니저를 검증한다."""
    import sqlite3
    from pipeline.geocoder import (
        GeocodeResult,
        NaverGeocoderClient,
        _eupmyeondong_matches_text,
        extract_eupmyeondong,
    )

    # 1. SQLite database is locked(OperationalError) 발생 시 정상 DB를 .corrupt로 격리하지 않고 예외 전파
    db_path = tmp_path / "locked_cache.db"
    valid_cache = GeocodeCache(db_path)
    valid_cache.put(
        "여수시|전남광주통합특별시 여수시 중앙로 1|바다서점",
        GeocodeResult(34.7604, 127.6622, matched_query="여수시 중앙로 1", stage="stage3_core_road"),
    )
    valid_cache.save()

    orig_connect = GeocodeCache._connect_sqlite

    def _raise_locked(self, *, set_wal: bool = False):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(GeocodeCache, "_connect_sqlite", _raise_locked)
    with pytest.raises(sqlite3.OperationalError, match="locked"):
        GeocodeCache(db_path)
    monkeypatch.setattr(GeocodeCache, "_connect_sqlite", orig_connect)
    # 정상 DB가 그대로 보존되고 .corrupt 백업이 생성되지 않아야 함
    assert db_path.exists()
    assert not list(tmp_path.glob("locked_cache.db.corrupt.*"))
    reloaded = GeocodeCache(db_path)
    assert reloaded.get("여수시|전남광주통합특별시 여수시 중앙로 1|바다서점") is not None

    # 진짜 손상된 SQLite 파일은 기존대로 .corrupt.<ts> 백업 후 초기화
    corrupt_db = tmp_path / "corrupt_cache.db"
    corrupt_db.write_bytes(b"this is not a valid sqlite database file!")
    recovered_cache = GeocodeCache(corrupt_db)
    assert recovered_cache._data == {}
    assert list(tmp_path.glob("corrupt_cache.db.corrupt.*"))

    # 2. extract_eupmyeondong 일반 단어('아트갤러리', '베이커리', '관리동', 'A동', '아동') 오추출 차단
    assert extract_eupmyeondong("전남광주통합특별시 순천시 왕지4길 10 아트갤러리 2층", "순천시") is None
    assert extract_eupmyeondong("전남광주통합특별시 여수시 시청로 10 패밀리 베이커리 1층", "여수시") is None
    assert extract_eupmyeondong("전남광주통합특별시 나주시 빛가람로 100 관리동 A동", "나주시") is None
    assert extract_eupmyeondong("전남광주통합특별시 여수시 웅천중앙로 47 (웅천동, 지웰3차 301동)", "여수시") == "웅천동"
    assert extract_eupmyeondong("전남광주통합특별시 순천시 해룡면 신대리 매안로 10 아트갤러리", "순천시") == "해룡면"

    # 3. preferred_eupmyeondong 경계 기반 매칭 ('남면'이 '운남면'에 오매칭되지 않아야 함)
    assert _eupmyeondong_matches_text("남면", "전남 무안군 운남면 123") is False
    assert _eupmyeondong_matches_text("남면", "전남 담양군 남면 123") is True
    assert _eupmyeondong_matches_text("산동", "전남 여수시 연산동 10") is False

    # 4. 전남 22개 시·군 키워드 폴백 시 expected_sido='전남' 전달 및 타 시·도 문서 차단
    assert KakaoGeocoderClient._doc_matches_sigungu(
        {"address_name": "전남 여수시 중앙동 1"}, expected_sigungu="여수시", expected_sido="전남"
    ) is True
    assert KakaoGeocoderClient._doc_matches_sigungu(
        {"address_name": "전라남도 여수시 중앙동 1"}, expected_sigungu="여수시", expected_sido="전남"
    ) is True
    assert KakaoGeocoderClient._doc_matches_sigungu(
        {"address_name": "전남광주통합특별시 여수시 중앙동 1"}, expected_sigungu="여수시", expected_sido="전남"
    ) is True
    assert KakaoGeocoderClient._doc_matches_sigungu(
        {"address_name": "경남 여수시 가짜동 1"}, expected_sigungu="여수시", expected_sido="전남"
    ) is False

    # 5. KakaoGeocoderClient / NaverGeocoderClient 컨텍스트 매니저 및 close() 호출 검증
    class CloseSpySession:
        def __init__(self) -> None:
            self.closed = False

        def close(self) -> None:
            self.closed = True

    s_kakao = CloseSpySession()
    with KakaoGeocoderClient("key", session=s_kakao):  # type: ignore[arg-type]
        pass
    assert s_kakao.closed is True

    s_naver = CloseSpySession()
    with NaverGeocoderClient("id", "sec", session=s_naver):  # type: ignore[arg-type]
        pass
    assert s_naver.closed is True


def test_gwangju_5gu_fallback_place_name_guard_sigungu_boundary_and_naver_region_reject(
    tmp_path: Path,
):
    """① 광주 5개 구 통합특별시 폴백('광주광역시'), ③ 키워드 상호명(place_name) 검증,
    ④-A 시·군 경계 매칭, ④-B 네이버 행정구역 중심점 차단을 검증한다."""
    from pipeline.geocoder import NaverGeocoderClient, _place_name_matches_store

    # 1. 광주 5개 구 통합특별시 도로명·지번 주소 -> '전라남도'가 아닌 '광주광역시'로 2·3단계 폴백 생성
    gj_road = dict(
        build_fallback_address_queries("전남광주통합특별시 북구 첨단과기로 235 1층", "전남 외")
    )
    assert gj_road["stage2_legacy_prefix"] == "광주광역시 북구 첨단과기로 235 1층"
    assert gj_road["stage3_core_road"] == "광주광역시 북구 첨단과기로 235"

    gj_lot = dict(
        build_fallback_address_queries("전남광주통합특별시 북구 오룡동 100 1층", "전남 외")
    )
    assert gj_lot["stage2_legacy_prefix"] == "광주광역시 북구 오룡동 100 1층"
    assert gj_lot["stage3_core_lot"] == "광주광역시 북구 오룡동 100"

    # 2. 상호명 일치 검증: 동종 타 매장 차단, 변형/축약 동일 매장 허용
    assert _place_name_matches_store("하늘피아노미술학원", "하늘피아노학원") is True
    assert _place_name_matches_store("하늘피아노학원", "별빛피아노학원") is False
    assert _place_name_matches_store("김철수태권도장", "박영희태권도장") is False
    assert _place_name_matches_store("(주)꿈나무서점 여수점", "꿈나무서점") is True

    class PlaceNameKakaoSession:
        def get(self, url, headers=None, params=None, timeout=None):
            class R:
                status_code = 200
                headers: dict[str, str] = {}

                def json(self):
                    if "address.json" in url:
                        return {"documents": []}
                    q = (params or {}).get("query", "")
                    if "금광블루빌아파트" in q:
                        return {
                            "documents": [
                                {
                                    "place_name": "금광블루빌아파트",
                                    "x": "127.6959",
                                    "y": "34.9407",
                                    "address_name": "전남 광양시 마동 10",
                                }
                            ]
                        }
                    return {
                        "documents": [
                            {
                                "place_name": "별빛피아노학원",
                                "x": "127.6601",
                                "y": "34.7601",
                                "address_name": "전남 여수시 학동 10",
                            },
                            {
                                "place_name": "하늘피아노학원",
                                "x": "127.6622",
                                "y": "34.7568",
                                "address_name": "전남 여수시 학동 20",
                            },
                        ]
                    }

            return R()

    kakao = KakaoGeocoderClient("key", session=PlaceNameKakaoSession(), max_retries=0)  # type: ignore[arg-type]
    # 1순위 '별빛피아노학원'은 상호 불일치로 스킵하고 2순위 '하늘피아노학원' 채택
    s_match = NormalizedStore(
        "pm1", 1, "하늘피아노미술학원", "CAREER_APTITUDE", "학원", "여수시", "전남광주통합특별시 여수시 학동 없는길 1"
    )
    res_match, _ = StoreGeocoder(
        client=kakao,
        cache=GeocodeCache(tmp_path / "pm_cache.db"),
        request_delay_seconds=0.0,
    ).geocode_store(s_match)
    assert res_match.latitude == pytest.approx(34.7568)
    assert res_match.longitude == pytest.approx(127.6622)

    # 전혀 일치하는 매장이 없으면 타 매장 좌표를 오매핑하지 않고 실패 처리
    s_wrong = NormalizedStore(
        "pm2", 2, "무지개피아노학원", "CAREER_APTITUDE", "학원", "여수시", "전남광주통합특별시 여수시 학동 없는길 2"
    )
    res_wrong, _ = StoreGeocoder(
        client=kakao,
        cache=GeocodeCache(tmp_path / "pm_cache2.db"),
        request_delay_seconds=0.0,
    ).geocode_store(s_wrong)
    assert res_wrong.latitude is None

    # 건물명 키워드 폴백(stage3_building_keyword)은 place_name 상호 검증을 적용하지 않고 건물 좌표 정상 확보
    s_bldg = NormalizedStore(
        "pm3", 3, "무지개음악학원", "CAREER_APTITUDE", "학원", "광양시", "전남광주통합특별시 광양시 마동 금광블루빌아파트 상가 1층"
    )
    res_bldg, _ = StoreGeocoder(
        client=kakao,
        cache=GeocodeCache(tmp_path / "pm_cache3.db"),
        request_delay_seconds=0.0,
    ).geocode_store(s_bldg)
    assert res_bldg.latitude == pytest.approx(34.9407)
    assert res_bldg.stage == "stage3_building_keyword"

    # 3. 시·군·구 2순위 텍스트 검증에서 부분 문자열 오매칭 차단 ('북구' in '북구청로', '남구' in '강남구')
    assert KakaoGeocoderClient._doc_matches_sigungu(
        {"address_name": "광주 서구 북구청로 10"}, expected_sigungu="북구", expected_sido="광주"
    ) is False
    assert KakaoGeocoderClient._doc_matches_sigungu(
        {"address_name": "서울 강남구 역삼동 10"}, expected_sigungu="남구", expected_sido="서울"
    ) is False
    assert KakaoGeocoderClient._doc_matches_sigungu(
        {"address_name": "광주 북구 첨단과기로 235"}, expected_sigungu="북구", expected_sido="광주"
    ) is True

    # 4. NaverGeocoderClient 행정구역 중심점(BUILDING_NUMBER/LAND_NUMBER 모두 빈 문자열) 차단
    class NaverRegionAndValidSession:
        def __init__(self, addresses: list[dict]) -> None:
            self.addresses = addresses

        def get(self, *args, **kwargs):
            addresses = self.addresses

            class R:
                status_code = 200
                headers: dict[str, str] = {}

                def json(self):
                    return {"addresses": addresses}

            return R()

    region_only_addr = {
        "x": "127.6600",
        "y": "34.7600",
        "roadAddress": "",
        "jibunAddress": "전라남도 여수시 학동",
        "addressElements": [
            {"types": ["SIDO"], "longName": "전라남도", "shortName": "전남"},
            {"types": ["SIGUGUN"], "longName": "여수시", "shortName": "여수시"},
            {"types": ["BUILDING_NUMBER"], "longName": "", "shortName": ""},
            {"types": ["LAND_NUMBER"], "longName": "", "shortName": ""},
        ],
    }
    valid_addr = {
        "x": "127.6622",
        "y": "34.7568",
        "roadAddress": "전라남도 여수시 망마로 61",
        "jibunAddress": "전라남도 여수시 학동 100",
        "addressElements": [
            {"types": ["SIDO"], "longName": "전라남도", "shortName": "전남"},
            {"types": ["SIGUGUN"], "longName": "여수시", "shortName": "여수시"},
            {"types": ["BUILDING_NUMBER"], "longName": "61", "shortName": "61"},
            {"types": ["LAND_NUMBER"], "longName": "100", "shortName": "100"},
        ],
    }
    nv_region_only = NaverGeocoderClient(
        "id", "sec", session=NaverRegionAndValidSession([region_only_addr]), max_retries=0  # type: ignore[arg-type]
    )
    assert nv_region_only.geocode_address("전라남도 여수시 학동", expected_sigungu="여수시") is None

    nv_mixed = NaverGeocoderClient(
        "id", "sec", session=NaverRegionAndValidSession([region_only_addr, valid_addr]), max_retries=0  # type: ignore[arg-type]
    )
    assert nv_mixed.geocode_address("전라남도 여수시 망마로 61", expected_sigungu="여수시") == pytest.approx(
        (34.7568, 127.6622)
    )


def test_mixed_metro_outside_address_fallback_and_building_cache_beats_failed_cooldown_and_total_transient_breaker(
    tmp_path: Path,
):
    """1-4(전남광주통합특별시+타 광역시·도 혼합 오기입 폴백),
    1-5(동일 건물 주소 캐시가 실패 캐시 쿨다운보다 우선 복구),
    2-2(간헐적 일시 오류 누적 상한 회로 차단기) 검증."""
    from pipeline.geocoder import (
        FAIL_REASON_NO_RESULT,
        GeocoderTransientError,
        GeocodeResult,
        build_fallback_address_queries,
        extract_outside_region,
    )

    # 1-4: '전남광주통합특별시 광주광역시 북구 ...' / '전남광주통합특별시 서울특별시 강남구 ...'
    assert extract_outside_region("전남광주통합특별시 광주광역시 북구 용봉로 77") == ("광주", "북구")
    assert extract_outside_region("전남광주통합특별시 서울특별시 강남구 테헤란로 152") == ("서울", "강남구")

    q_gj = dict(build_fallback_address_queries("전남광주통합특별시 광주광역시 북구 용봉로 77 2층", "전남 외"))
    assert q_gj["stage2_legacy_prefix"] == "광주광역시 북구 용봉로 77 2층"
    assert q_gj["stage3_core_road"] == "광주광역시 북구 용봉로 77"

    q_seoul = dict(build_fallback_address_queries("전남광주통합특별시 서울특별시 강남구 테헤란로 152 3층", "전남 외"))
    assert q_seoul["stage2_legacy_prefix"] == "서울특별시 강남구 테헤란로 152 3층"
    assert q_seoul["stage3_core_road"] == "서울특별시 강남구 테헤란로 152"

    # 1-5: 동일 건물 A 매장이 실패 캐시 쿨다운(14일) 중이라도 B 매장의 유효 주소 캐시가 있으면 즉시 복구
    def _mk_store(store_id: str, sigungu: str, name: str, addr: str) -> NormalizedStore:
        return NormalizedStore(
            id=store_id,
            source_seq_no=1,
            name=name,
            category="EDUCATION",
            raw_category="서점",
            sigungu=sigungu,
            address=addr,
        )

    cache = GeocodeCache(tmp_path / "bldg_priority.db")
    shared_addr = "전남광주통합특별시 여수시 망마로 61"
    store_a = _mk_store("sa", "여수시", "가나다서점", shared_addr)
    store_b = _mk_store("sb", "여수시", "하하피아노", shared_addr)
    # A는 1일 전 실패 캐시(쿨다운 14일 이내), B는 유효 stage1_official 성공 캐시
    cache.put(
        f"{store_a.sigungu}|{store_a.address}|{store_a.name}",
        GeocodeResult(
            None,
            None,
            stage="failed",
            fail_reason_code=FAIL_REASON_NO_RESULT,
            fail_reason_detail="결과 없음",
        ),
    )
    cache.put(
        f"{store_b.sigungu}|{store_b.address}|{store_b.name}",
        GeocodeResult(
            34.7568,
            127.6612,
            matched_query=shared_addr,
            stage="stage1_official",
        ),
    )
    cache.save()

    class _NeverCallClient(BaseGeocoderClient):
        def geocode_address(self, query: str, expected_sigungu=None):
            raise AssertionError("API 호출 없이 동일 건물 캐시로 복구되어야 합니다.")

    geocoder = StoreGeocoder(
        client=_NeverCallClient(),
        cache=GeocodeCache(tmp_path / "bldg_priority.db"),
        request_delay_seconds=0.0,
        retry_failed_cache=True,
        failed_cache_retry_days=14,
    )
    stats = geocoder.geocode_all([store_a, store_b])
    assert stats.api_calls == 0
    assert stats.succeeded == 2
    assert stats.failed == 0
    assert store_a.latitude == pytest.approx(34.7568)
    assert store_a.longitude == pytest.approx(127.6612)

    # 2-2: 연속 실패 상한(10)은 넘지 않지만 간헐적 일시 오류가 누적 상한(3)에 도달하면 회로 차단기 작동
    class _IntermittentTransientClient(BaseGeocoderClient):
        def __init__(self) -> None:
            self.idx = 0

        def geocode_address(self, query: str, expected_sigungu=None):
            self.idx += 1
            # 홀수 번은 일시 오류, 짝수 번은 성공 -> 연속 오류는 항상 1이지만 누적 오류는 계속 증가
            if self.idx % 2 == 1:
                raise GeocoderTransientError("간헐적 503 오류")
            return (34.7604, 127.6622)

    intermittent_stores = [
        _mk_store(f"t{i}", "여수시", f"매장{i}", f"전남광주통합특별시 여수시 중앙로 {i}")
        for i in range(1, 8)
    ]
    transient_cache_path = tmp_path / "transient_total.db"
    geocoder_breaker = StoreGeocoder(
        client=_IntermittentTransientClient(),
        cache=GeocodeCache(transient_cache_path),
        request_delay_seconds=0.0,
        max_consecutive_transient_errors=10,
        max_total_transient_errors=3,
    )
    with pytest.raises(GeocoderTransientError, match="누적 일시 오류"):
        geocoder_breaker.geocode_all(intermittent_stores)

    # 중단 전 성공한 2건은 finally에서 안전하게 캐시에 저장되어야 함
    reloaded = GeocodeCache(transient_cache_path)
    saved_ok = sum(
        1
        for s in intermittent_stores
        if (r := reloaded.get(f"{s.sigungu}|{s.address}|{s.name}")) is not None
        and r.latitude is not None
    )
    assert saved_ok == 2


def test_audit_fixes_building_keyword_gwangju_gu_road_center_strict_emd_typos_mtime_and_prune_flag(
    tmp_path: Path,
):
    """감사 반영 항목 검증:
    - 광역시 '구' 보존 건물명 키워드 추출 및 '광주시 ~구' 관외 추출
    - 카카오 address_type='ROAD' 중심점 명시적 차단
    - stage3_building_keyword 동명 건물 타 읍면동 오매핑 차단(strict_eupmyeondong)
    - 외부 address_typos.json 갱신 시 실패 캐시 쿨다운 자동 우회
    - geocode_all(prune_stale=False) 부분 수집 시 기존 오래된 캐시 보존
    """
    import os
    from datetime import datetime, timedelta
    from pipeline.geocoder import GeocodeResult, _KST, extract_outside_region

    # 1. 광역시 '구' 정보 보존 및 '광주시 북구' 관외 인식
    assert extract_outside_region("광주시 북구 용봉로 10") == ("광주", "북구")
    assert extract_outside_region("광주시 경충대로 10") is None
    assert (
        extract_building_keyword("광주광역시 북구 용봉로 10 (용봉동, 현대아파트)", "광주 북구")
        == "광주 북구 현대아파트"
    )
    assert (
        extract_building_keyword("광주광역시 북구 용봉동 현대아파트 101동", "광주 북구")
        == "광주 북구 용봉동 현대아파트"
    )

    # 2. KakaoGeocoderClient._is_imprecise_address_doc이 ROAD 중심점을 명시적으로 차단
    assert (
        KakaoGeocoderClient._is_imprecise_address_doc(
            {"address_type": "ROAD", "address_name": "전남 여수시 망마로", "road_address": None}
        )
        is True
    )

    # 3. stage3_building_keyword에서 같은 시·군 타 읍·면·동 동명 상가 오매핑 차단
    class WrongDongBuildingSession:
        def __init__(self) -> None:
            self.queries: list[str] = []

        def get(self, url, headers=None, params=None, timeout=None):
            if "keyword.json" in url:
                self.queries.append((params or {}).get("query", ""))

            class R:
                status_code = 200
                headers: dict[str, str] = {}

                def json(self):
                    if "address.json" in url:
                        return {"documents": []}
                    return {
                        "documents": [
                            {
                                "place_name": "중앙상가",
                                "x": "127.6700",
                                "y": "34.7450",
                                "address_name": "전남 여수시 웅천동 55",
                                "road_address_name": "전남 여수시 웅천로 55",
                            }
                        ]
                    }

            return R()

    bldg_sess = WrongDongBuildingSession()
    kakao = KakaoGeocoderClient("key", session=bldg_sess, max_retries=0)  # type: ignore[arg-type]
    store_bldg = NormalizedStore(
        "b_wrong_dong",
        1,
        "바다음악교습소",
        "CAREER_APTITUDE",
        "학원",
        "여수시",
        "전남광주통합특별시 여수시 시청로 10 (학동, 중앙상가)",
    )
    res_bldg, _ = StoreGeocoder(
        client=kakao,
        cache=GeocodeCache(tmp_path / "bldg_emd.db"),
        request_delay_seconds=0.0,
    ).geocode_store(store_bldg)
    assert res_bldg.latitude is None
    assert "여수시 학동 중앙상가" in bldg_sess.queries

    # 4. 외부 address_typos.json mtime이 실패 캐시 updated_at보다 최신이면 14일 쿨다운을 자동 우회
    cache_dir = tmp_path / "typo_cooldown"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_db = cache_dir / "geocode_cache.db"
    typos_path = cache_dir / "address_typos.json"

    t_cache = GeocodeCache(cache_db)
    s_typo = NormalizedStore(
        "tp1",
        1,
        "오타서점",
        "EDUCATION",
        "서점",
        "여수시",
        "전남광주통합특별시 여수시 망마오 61",
    )
    t_cache.put(
        f"{s_typo.sigungu}|{s_typo.address}|{s_typo.name}",
        GeocodeResult(None, None, stage="failed", fail_reason_code=FAIL_REASON_NO_RESULT),
    )
    t_cache.save()

    typos_path.write_text(json.dumps({"여수시 망마오": "여수시 망마로"}, ensure_ascii=False), encoding="utf-8")
    future_ts = (datetime.now(_KST) + timedelta(minutes=5)).timestamp()
    os.utime(typos_path, (future_ts, future_ts))

    class FixedTypoClient(BaseGeocoderClient):
        def __init__(self) -> None:
            self.calls = 0

        def geocode_address(self, query: str, expected_sigungu=None):
            self.calls += 1
            if query == "여수시 망마로 61":
                return (34.7568, 127.6612)
            return None

    typo_client = FixedTypoClient()
    stats_typo = StoreGeocoder(
        client=typo_client,
        cache=GeocodeCache(cache_db),
        request_delay_seconds=0.0,
        retry_failed_cache=True,
        failed_cache_retry_days=14,
    ).geocode_all([s_typo])
    assert typo_client.calls >= 1
    assert stats_typo.succeeded == 1
    assert s_typo.latitude == pytest.approx(34.7568)

    # 5. prune_stale=False 지정 시(부분 수집) 180일 경과 비활성 캐시 키가 삭제되지 않고 보존됨
    p_cache_path = tmp_path / "partial_prune.db"
    p_cache = GeocodeCache(p_cache_path, gc_max_age_days=180)
    old_iso = (datetime.now(_KST) - timedelta(days=200)).isoformat(timespec="seconds")
    old_key = "여수시|전남광주통합특별시 여수시 옛길 9|보존매장"
    p_cache._data[old_key] = {"lat": 34.75, "lng": 127.65, "stage": "stage1_official", "updated_at": old_iso}
    p_cache._pending_upserts[old_key] = p_cache._data[old_key]
    p_cache._dirty = True
    p_cache.save()

    other_store = NormalizedStore("p1", 1, "일부매장", "EDUCATION", "서점", "여수시", "전남광주통합특별시 여수시 망마로 61", latitude=34.7568, longitude=127.6612)
    StoreGeocoder(
        client=NoOpGeocoderClient(),
        cache=GeocodeCache(p_cache_path, gc_max_age_days=180),
        request_delay_seconds=0.0,
    ).geocode_all([other_store], prune_stale=False)
    assert GeocodeCache(p_cache_path).get(old_key) is not None


def test_geocode_cache_preload_false_skips_full_load_and_upserts(tmp_path: Path):
    """#5: preload=False로 열린 SQLite 캐시는 기존 행을 풀 로드하지 않으면서 증분 UPSERT 시 기존 행을 보존한다."""
    from pipeline.geocoder import GeocodeResult

    db_path = tmp_path / "preload_false.db"
    c1 = GeocodeCache(db_path, preload=True)
    c1.put(
        "여수시|전남광주통합특별시 여수시 중앙로 1|기존서점",
        GeocodeResult(34.76, 127.66, matched_query="여수시 중앙로 1", stage="stage1_official"),
    )
    c1.save()

    # preload=False로 오픈 시 메모리 _data는 비어 있음
    c2 = GeocodeCache(db_path, preload=False)
    assert c2._data == {}
    c2.put(
        "목포시|전남광주통합특별시 목포시 원산로 1|신규서점",
        GeocodeResult(34.81, 126.39, matched_query="목포시 원산로 1", stage="stage1_official"),
    )
    c2.save()

    # 다시 preload=True로 로드하면 기존 행과 신규 행이 모두 보존되어 있어야 함
    c3 = GeocodeCache(db_path, preload=True)
    assert c3.get("여수시|전남광주통합특별시 여수시 중앙로 1|기존서점") is not None
    assert c3.get("목포시|전남광주통합특별시 목포시 원산로 1|신규서점") is not None

    # preload=False 인스턴스에서도 delete() 호출 시 SQLite DB의 해당 키만 안전 삭제된다.
    c4 = GeocodeCache(db_path, preload=False)
    c4.delete("여수시|전남광주통합특별시 여수시 중앙로 1|기존서점")
    c4.save()
    c5 = GeocodeCache(db_path, preload=True)
    assert c5.get("여수시|전남광주통합특별시 여수시 중앙로 1|기존서점") is None
    assert c5.get("목포시|전남광주통합특별시 목포시 원산로 1|신규서점") is not None
