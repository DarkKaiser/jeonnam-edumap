"""관리자 대시보드 신규 1~9번 기능 통합·단위 테스트.

검증 범위:
1. 수동 좌표 영구 저장·수정·해제 + 번들 즉시 재빌드 + 자동 수집 시 덮어쓰기 방지
2. 단건 지오코딩 재시도 / 커스텀 쿼리 좌표 검색·반영
3. 로그 레벨 빠른 필터(all/warn/error) 및 키워드 조합
4. 전체 사용처 정렬(recent/updated/first_seen/name) 및 CSV 스트리밍 내보내기
5. 시·군별 / 업종별 분포 통계 집계
6. 텔레그램 알림(notify-server) 테스트 발송(미설정/성공/쿨다운/실패)
7. 수집 진행 중 수동 좌표 쓰기 충돌 차단(409)
"""

from __future__ import annotations

import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import requests

from pipeline.admin_auth import AdminAuthConfig, AdminAuthenticator
from pipeline.admin_server import AdminHTTPServer
from pipeline.builder import KST, load_existing_manifest, load_existing_stores
from pipeline.geocoder import (
    BaseGeocoderClient,
    FAIL_REASON_NO_RESULT,
    FAIL_REASON_ONLINE_URL,
    GeocodeCache,
    GeocodeFailureRecord,
    GeocodeResult,
    GeocodeStats,
    StoreGeocoder,
)
from pipeline.history_store import HistoryStore
from pipeline.jge_fetcher import RawStoreRecord
from pipeline.normalizer import NormalizedStore
from pipeline.notifier import BaseNotifier, NoOpNotifier
from pipeline.scheduler import SyncState, execute_sync


class _StubGeoClient(BaseGeocoderClient):
    """단건 재시도 / 커스텀 쿼리 / 자동 수집 덮어쓰기 방지 검증용 스텁 클라이언트."""

    supports_keyword_search = True

    def __init__(self, responses: Optional[dict[str, tuple[float, float]]] = None) -> None:
        self.responses = responses or {}
        self.calls: list[tuple[str, str]] = []

    def geocode_address(
        self,
        query: str,
        expected_sigungu: Optional[str] = None,
        expected_sido: Optional[str] = None,
    ) -> Optional[tuple[float, float]]:
        self.calls.append(("address", query))
        return self.responses.get(query)

    def geocode_keyword(
        self,
        keyword: str,
        expected_sigungu: Optional[str] = None,
        preferred_eupmyeondong: Optional[str] = None,
        strict_eupmyeondong: bool = False,
        expected_sido: Optional[str] = None,
        expected_place_name: Optional[str] = None,
    ) -> Optional[tuple[float, float]]:
        self.calls.append(("keyword", keyword))
        return self.responses.get(keyword)


class _FakeFetcher:
    last_source_total_count = 2

    def __init__(self, records: list[RawStoreRecord]) -> None:
        self._records = records

    def fetch_full_with_categories(self, max_pages_per_category=None) -> list[RawStoreRecord]:
        return list(self._records)


class _RecordingNotifier(BaseNotifier):
    def __init__(self, should_succeed: bool = True) -> None:
        self.should_succeed = should_succeed
        self.messages: list[str] = []

    def notify(self, message: str) -> bool:
        self.messages.append(message)
        return self.should_succeed

    def notify_error(self, message: str) -> bool:
        self.messages.append(message)
        return self.should_succeed


def _seed_stores(history: HistoryStore) -> int:
    t0 = datetime(2026, 12, 6, 9, 0, tzinfo=KST)
    s1 = NormalizedStore(
        id="st01",
        source_seq_no=1,
        name="가나다서점",
        category="EDUCATION",
        raw_category="서점",
        sigungu="여수시",
        address="전라남도 여수시 중앙로 1",
        latitude=34.7604,
        longitude=127.6622,
    )
    s2 = NormalizedStore(
        id="st02",
        source_seq_no=2,
        name="목포미확인학원",
        category="CAREER_APTITUDE",
        raw_category="학원",
        sigungu="목포시",
        address="전라남도 목포시 알수없는길",
        latitude=None,
        longitude=None,
    )
    s3 = NormalizedStore(
        id="st03",
        source_seq_no=3,
        name="=위험수식상점",
        category="EDUCATION",
        raw_category="문구",
        sigungu="여수시",
        address="전라남도 여수시 학동로 10",
        latitude=34.7561,
        longitude=127.6601,
    )
    stats = GeocodeStats(
        total=3,
        cache_hits=0,
        api_calls=6,
        succeeded=2,
        failed=1,
        failures=(
            GeocodeFailureRecord(
                store_id="st02",
                source_seq_no=2,
                sigungu="목포시",
                name="목포미확인학원",
                category="CAREER_APTITUDE",
                address=s2.address,
                reason_code=FAIL_REASON_NO_RESULT,
                reason_detail="폴백 검색 결과 없음",
                attempted_queries=("stage1_official:전라남도 목포시 알수없는길",),
            ),
        ),
        store_results={
            "st01": GeocodeResult(34.7604, 127.6622, matched_query="여수시 중앙로 1", stage="stage1_official"),
            "st02": GeocodeResult(
                None,
                None,
                stage="failed",
                fail_reason_code=FAIL_REASON_NO_RESULT,
                fail_reason_detail="폴백 검색 결과 없음",
                attempted_queries=("stage1_official:전라남도 목포시 알수없는길",),
            ),
            "st03": GeocodeResult(34.7561, 127.6601, matched_query="여수시 학동로 10", stage="stage1_official"),
        },
    )
    run_id = history.start_run(mode="initial", trigger_source="scheduler", started_at=t0)
    history.complete_run(
        run_id,
        changed=True,
        version="20261206-090000-3",
        total_count=3,
        added_count=3,
        updated_count=0,
        removed_count=0,
        geocoded_count=2,
        ungeocoded_count=1,
        elapsed_seconds=3.0,
        geocode_stats=stats,
        merged_stores=[s1, s2, s3],
        added_ids={"st01", "st02", "st03"},
        updated_ids=set(),
        removed_stores=[],
        finished_at=t0 + timedelta(seconds=3),
    )
    return run_id


def _login_session(base: str) -> tuple[requests.Session, str]:
    http = requests.Session()
    http.trust_env = False
    resp = http.post(
        f"{base}/api/auth/login",
        json={"username": "admin", "password": "test-password"},
        timeout=5,
    )
    assert resp.status_code == 200
    return http, resp.json()["csrfToken"]


def test_manual_coords_bundle_rebuild_single_retry_csv_distribution_logs_and_notify(tmp_path: Path):
    public_dir = tmp_path / "public"
    public_dir.mkdir(parents=True, exist_ok=True)
    log_dir = tmp_path / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    (log_dir / "jeonnam-edumap-server.log").write_text(
        "2026-12-06 09:00:00 [INFO] pipeline.server: 일반 시작 로그\n"
        "2026-12-06 09:00:02 [WARNING] pipeline.scheduler: 수집 경고 발생\n"
        "2026-12-06 09:00:05 [ERROR] pipeline.geocoder: 지오코딩 치명 오류\n"
        "2026-12-06 09:00:06 [WARNING] pipeline.server: 다른 경고\n",
        encoding="utf-8",
    )

    history = HistoryStore(tmp_path / "history" / "edumap_history.db")
    _seed_stores(history)
    sync_state = SyncState(public_dir, history_store=history)
    notifier = _RecordingNotifier(should_succeed=True)

    geo_responses = {
        "전라남도 목포시 백년대로 100": (34.81182, 126.39217),
    }

    def _geocoder_factory() -> StoreGeocoder:
        return StoreGeocoder(
            client=_StubGeoClient(geo_responses),
            cache=GeocodeCache(tmp_path / "cache" / "geocode_cache.db"),
            request_delay_seconds=0.0,
        )

    auth = AdminAuthenticator(
        AdminAuthConfig(username="admin", password="test-password", cookie_secure=False)
    )
    server = AdminHTTPServer(
        server_address=("127.0.0.1", 0),
        history_store=history,
        sync_state=sync_state,
        build_meta={"appName": "jeonnam-edumap-server", "version": "v2.0.0"},
        authenticator=auth,
        log_dir=log_dir,
        public_dir=public_dir,
        notifier=notifier,
        geocoder_factory=_geocoder_factory,
        notify_test_cooldown_seconds=5.0,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    http, csrf = _login_session(base)
    headers = {"X-CSRF-Token": csrf}

    try:
        # 1. 개요 분포 통계 및 기능 플래그 확인
        ov = http.get(f"{base}/api/overview", timeout=5).json()
        assert ov["canTestNotify"] is True
        assert ov["canGeocodeRetry"] is True
        dist = ov["history"]["distribution"]
        sigungu_map = {x["name"]: x for x in dist["bySigungu"]}
        assert sigungu_map["여수시"]["total"] == 2
        assert sigungu_map["목포시"]["ungeocoded"] == 1

        dist_api = http.get(f"{base}/api/stats/distribution", timeout=5).json()
        assert len(dist_api["byCategory"]) == 2

        # 2. 전체 사용처 정렬(name) & CSV 내보내기 (수식 인젝션 방어 포함)
        sorted_res = http.get(f"{base}/api/stores?sort=name", timeout=5).json()
        names = [x["name"] for x in sorted_res["items"]]
        assert names == ["=위험수식상점", "가나다서점", "목포미확인학원"]

        csv_resp = http.get(f"{base}/api/stores/export.csv?sigungu=여수시&sort=name", timeout=5)
        assert csv_resp.status_code == 200
        assert csv_resp.headers.get("Transfer-Encoding", "").lower() == "chunked"
        csv_text = csv_resp.content.decode("utf-8-sig")
        assert "가나다서점" in csv_text
        assert "'=위험수식상점" in csv_text
        assert "목포미확인학원" not in csv_text

        # 3. 로그 레벨 빠른 필터(all/warn/error) + 키워드 AND 필터
        err_logs = http.get(
            f"{base}/api/logs/content?file=jeonnam-edumap-server.log&level=error",
            timeout=5,
        ).json()
        assert err_logs["matchedLines"] == 1
        assert "[ERROR]" in err_logs["lines"][0]

        warn_logs = http.get(
            f"{base}/api/logs/content?file=jeonnam-edumap-server.log&level=warn",
            timeout=5,
        ).json()
        assert warn_logs["matchedLines"] == 3

        warn_kw_logs = http.get(
            f"{base}/api/logs/content?file=jeonnam-edumap-server.log&level=warn&q=수집",
            timeout=5,
        ).json()
        assert warn_kw_logs["matchedLines"] == 1
        assert "수집 경고 발생" in warn_kw_logs["lines"][0]

        # 4. 수동 좌표 저장 (범위 오류 400 -> 정상 200 + 번들 즉시 재빌드 + 실패 목록 해소)
        bad_coord = http.post(
            f"{base}/api/stores/st02/manual-coords",
            headers=headers,
            json={"latitude": 10.0, "longitude": 127.0},
            timeout=5,
        )
        assert bad_coord.status_code == 400

        ok_coord = http.post(
            f"{base}/api/stores/st02/manual-coords",
            headers=headers,
            json={"latitude": 34.812345, "longitude": 126.391111, "memo": "카카오맵 확인"},
            timeout=5,
        )
        assert ok_coord.status_code == 200
        payload = ok_coord.json()
        assert payload["ok"] is True
        assert payload["bundleRebuilt"] is True
        assert payload["detail"]["store"]["geocodeStage"] == "manual"
        assert payload["detail"]["store"]["isManualCoordinate"] is True
        assert payload["detail"]["manualCoordinate"]["memo"] == "카카오맵 확인"

        # 번들이 즉시 재빌드되어 stores.json.gz / manifest.json에 반영되었는지 확인
        manifest = load_existing_manifest(public_dir)
        assert manifest is not None
        assert manifest["geocodedCount"] == 3
        assert manifest["ungeocodedCount"] == 0
        bundled = {s.id: s for s in load_existing_stores(public_dir)}
        assert bundled["st02"].latitude == 34.812345
        assert bundled["st02"].longitude == 126.391111

        # 최신 지오코딩 실패 목록에서 즉시 해소되었는지 확인
        fails_after = http.get(f"{base}/api/geocode-failures", timeout=5).json()
        assert fails_after["total"] == 0

        # 전체 사용처에서 geocode_status=manual 필터 조회
        manual_only = http.get(f"{base}/api/stores?geocode_status=manual", timeout=5).json()
        assert manual_only["total"] == 1
        assert manual_only["items"][0]["id"] == "st02"

        # 5. 수동 좌표 해제 -> 미확인 상태 복귀 + 번들 즉시 재빌드
        del_resp = http.post(
            f"{base}/api/stores/st02/manual-coords/delete",
            headers=headers,
            timeout=5,
        )
        assert del_resp.status_code == 200
        del_data = del_resp.json()
        assert del_data["bundleRebuilt"] is True
        assert del_data["detail"]["manualCoordinate"] is None
        assert del_data["detail"]["store"]["geocodeStatus"] == "failed"
        assert load_existing_manifest(public_dir)["geocodedCount"] == 2

        # 6. 단건 지오코딩 재시도 (자동 실패 -> 커스텀 쿼리 미리 조회(apply=False) -> 바로 반영(apply=True))
        retry_fail = http.post(
            f"{base}/api/stores/st02/geocode-retry",
            headers=headers,
            json={"apply": True},
            timeout=5,
        )
        assert retry_fail.status_code == 200
        assert retry_fail.json()["matched"] is False
        assert retry_fail.json()["applied"] is False

        retry_preview = http.post(
            f"{base}/api/stores/st02/geocode-retry",
            headers=headers,
            json={"customQuery": "전라남도 목포시 백년대로 100", "apply": False},
            timeout=5,
        )
        assert retry_preview.status_code == 200
        rp = retry_preview.json()
        assert rp["matched"] is True
        assert rp["applied"] is False
        assert rp["bundleRebuilt"] is False
        assert rp["latitude"] == 34.81182
        assert load_existing_manifest(public_dir)["geocodedCount"] == 2  # 미리 조회만 했으므로 번들 미변경

        retry_custom = http.post(
            f"{base}/api/stores/st02/geocode-retry",
            headers=headers,
            json={"customQuery": "전라남도 목포시 백년대로 100", "apply": True},
            timeout=5,
        )
        assert retry_custom.status_code == 200
        rc = retry_custom.json()
        assert rc["matched"] is True
        assert rc["applied"] is True
        assert rc["stage"] == "custom_query"
        assert rc["bundleRebuilt"] is True
        assert rc["latitude"] == 34.81182
        assert load_existing_manifest(public_dir)["geocodedCount"] == 3

        # 7. 수집 진행 중 수동 좌표 저장 시 409 Conflict 차단 확인
        sync_state.mark_started()
        try:
            conflict_resp = http.post(
                f"{base}/api/stores/st02/manual-coords",
                headers=headers,
                json={"latitude": 34.81, "longitude": 126.39},
                timeout=5,
            )
            assert conflict_resp.status_code == 409
        finally:
            sync_state.clear_in_progress()

        # 8. 텔레그램 알림 테스트 발송 (성공 -> 쿨다운 429)
        notify_ok = http.post(f"{base}/api/notify/test", headers=headers, timeout=5)
        assert notify_ok.status_code == 200
        assert len(notifier.messages) == 1
        assert "관리자 테스트 알림" in notifier.messages[0]

        notify_cd = http.post(f"{base}/api/notify/test", headers=headers, timeout=5)
        assert notify_cd.status_code == 429
    finally:
        http.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_manual_coordinate_persists_across_automatic_sync(tmp_path: Path):
    """수동 지정된 좌표는 이후 정기 자동 수집(execute_sync) 시 주소가 바뀌어도 덮어쓰지 않고 최우선 유지된다."""
    public_dir = tmp_path / "public"
    public_dir.mkdir(parents=True, exist_ok=True)
    history = HistoryStore(tmp_path / "history" / "edumap_history.db")

    raw1 = RawStoreRecord(
        101,
        "목포",
        "목포희망서점",
        "서점",
        "전라남도 목포시 알수없는옛길 1",
        "교육활동",
    )
    stub_client = _StubGeoClient({})
    geocoder = StoreGeocoder(
        client=stub_client,
        cache=GeocodeCache(tmp_path / "cache" / "geocode_cache.db"),
        request_delay_seconds=0.0,
    )

    # 1차 수집: 지오코딩 실패
    out1 = execute_sync(
        fetcher=_FakeFetcher([raw1]),
        geocoder=geocoder,
        public_dir=public_dir,
        notifier=NoOpNotifier(),
        history_store=history,
        use_process_lock=False,
    )
    assert out1.geocoded_count == 0
    stores_after_1 = history.list_stores()["items"]
    assert len(stores_after_1) == 1
    store_id = stores_after_1[0]["id"]

    # 관리자가 수동 좌표 등록
    detail = history.set_manual_coordinate(
        store_id,
        34.815555,
        126.395555,
        memo="현장 좌표 확인",
    )
    assert detail is not None
    assert detail["store"]["geocodeStage"] == "manual"

    # 2차 정기 수집: API가 다른 좌표를 돌려줄 수 있는 상태여도 수동 좌표가 API 호출 없이 최우선 유지되어야 함
    stub_client2 = _StubGeoClient({"전라남도 목포시 알수없는옛길 1": (34.900000, 126.500000)})
    geocoder2 = StoreGeocoder(
        client=stub_client2,
        cache=GeocodeCache(tmp_path / "cache" / "geocode_cache.db"),
        request_delay_seconds=0.0,
    )
    out2 = execute_sync(
        fetcher=_FakeFetcher([raw1]),
        geocoder=geocoder2,
        public_dir=public_dir,
        notifier=NoOpNotifier(),
        history_store=history,
        use_process_lock=False,
    )
    assert out2.geocoded_count == 1
    assert len(stub_client2.calls) == 0  # 수동 좌표 매장은 외부 API 호출 생략

    bundled = {s.id: s for s in load_existing_stores(public_dir)}
    assert bundled[store_id].latitude == 34.815555
    assert bundled[store_id].longitude == 126.395555

    detail_after = history.get_store_detail(store_id)
    assert detail_after is not None
    assert detail_after["store"]["geocodeStage"] == "manual"
    assert detail_after["store"]["geocodeMatchedQuery"] == "현장 좌표 확인"


def test_notify_test_unconfigured_and_failure_responses(tmp_path: Path):
    """알림 미설정(NoOpNotifier) 시 400, 전송 실패 시 502 응답을 검증한다."""
    public_dir = tmp_path / "public"
    public_dir.mkdir(parents=True, exist_ok=True)
    log_dir = tmp_path / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    history = HistoryStore(tmp_path / "history" / "edumap_history.db")
    auth = AdminAuthenticator(
        AdminAuthConfig(username="admin", password="test-password", cookie_secure=False)
    )

    # 1. NoOpNotifier -> 400
    server1 = AdminHTTPServer(
        server_address=("127.0.0.1", 0),
        history_store=history,
        sync_state=SyncState(public_dir, history_store=history),
        build_meta={"appName": "jeonnam-edumap-server", "version": "v2.0.0"},
        authenticator=auth,
        log_dir=log_dir,
        notifier=NoOpNotifier(),
    )
    t1 = threading.Thread(target=server1.serve_forever, daemon=True)
    t1.start()
    base1 = f"http://127.0.0.1:{server1.server_address[1]}"
    http1, csrf1 = _login_session(base1)
    try:
        ov1 = http1.get(f"{base1}/api/overview", timeout=5).json()
        assert ov1["canTestNotify"] is False
        r1 = http1.post(f"{base1}/api/notify/test", headers={"X-CSRF-Token": csrf1}, timeout=5)
        assert r1.status_code == 400
    finally:
        http1.close()
        server1.shutdown()
        server1.server_close()
        t1.join(timeout=5)

    # 2. 실패하는 Notifier -> 502
    server2 = AdminHTTPServer(
        server_address=("127.0.0.1", 0),
        history_store=history,
        sync_state=SyncState(public_dir, history_store=history),
        build_meta={"appName": "jeonnam-edumap-server", "version": "v2.0.0"},
        authenticator=auth,
        log_dir=log_dir,
        notifier=_RecordingNotifier(should_succeed=False),
        notify_test_cooldown_seconds=0.0,
    )
    t2 = threading.Thread(target=server2.serve_forever, daemon=True)
    t2.start()
    base2 = f"http://127.0.0.1:{server2.server_address[1]}"
    http2, csrf2 = _login_session(base2)
    try:
        r2 = http2.post(f"{base2}/api/notify/test", headers={"X-CSRF-Token": csrf2}, timeout=5)
        assert r2.status_code == 502
    finally:
        http2.close()
        server2.shutdown()
        server2.server_close()
        t2.join(timeout=5)


def test_geocode_failures_exclude_online_url_filter_and_csv(tmp_path: Path):
    """지오코딩 실패 목록 및 CSV 내보내기에서 exclude_online_url=1 필터 동작을 검증한다."""
    public_dir = tmp_path / "public"
    public_dir.mkdir(parents=True, exist_ok=True)
    log_dir = tmp_path / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    history = HistoryStore(tmp_path / "history" / "edumap_history.db")

    t0 = datetime(2026, 12, 6, 10, 0, tzinfo=KST)
    s_offline = NormalizedStore(
        id="st_off",
        source_seq_no=1,
        name="목포오프라인실패",
        category="EDUCATION",
        raw_category="서점",
        sigungu="목포시",
        address="전라남도 목포시 없는길 1",
    )
    s_online = NormalizedStore(
        id="st_on",
        source_seq_no=2,
        name="온라인몰",
        category="EDUCATION",
        raw_category="쇼핑몰",
        sigungu="전남 외",
        address="https://shop.example.com",
    )
    run_id = history.start_run(mode="initial", trigger_source="scheduler", started_at=t0)
    history.complete_run(
        run_id,
        changed=True,
        version="v-online-test",
        total_count=2,
        added_count=2,
        updated_count=0,
        removed_count=0,
        geocoded_count=0,
        ungeocoded_count=2,
        elapsed_seconds=1.0,
        geocode_stats=GeocodeStats(
            total=2,
            cache_hits=0,
            api_calls=1,
            succeeded=0,
            failed=2,
            failures=(
                GeocodeFailureRecord(
                    store_id="st_off",
                    source_seq_no=1,
                    sigungu="목포시",
                    name="목포오프라인실패",
                    category="EDUCATION",
                    address=s_offline.address,
                    reason_code=FAIL_REASON_NO_RESULT,
                    reason_detail="결과 없음",
                ),
                GeocodeFailureRecord(
                    store_id="st_on",
                    source_seq_no=2,
                    sigungu="전남 외",
                    name="온라인몰",
                    category="EDUCATION",
                    address=s_online.address,
                    reason_code=FAIL_REASON_ONLINE_URL,
                    reason_detail="온라인 URL",
                ),
            ),
            store_results={
                "st_off": GeocodeResult(None, None, stage="failed", fail_reason_code=FAIL_REASON_NO_RESULT),
                "st_on": GeocodeResult(None, None, stage="online_url", fail_reason_code=FAIL_REASON_ONLINE_URL),
            },
        ),
        merged_stores=[s_offline, s_online],
        added_ids={"st_off", "st_on"},
        updated_ids=set(),
        removed_stores=[],
        finished_at=t0 + timedelta(seconds=1),
    )

    auth = AdminAuthenticator(
        AdminAuthConfig(username="admin", password="test-password", cookie_secure=False)
    )
    server = AdminHTTPServer(
        server_address=("127.0.0.1", 0),
        history_store=history,
        sync_state=SyncState(public_dir, history_store=history),
        build_meta={"appName": "jeonnam-edumap-server", "version": "v2.0.0"},
        authenticator=auth,
        log_dir=log_dir,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    http, _csrf = _login_session(base)
    try:
        all_fails = http.get(f"{base}/api/geocode-failures", timeout=5).json()
        assert all_fails["total"] == 2

        ex_fails = http.get(f"{base}/api/geocode-failures?exclude_online_url=1", timeout=5).json()
        assert ex_fails["total"] == 1
        assert ex_fails["items"][0]["storeId"] == "st_off"

        csv_ex = http.get(f"{base}/api/geocode-failures/export.csv?exclude_online_url=1", timeout=5)
        assert csv_ex.status_code == 200
        csv_body = csv_ex.content.decode("utf-8-sig")
        assert "목포오프라인실패" in csv_body
        assert "온라인몰" not in csv_body
    finally:
        http.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_runs_status_filter_timeline_diff_fields_and_batch_geocode_retry(tmp_path: Path):
    public_dir = tmp_path / "public"
    public_dir.mkdir(parents=True, exist_ok=True)
    log_dir = tmp_path / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    history = HistoryStore(tmp_path / "history" / "edumap_history.db")
    _seed_stores(history)

    # 실패 회차 1건 추가
    t1 = datetime(2026, 12, 7, 9, 0, tzinfo=KST)
    fail_run_id = history.start_run(mode="refresh", trigger_source="admin", started_at=t1)
    history.fail_run(
        fail_run_id,
        error_type="RuntimeError",
        error_message="테스트 수집 오류",
        elapsed_seconds=1.5,
        finished_at=t1 + timedelta(seconds=2),
    )

    # st02만 주소 매칭 성공, st04(미존재)는 대상 없음, st01은 매칭 실패 시나리오
    geo_responses = {
        "전라남도 목포시 알수없는길": (34.81182, 126.39217),
    }

    def _geocoder_factory() -> StoreGeocoder:
        return StoreGeocoder(
            client=_StubGeoClient(geo_responses),
            cache=GeocodeCache(tmp_path / "cache" / "geocode_cache.db"),
            request_delay_seconds=0.0,
        )

    auth = AdminAuthenticator(
        AdminAuthConfig(username="admin", password="test-password", cookie_secure=False)
    )
    server = AdminHTTPServer(
        server_address=("127.0.0.1", 0),
        history_store=history,
        sync_state=SyncState(public_dir, history_store=history),
        build_meta={"appName": "jeonnam-edumap-server", "version": "v2.0.0"},
        authenticator=auth,
        log_dir=log_dir,
        public_dir=public_dir,
        geocoder_factory=_geocoder_factory,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    http, csrf = _login_session(base)
    headers = {"X-CSRF-Token": csrf}

    try:
        # 1. 수집 이력 상태 필터 검증
        success_runs = http.get(f"{base}/api/runs?status=success", timeout=5).json()
        assert success_runs["total"] == 1
        assert success_runs["items"][0]["status"] == "success"

        failed_runs = http.get(f"{base}/api/runs?status=failed", timeout=5).json()
        assert failed_runs["total"] == 1
        assert failed_runs["items"][0]["status"] == "failed"

        no_change_runs = http.get(f"{base}/api/runs?status=no_change", timeout=5).json()
        assert no_change_runs["total"] == 0

        # 2. 상세 타임라인 Diff용 확장 필드 포함 검증
        detail = http.get(f"{base}/api/stores/st01", timeout=5).json()
        assert len(detail["timeline"]) == 1
        t_item = detail["timeline"][0]
        assert "sigungu" in t_item
        assert "phone" in t_item
        assert "latitude" in t_item
        assert "longitude" in t_item
        assert t_item["sigungu"] == "여수시"

        # 3. 일괄 지오코딩 재시도 유효성 및 부분 성공·실패 분리 리포트 검증
        empty_resp = http.post(
            f"{base}/api/stores/geocode-retry-batch",
            headers=headers,
            json={"storeIds": []},
            timeout=5,
        )
        assert empty_resp.status_code == 400

        too_many_resp = http.post(
            f"{base}/api/stores/geocode-retry-batch",
            headers=headers,
            json={"storeIds": [f"s{i}" for i in range(51)]},
            timeout=5,
        )
        assert too_many_resp.status_code == 400

        batch_resp = http.post(
            f"{base}/api/stores/geocode-retry-batch",
            headers=headers,
            json={"storeIds": ["st02", "st_missing", "st02"]},
            timeout=10,
        )
        assert batch_resp.status_code == 200
        batch = batch_resp.json()
        assert batch["total"] == 2  # 중복 st02 제거
        assert batch["succeeded"] == 1
        assert batch["failed"] == 1
        assert batch["bundleRebuilt"] is True
        by_id = {x["storeId"]: x for x in batch["items"]}
        assert by_id["st02"]["ok"] is True
        assert by_id["st_missing"]["ok"] is False
        assert by_id["st_missing"]["reasonCode"] == "store_not_found"

        # 반영된 좌표가 최신 번들에도 포함되었는지 확인
        bundle_stores = {s.id: s for s in load_existing_stores(public_dir)}
        assert bundle_stores["st02"].latitude == 34.81182
        assert bundle_stores["st02"].longitude == 126.39217

        # 4. 수동 좌표 고정 매장은 일괄 재시도에서 덮어쓰기 보호(manual_locked) 검증
        set_manual = http.post(
            f"{base}/api/stores/st02/manual-coords",
            headers=headers,
            json={"latitude": 34.820001, "longitude": 126.400001, "memo": "수동 고정"},
            timeout=5,
        )
        assert set_manual.status_code == 200
        protected_resp = http.post(
            f"{base}/api/stores/geocode-retry-batch",
            headers=headers,
            json={"storeIds": ["st02"]},
            timeout=10,
        )
        assert protected_resp.status_code == 200
        protected_data = protected_resp.json()
        assert protected_data["succeeded"] == 0
        assert protected_data["failed"] == 1
        assert protected_data["apiCalls"] == 0
        assert protected_data["items"][0]["reasonCode"] == "manual_locked"
        detail_after = http.get(f"{base}/api/stores/st02", timeout=5).json()
        assert detail_after["store"]["isManualCoordinate"] is True
        assert detail_after["store"]["latitude"] == 34.820001
        assert detail_after["store"]["longitude"] == 126.400001

        # 5. 삭제된 매장(deleted)은 일괄 재시도에서 제외(store_deleted) 검증
        t2 = datetime(2026, 12, 8, 9, 0, tzinfo=KST)
        del_run_id = history.start_run(mode="refresh", trigger_source="scheduler", started_at=t2)
        s_remain = history.get_normalized_store("st01")
        s_deleted = history.get_normalized_store("st03")
        history.complete_run(
            del_run_id,
            changed=True,
            version="20261208-090000-1",
            total_count=1,
            added_count=0,
            updated_count=0,
            removed_count=1,
            geocoded_count=1,
            ungeocoded_count=0,
            elapsed_seconds=1.0,
            geocode_stats=GeocodeStats(total=1, cache_hits=1, api_calls=0, succeeded=1, failed=0),
            merged_stores=[s_remain],
            added_ids=set(),
            updated_ids=set(),
            removed_stores=[s_deleted],
            finished_at=t2 + timedelta(seconds=1),
        )
        deleted_resp = http.post(
            f"{base}/api/stores/geocode-retry-batch",
            headers=headers,
            json={"storeIds": ["st03"]},
            timeout=10,
        )
        assert deleted_resp.status_code == 200
        deleted_data = deleted_resp.json()
        assert deleted_data["succeeded"] == 0
        assert deleted_data["failed"] == 1
        assert deleted_data["apiCalls"] == 0
        assert deleted_data["items"][0]["reasonCode"] == "store_deleted"
    finally:
        http.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_batch_geocode_retry_releases_lock_when_factory_raises(tmp_path: Path):
    """#1: geocoder_factory() 예외 시에도 .sync.lock 및 adminTaskInProgress가 영구 누수되지 않고 502를 반환한다."""
    from pipeline.geocoder import GeocoderAuthError
    from pipeline.scheduler import SyncProcessLock

    public_dir = tmp_path / "public"
    public_dir.mkdir(parents=True, exist_ok=True)
    log_dir = tmp_path / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    history = HistoryStore(tmp_path / "history" / "edumap_history.db")
    _seed_stores(history)

    def _failing_factory() -> StoreGeocoder:
        raise GeocoderAuthError("KAKAO_REST_API_KEY가 설정되지 않았습니다.")

    auth = AdminAuthenticator(
        AdminAuthConfig(username="admin", password="test-password", cookie_secure=False)
    )
    server = AdminHTTPServer(
        server_address=("127.0.0.1", 0),
        history_store=history,
        sync_state=SyncState(public_dir, history_store=history),
        build_meta={"appName": "jeonnam-edumap-server", "version": "v2.0.0"},
        authenticator=auth,
        log_dir=log_dir,
        public_dir=public_dir,
        geocoder_factory=_failing_factory,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    http, csrf = _login_session(base)
    headers = {"X-CSRF-Token": csrf}
    try:
        # 일괄 재시도에서 팩토리 예외 발생 -> 502 응답 및 락/카운터 해제
        r_batch = http.post(
            f"{base}/api/stores/geocode-retry-batch",
            headers=headers,
            json={"storeIds": ["st02"]},
            timeout=5,
        )
        assert r_batch.status_code == 502
        assert r_batch.json()["error"] == "geocoder_auth_error"
        assert server.has_active_admin_bundle_op() is False
        assert SyncProcessLock.is_locked(server.sync_lock_path) is False

        # 단건 재시도에서도 500 대신 502 geocoder_auth_error 반환
        r_single = http.post(
            f"{base}/api/stores/st02/geocode-retry",
            headers=headers,
            json={"apply": True},
            timeout=5,
        )
        assert r_single.status_code == 502
        assert r_single.json()["error"] == "geocoder_auth_error"
    finally:
        http.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_deleted_store_skip_rebuild_max_seq_no_and_clear_manual_reopens_failure(tmp_path: Path):
    """#2, #3, #7, #8: 삭제 매장 번들 재빌드 생략, maxSeqNo 유지, 수동 좌표 해제 시 실패 목록/대문자 코드 역동기화 검증."""
    from pipeline.builder import build_atomic_bundle

    public_dir = tmp_path / "public"
    public_dir.mkdir(parents=True, exist_ok=True)
    log_dir = tmp_path / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    history = HistoryStore(tmp_path / "history" / "edumap_history.db")
    _seed_stores(history)
    # 초기 번들에 큰 source_total_count(11250)를 반영해 maxSeqNo=11250 설정
    active_initial = history.list_active_normalized_stores()
    build_atomic_bundle(active_initial, public_dir, source_total_count=11250)
    assert load_existing_manifest(public_dir)["maxSeqNo"] == 11250

    # st03을 삭제 처리
    t2 = datetime(2026, 12, 8, 9, 0, tzinfo=KST)
    del_run_id = history.start_run(mode="refresh", trigger_source="scheduler", started_at=t2)
    s1 = history.get_normalized_store("st01")
    s2 = history.get_normalized_store("st02")
    s3 = history.get_normalized_store("st03")
    history.complete_run(
        del_run_id,
        changed=True,
        version="20261208-090000-11250",
        total_count=2,
        added_count=0,
        updated_count=0,
        removed_count=1,
        geocoded_count=1,
        ungeocoded_count=1,
        elapsed_seconds=1.0,
        geocode_stats=GeocodeStats(
            total=2,
            cache_hits=1,
            api_calls=0,
            succeeded=1,
            failed=1,
            failures=(
                GeocodeFailureRecord(
                    store_id="st02",
                    source_seq_no=2,
                    sigungu="목포시",
                    name="목포미확인",
                    category="EDUCATION",
                    address=s2.address,
                    reason_code=FAIL_REASON_NO_RESULT,
                    reason_detail="결과 없음",
                ),
            ),
            store_results={
                "st01": GeocodeResult(s1.latitude, s1.longitude, stage="stage1_official"),
                "st02": GeocodeResult(None, None, stage="failed", fail_reason_code=FAIL_REASON_NO_RESULT),
            },
        ),
        merged_stores=[s1, s2],
        added_ids=set(),
        updated_ids=set(),
        removed_stores=[s3],
        finished_at=t2 + timedelta(seconds=1),
    )

    def _geocoder_factory() -> StoreGeocoder:
        return StoreGeocoder(
            client=_StubGeoClient({}),
            cache=GeocodeCache(tmp_path / "cache" / "geocode_cache.db", preload=False),
            request_delay_seconds=0.0,
        )

    auth = AdminAuthenticator(
        AdminAuthConfig(username="admin", password="test-password", cookie_secure=False)
    )
    server = AdminHTTPServer(
        server_address=("127.0.0.1", 0),
        history_store=history,
        sync_state=SyncState(public_dir, history_store=history),
        build_meta={"appName": "jeonnam-edumap-server", "version": "v2.0.0"},
        authenticator=auth,
        log_dir=log_dir,
        public_dir=public_dir,
        geocoder_factory=_geocoder_factory,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    http, csrf = _login_session(base)
    headers = {"X-CSRF-Token": csrf}
    try:
        # 1. 삭제 매장(st03) 수동 좌표 등록/해제 시 번들 재빌드 생략
        del_set = http.post(
            f"{base}/api/stores/st03/manual-coords",
            headers=headers,
            json={"latitude": 34.95, "longitude": 127.48, "memo": "삭제 매장 테스트"},
            timeout=5,
        )
        assert del_set.status_code == 200
        assert del_set.json()["bundleRebuilt"] is False
        assert "앱 배포 제외" in del_set.json()["message"]

        del_clear = http.post(
            f"{base}/api/stores/st03/manual-coords/delete",
            headers=headers,
            timeout=5,
        )
        assert del_clear.status_code == 200
        assert del_clear.json()["bundleRebuilt"] is False
        assert "앱 배포 제외" in del_clear.json()["message"]

        # 2. 활성 매장(st02) 수동 좌표 지정 -> 번들 재빌드 시 maxSeqNo=11250 유지 및 실패 목록 0건
        act_set = http.post(
            f"{base}/api/stores/st02/manual-coords",
            headers=headers,
            json={"latitude": 34.81, "longitude": 126.39, "memo": "활성 지정"},
            timeout=5,
        )
        assert act_set.status_code == 200
        assert act_set.json()["bundleRebuilt"] is True
        assert load_existing_manifest(public_dir)["maxSeqNo"] == 11250
        assert http.get(f"{base}/api/geocode-failures", timeout=5).json()["total"] == 0

        # 3. 활성 매장(st02) 수동 좌표 해제 -> 대문자 NO_RESULT 코드 & 최신 회차 실패 목록 역동기화
        act_clear = http.post(
            f"{base}/api/stores/st02/manual-coords/delete",
            headers=headers,
            timeout=5,
        )
        assert act_clear.status_code == 200
        assert act_clear.json()["bundleRebuilt"] is True
        cleared_store = act_clear.json()["detail"]["store"]
        assert cleared_store["geocodeFailReasonCode"] == FAIL_REASON_NO_RESULT
        assert cleared_store["geocodeFailReasonLabel"] == "주소·키워드 검색 결과 없음"

        fails_after = http.get(f"{base}/api/geocode-failures", timeout=5).json()
        assert fails_after["total"] == 1
        assert fails_after["items"][0]["storeId"] == "st02"
        assert fails_after["items"][0]["reasonCode"] == FAIL_REASON_NO_RESULT
        assert fails_after["run"]["geocodeFailedCount"] == 1
    finally:
        http.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_log_level_filter_preserves_multiline_traceback(tmp_path: Path):
    """ERROR/WARN+ 필터 적용 시 멀티라인 Traceback 스택 프레임과 예외 본문이 누락되지 않아야 한다."""
    public_dir = tmp_path / "public"
    public_dir.mkdir(parents=True, exist_ok=True)
    log_dir = tmp_path / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    (log_dir / "jeonnam-edumap-server.log").write_text(
        "2026-12-21 10:00:00 [INFO] pipeline.server: 서버 시작\n"
        "2026-12-21 10:00:01 [ERROR] pipeline.scheduler: 수집 실패\n"
        "Traceback (most recent call last):\n"
        '  File "pipeline/scheduler.py", line 640, in _execute_sync_locked\n'
        "    raw_records = fetcher.fetch_full_with_categories()\n"
        "RuntimeError: 교육청 응답 타임아웃\n"
        "2026-12-21 10:00:02 [INFO] pipeline.server: 복구 대기\n"
        "2026-12-21 10:00:03 [WARNING] pipeline.geocoder: 재시도 예정\n",
        encoding="utf-8",
    )

    history = HistoryStore(tmp_path / "history" / "edumap_history.db")
    sync_state = SyncState(public_dir, history_store=history)
    auth = AdminAuthenticator(
        AdminAuthConfig(username="admin", password="test-password", cookie_secure=False)
    )
    server = AdminHTTPServer(
        server_address=("127.0.0.1", 0),
        history_store=history,
        sync_state=sync_state,
        build_meta={"appName": "jeonnam-edumap-server", "version": "v2.0.0"},
        authenticator=auth,
        log_dir=log_dir,
        public_dir=public_dir,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    http, _csrf = _login_session(base)

    try:
        err_res = http.get(
            f"{base}/api/logs/content?file=jeonnam-edumap-server.log&level=error",
            timeout=5,
        ).json()
        assert err_res["matchedLines"] == 5
        assert err_res["lines"] == [
            "2026-12-21 10:00:01 [ERROR] pipeline.scheduler: 수집 실패",
            "Traceback (most recent call last):",
            '  File "pipeline/scheduler.py", line 640, in _execute_sync_locked',
            "    raw_records = fetcher.fetch_full_with_categories()",
            "RuntimeError: 교육청 응답 타임아웃",
        ]

        warn_res = http.get(
            f"{base}/api/logs/content?file=jeonnam-edumap-server.log&level=warn",
            timeout=5,
        ).json()
        assert warn_res["matchedLines"] == 6
        assert any("RuntimeError: 교육청 응답 타임아웃" in line for line in warn_res["lines"])
        assert any("[WARNING]" in line for line in warn_res["lines"])
        assert not any("[INFO]" in line for line in warn_res["lines"])
    finally:
        http.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


