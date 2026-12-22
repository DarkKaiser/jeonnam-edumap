"""admin_server.py 통합 테스트."""

from __future__ import annotations

import threading
import time
from datetime import datetime
from pathlib import Path

import requests

from pipeline.admin_auth import AdminAuthConfig, AdminAuthenticator
from pipeline.admin_server import AdminHTTPServer
from pipeline.builder import KST
from pipeline.geocoder import (
    FAIL_REASON_NO_RESULT,
    GeocodeFailureRecord,
    GeocodeResult,
    GeocodeStats,
)
from pipeline.history_store import HistoryStore
from pipeline.normalizer import NormalizedStore
from pipeline.scheduler import BackgroundSyncScheduler, SyncRunOutcome, SyncState


def _seed_history(history: HistoryStore) -> int:
    s1 = NormalizedStore(
        id="st01",
        source_seq_no=1,
        name="여수중앙서점",
        category="EDUCATION",
        raw_category="서점",
        sigungu="여수시",
        address="전남광주통합특별시 여수시 중앙로 1",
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
        address="전남광주통합특별시 목포시 알수없는길",
        latitude=None,
        longitude=None,
    )
    stats = GeocodeStats(
        total=2,
        cache_hits=0,
        api_calls=4,
        succeeded=1,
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
                attempted_queries=("stage1_official:전남광주통합특별시 목포시 알수없는길",),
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
                attempted_queries=("stage1_official:전남광주통합특별시 목포시 알수없는길",),
            ),
        },
    )
    run_id = history.start_run(mode="initial", trigger_source="scheduler", started_at=datetime(2026, 12, 6, 9, 0, tzinfo=KST))
    history.complete_run(
        run_id,
        changed=True,
        version="20261206-090000-2",
        total_count=2,
        added_count=2,
        updated_count=0,
        removed_count=0,
        geocoded_count=1,
        ungeocoded_count=1,
        elapsed_seconds=4.5,
        geocode_stats=stats,
        merged_stores=[s1, s2],
        added_ids={"st01", "st02"},
        updated_ids=set(),
        removed_stores=[],
        finished_at=datetime(2026, 12, 6, 9, 0, 5, tzinfo=KST),
    )
    return run_id


def test_admin_server_auth_dashboard_apis_logs_and_trigger(tmp_path: Path):
    public_dir = tmp_path / "public"
    log_dir = tmp_path / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    (log_dir / "jeonnam-edumap-server.log").write_text(
        "2026-12-06 09:00:00 [INFO] pipeline.server: 서버 시작\n"
        "2026-12-06 09:00:05 [ERROR] pipeline.scheduler: 테스트 에러\n",
        encoding="utf-8",
    )
    (log_dir / "jeonnam-edumap-server.error.log").write_text(
        "2026-12-06 09:00:05 [ERROR] pipeline.scheduler: 테스트 에러\n",
        encoding="utf-8",
    )
    (log_dir / "jeonnam-edumap-server.env").write_text("SECRET=1", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("do-not-expose", encoding="utf-8")

    history = HistoryStore(tmp_path / "history" / "edumap_history.db")
    run_id = _seed_history(history)

    sync_state = SyncState(public_dir)
    sync_started = threading.Event()
    release_sync = threading.Event()

    def _fake_sync(trigger_source: str = "admin") -> SyncRunOutcome:
        sync_started.set()
        release_sync.wait(timeout=3.0)
        return SyncRunOutcome(
            mode="full",
            changed=False,
            added_count=0,
            total_count=2,
            geocoded_count=1,
            ungeocoded_count=1,
            version="20261206-090000-2",
            elapsed_seconds=0.1,
            geocode_stats=GeocodeStats(total=2, cache_hits=2, api_calls=0, succeeded=1, failed=1),
        )

    scheduler = BackgroundSyncScheduler(
        sync_fn=_fake_sync,
        state=sync_state,
        public_dir=public_dir,
    )
    authenticator = AdminAuthenticator(
        AdminAuthConfig(
            username="admin",
            password="test-password",
            max_failed_attempts=5,
            lockout_seconds=60,
        )
    )

    server = AdminHTTPServer(
        server_address=("127.0.0.1", 0),
        history_store=history,
        sync_state=sync_state,
        build_meta={"appName": "jeonnam-edumap-server", "version": "v1.2.0", "gitCommit": "abc", "buildNumber": "12"},
        authenticator=authenticator,
        log_dir=log_dir,
        scheduler=scheduler,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    base = f"http://127.0.0.1:{port}"
    http = requests.Session()
    http.trust_env = False
    try:
        # 1. 미인증 접근 차단
        r_root = http.get(f"{base}/", allow_redirects=False, timeout=5)
        assert r_root.status_code == 302
        assert r_root.headers["Location"] == "/login"
        assert http.get(f"{base}/api/overview", timeout=5).status_code == 401
        assert http.get(f"{base}/login", timeout=5).status_code == 200
        r_css = http.get(f"{base}/static/styles.css", timeout=5)
        assert r_css.status_code == 200
        assert r_css.headers.get("Cache-Control") == "no-cache"
        css_etag = r_css.headers.get("ETag")
        assert css_etag
        r_css_304 = http.get(
            f"{base}/static/styles.css",
            headers={"If-None-Match": css_etag},
            timeout=5,
        )
        assert r_css_304.status_code == 304
        assert r_css_304.content == b""
        assert r_css_304.headers.get("ETag") == css_etag
        r_logo = http.get(f"{base}/static/logo.svg", timeout=5)
        assert r_logo.status_code == 200
        assert "image/svg+xml" in r_logo.headers["Content-Type"]
        assert r_logo.headers.get("ETag")
        r_fav = http.get(f"{base}/favicon.ico", timeout=5)
        assert r_fav.status_code == 200
        assert "image/svg+xml" in r_fav.headers["Content-Type"]
        assert r_fav.headers.get("ETag")

        # 2. 로그인 Content-Type 검증(415) 및 실패 -> 성공
        r_ct = http.post(
            f"{base}/api/auth/login",
            data='{"username":"admin","password":"wrong"}',
            headers={"Content-Type": "text/plain"},
            timeout=5,
        )
        assert r_ct.status_code == 415

        r_bad = http.post(f"{base}/api/auth/login", json={"username": "admin", "password": "wrong"}, timeout=5)
        assert r_bad.status_code == 401

        r_ok = http.post(f"{base}/api/auth/login", json={"username": "admin", "password": "test-password"}, timeout=5)
        assert r_ok.status_code == 200
        csrf = r_ok.json()["csrfToken"]
        assert "HttpOnly" in r_ok.headers["Set-Cookie"]
        assert "SameSite=Strict" in r_ok.headers["Set-Cookie"]

        # 3. 대시보드 HTML 및 핵심 API 검증
        r_dash = http.get(f"{base}/", timeout=5)
        assert r_dash.status_code == 200
        assert "<script>" not in r_dash.text
        assert 'id="auto-refresh-menu"' in r_dash.text
        assert 'data-auto-refresh-sec="60"' in r_dash.text
        assert 'data-auto-refresh-sec="300"' in r_dash.text
        assert 'id="settings-menu"' in r_dash.text
        assert 'id="settings-server-status"' in r_dash.text
        assert 'id="settings-server-version"' in r_dash.text
        assert 'id="shortcut-modal"' in r_dash.text

        css_text = r_css.text.lower()
        assert "#5f0080" not in css_text
        assert "#b975f5" not in css_text
        assert "#0d9488" in css_text

        ov = http.get(f"{base}/api/overview", timeout=5).json()
        assert ov["history"]["activeStoreCount"] == 2
        assert ov["canTriggerSync"] is True
        assert isinstance(ov["uptimeSeconds"], int)
        assert ov["uptimeSeconds"] >= 0

        runs = http.get(f"{base}/api/runs", timeout=5).json()
        assert runs["total"] == 1
        assert runs["items"][0]["id"] == run_id

        changes = http.get(f"{base}/api/runs/{run_id}/changes?change_type=added", timeout=5).json()
        assert changes["total"] == 2

        stores = http.get(f"{base}/api/stores?q=여수중앙", timeout=5).json()
        assert stores["total"] == 1
        assert stores["items"][0]["id"] == "st01"

        detail = http.get(f"{base}/api/stores/st02", timeout=5).json()
        assert detail["store"]["name"] == "목포미확인학원"
        assert detail["latestGeocodeFailure"]["reasonCode"] == FAIL_REASON_NO_RESULT

        fails = http.get(f"{base}/api/geocode-failures", timeout=5).json()
        assert fails["total"] == 1
        assert fails["items"][0]["storeId"] == "st02"

        csv_resp = http.get(f"{base}/api/geocode-failures/export.csv", timeout=5)
        assert csv_resp.status_code == 200
        assert csv_resp.headers.get("Transfer-Encoding", "").lower() == "chunked"
        assert "목포미확인학원" in csv_resp.content.decode("utf-8-sig")

        # 4. 서버 로그 뷰어 (jeonnam-edumap-server.log가 1번째, error.log가 2번째) + 경로 순회/비로그(.env) 차단 + 초대형 run_id 방어
        logs_list = http.get(f"{base}/api/logs", timeout=5).json()
        assert "logDir" not in logs_list
        log_names = [f["name"] for f in logs_list["files"]]
        assert log_names == [
            "jeonnam-edumap-server.log",
            "jeonnam-edumap-server.error.log",
        ]

        log_content = http.get(f"{base}/api/logs/content?file=jeonnam-edumap-server.log&q=ERROR", timeout=5).json()
        assert log_content["matchedLines"] == 1
        assert "테스트 에러" in log_content["lines"][0]

        assert http.get(f"{base}/api/logs/content?file=../secret.txt", timeout=5).status_code == 404
        assert http.get(f"{base}/api/logs/content?file=jeonnam-edumap-server.env", timeout=5).status_code == 404
        assert http.get(f"{base}/api/logs/download?file=jeonnam-edumap-server.log", timeout=5).status_code == 200
        assert http.get(f"{base}/api/runs/999999999999999999999/changes", timeout=5).status_code == 404

        # 5. 수동 즉시 수집 실행 (CSRF 검사 + 중복 실행 409)
        assert http.post(f"{base}/api/sync/trigger", timeout=5).status_code == 403
        r_trig1 = http.post(f"{base}/api/sync/trigger", headers={"X-CSRF-Token": csrf}, timeout=5)
        assert r_trig1.status_code == 202
        assert sync_started.wait(timeout=2.0)

        r_trig2 = http.post(f"{base}/api/sync/trigger", headers={"X-CSRF-Token": csrf}, timeout=5)
        assert r_trig2.status_code == 409
        release_sync.set()
        time.sleep(0.05)

        # 6. 직전 회차가 실패이고 SyncState가 idle/ready일 때 serverStatus가 error로 일관 표시되는지 확인
        failed_run_id = history.start_run(mode="full", trigger_source="scheduler")
        history.fail_run(
            failed_run_id,
            error_type="JgeFetchError",
            error_message="네트워크 오류",
            elapsed_seconds=1.2,
        )
        ov_after_fail = http.get(f"{base}/api/overview", timeout=5).json()
        assert ov_after_fail["serverStatus"] == "error"

        # 7. 로그아웃 후 재접근 차단
        r_logout = http.post(f"{base}/api/auth/logout", headers={"X-CSRF-Token": csrf}, timeout=5)
        assert r_logout.status_code == 200
        assert http.get(f"{base}/api/overview", timeout=5).status_code == 401
    finally:
        release_sync.set()
        http.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_admin_server_read_log_reverse_tail_for_large_and_small_files(tmp_path: Path):
    """키워드 없는 대용량 로그는 역방향 tail로 빠른 조회하고, 작은 파일은 전체 줄 수를 정확히 반환한다."""
    log_dir = tmp_path / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    # 1. 작은 로그 파일 (64KB 미만) -> 전체 스캔과 동일하게 정확한 totalLines 반환
    small_lines = [f"2026-12-06 10:00:{i:02d} [INFO] 소형로그-{i}" for i in range(15)]
    (log_dir / "small.log").write_text("\n".join(small_lines) + "\n", encoding="utf-8")

    # 2. 대용량 로그 파일 (> 128KB, 한글 멀티바이트 포함) -> 역방향 청크 tail 읽기
    large_lines = [
        f"2026-12-06 11:00:00 [INFO] 대용량로그라인-{i:04d}-전남학생교육수당데이터서버{'가' * 40}"
        for i in range(1500)
    ]
    (log_dir / "large.log").write_text("\n".join(large_lines) + "\n", encoding="utf-8")

    history = HistoryStore(tmp_path / "history" / "edumap_history.db")
    sync_state = SyncState(tmp_path / "public")
    authenticator = AdminAuthenticator(AdminAuthConfig(username="admin", password="pw"))
    server = AdminHTTPServer(
        server_address=("127.0.0.1", 0),
        history_store=history,
        sync_state=sync_state,
        build_meta={"appName": "jeonnam-edumap-server", "version": "v1.0.0"},
        authenticator=authenticator,
        log_dir=log_dir,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    base = f"http://127.0.0.1:{port}"
    http = requests.Session()
    http.trust_env = False
    try:
        assert http.post(f"{base}/api/auth/login", json={"username": "admin", "password": "pw"}, timeout=5).status_code == 200

        small_resp = http.get(f"{base}/api/logs/content?file=small.log&lines=10", timeout=5).json()
        assert small_resp["tailScannedOnly"] is False
        assert small_resp["totalLines"] == 15
        assert small_resp["matchedLines"] == 15
        assert small_resp["returnedLines"] == 10
        assert small_resp["lines"] == small_lines[-10:]

        large_resp = http.get(f"{base}/api/logs/content?file=large.log&lines=25", timeout=5).json()
        assert large_resp["tailScannedOnly"] is True
        assert large_resp["totalLines"] is None
        assert large_resp["matchedLines"] is None
        assert large_resp["returnedLines"] == 25
        assert large_resp["lines"] == large_lines[-25:]

        # 키워드 필터 지정 시에는 대용량 파일도 전체 검색 수행
        filtered = http.get(f"{base}/api/logs/content?file=large.log&lines=20&q=0003", timeout=5).json()
        assert filtered["tailScannedOnly"] is False
        assert filtered["totalLines"] == 1500
        assert filtered["matchedLines"] == 1
        assert "대용량로그라인-0003" in filtered["lines"][0]
    finally:
        http.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_a03_cli_lock_detection_and_a06_csp_static_js_and_405(tmp_path: Path):
    """A-03(외부 CLI 락 점유 시 running 표시 및 trigger 409) 및 A-06(CSP 헤더·분리 JS·405) 검증."""
    from pipeline.scheduler import SyncProcessLock

    public_dir = tmp_path / "public"
    log_dir = tmp_path / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    lock_path = tmp_path / ".sync.lock"

    history = HistoryStore(tmp_path / "history" / "edumap_history.db")
    sync_state = SyncState(public_dir)
    scheduler = BackgroundSyncScheduler(
        sync_fn=lambda: None,  # type: ignore[arg-type, return-value]
        state=sync_state,
        public_dir=public_dir,
    )
    authenticator = AdminAuthenticator(AdminAuthConfig(username="admin", password="pw"))
    server = AdminHTTPServer(
        server_address=("127.0.0.1", 0),
        history_store=history,
        sync_state=sync_state,
        build_meta={"appName": "jeonnam-edumap-server", "version": "v1.0.0"},
        authenticator=authenticator,
        log_dir=log_dir,
        scheduler=scheduler,
        sync_lock_path=lock_path,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    base = f"http://127.0.0.1:{port}"
    http = requests.Session()
    http.trust_env = False
    try:
        # A-06: CSP 헤더 및 분리된 외부 JS 정적 서빙 검증
        r_login_page = http.get(f"{base}/login", timeout=5)
        assert r_login_page.status_code == 200
        csp = r_login_page.headers.get("Content-Security-Policy", "")
        assert "script-src 'self'" in csp
        assert "frame-ancestors 'none'" in csp
        assert "<script>" not in r_login_page.text
        assert http.get(f"{base}/static/theme-init.js", timeout=5).status_code == 200
        assert http.get(f"{base}/static/login.js", timeout=5).status_code == 200

        # A-06: 미허용 HTTP 메서드 405 JSON
        r_put = http.put(f"{base}/api/overview", timeout=5)
        assert r_put.status_code == 405
        assert r_put.json()["error"] == "method_not_allowed"

        r_ok = http.post(f"{base}/api/auth/login", json={"username": "admin", "password": "pw"}, timeout=5)
        assert r_ok.status_code == 200
        csrf = r_ok.json()["csrfToken"]

        # A-03: 외부 CLI가 .sync.lock을 점유 중일 때 /api/overview -> running, /api/sync/trigger -> 409
        with SyncProcessLock(lock_path):
            ov = http.get(f"{base}/api/overview", timeout=5).json()
            assert ov["serverStatus"] == "running"
            assert ov["sync"]["syncInProgress"] is True

            trig = http.post(f"{base}/api/sync/trigger", headers={"X-CSRF-Token": csrf}, timeout=5)
            assert trig.status_code == 409
            assert trig.json()["error"] == "sync_already_running"
            assert "CLI" in trig.json()["message"]

        # D-1: 내부 스케줄러 실행 중에는 CLI가 아닌 내부 수집 실행 중 메시지로 409 반환
        assert scheduler._run_lock.acquire(blocking=False)
        try:
            trig_local = http.post(f"{base}/api/sync/trigger", headers={"X-CSRF-Token": csrf}, timeout=5)
            assert trig_local.status_code == 409
            assert trig_local.json()["error"] == "sync_already_running"
            assert "CLI" not in trig_local.json()["message"]
        finally:
            scheduler._run_lock.release()

        # E-5: HEAD 요청은 501이 아닌 405 Method Not Allowed + completed_only 파라미터 + UI noop 필터
        r_head = http.head(f"{base}/api/overview", timeout=5)
        assert r_head.status_code == 405
        assert r_head.headers.get("Allow") == "GET, POST"
        r_completed = http.get(f"{base}/api/runs?completed_only=1&page_size=30", timeout=5)
        assert r_completed.status_code == 200
        assert 'value="noop"' in http.get(f"{base}/", timeout=5).text

        # E-1: 로그 다운로드 시 open()에서 OSError가 발생해도 무응답이 아닌 404/500 JSON 반환
        (log_dir / "ephemeral.log").write_text("line1\n", encoding="utf-8")
        orig_open = Path.open

        def _failing_open(self_path: Path, *args, **kwargs):
            if self_path.name == "ephemeral.log":
                raise FileNotFoundError("rotated away")
            return orig_open(self_path, *args, **kwargs)

        Path.open = _failing_open  # type: ignore[method-assign]
        try:
            r_dl_err = http.get(f"{base}/api/logs/download?file=ephemeral.log", timeout=5)
            assert r_dl_err.status_code == 404
            assert r_dl_err.json()["error"] == "log_file_not_found"
        finally:
            Path.open = orig_open  # type: ignore[method-assign]

        # 에러 로그 판별 통일(_ERROR_LOG_FILENAME_RE): 이름에 'error'가 포함돼도 '.error.log' 패턴이 아니면 일반 로그
        (log_dir / "error_tracker.log").write_text("info line\n", encoding="utf-8")
        (log_dir / "jeonnam-edumap-server.error.log").write_text("err line\n", encoding="utf-8")
        r_logs_after = http.get(f"{base}/api/logs", timeout=5)
        assert r_logs_after.status_code == 200
        by_name = {f["name"]: f for f in r_logs_after.json()["files"]}
        assert by_name["error_tracker.log"]["isError"] is False
        assert by_name["jeonnam-edumap-server.error.log"]["isError"] is True
    finally:
        http.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_h1_h3_s3_stale_running_auto_recover_dirty_cookie_and_keepalive_headers(tmp_path: Path):
    """H-1(외부 CLI 비정상 종료 고아 running 자동 복구), H-3(타 서비스 비표준 쿠키 공존 시 정상 인증),
    S-3(로그 다운로드 Connection: close 및 POST 바디 드레인) 검증."""
    from datetime import datetime, timedelta
    from pipeline.admin_auth import SESSION_COOKIE_NAME
    from pipeline.builder import KST

    public_dir = tmp_path / "public"
    log_dir = tmp_path / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    (log_dir / "jeonnam-edumap-server.log").write_text("2026-12-07 10:00:00 [INFO] test\n", encoding="utf-8")
    lock_path = tmp_path / ".sync.lock"

    history = HistoryStore(tmp_path / "history" / "edumap_history.db")
    # 30초 전 외부 CLI가 시작 후 비정상 종료(락 미점유)한 고아 running 회차 시뮬레이션
    stale_run_id = history.start_run(
        mode="full",
        trigger_source="cli",
        started_at=datetime.now(KST) - timedelta(seconds=30),
    )

    sync_state = SyncState(public_dir, history_store=history)
    authenticator = AdminAuthenticator(AdminAuthConfig(username="admin", password="pw"))
    server = AdminHTTPServer(
        server_address=("127.0.0.1", 0),
        history_store=history,
        sync_state=sync_state,
        build_meta={"appName": "jeonnam-edumap-server", "version": "v1.0.0"},
        authenticator=authenticator,
        log_dir=log_dir,
        sync_lock_path=lock_path,
        max_workers=2,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    base = f"http://127.0.0.1:{port}"
    http = requests.Session()
    http.trust_env = False
    try:
        r_login = http.post(f"{base}/api/auth/login", json={"username": "admin", "password": "pw"}, timeout=5)
        assert r_login.status_code == 200
        csrf = r_login.json()["csrfToken"]
        session_token = http.cookies.get(SESSION_COOKIE_NAME)
        assert session_token

        # H-3: SimpleCookie.load()가 실패하는 비표준 타 서비스 쿠키가 함께 전달돼도 정상 인증
        dirty_cookie = f'weird[key]=a b; broken/cookie=1; {SESSION_COOKIE_NAME}={session_token}; trailing=ok'
        r_me = requests.get(
            f"{base}/api/auth/me",
            headers={"Cookie": dirty_cookie},
            timeout=5,
            proxies={"http": None, "https": None},
        )
        assert r_me.status_code == 200
        assert r_me.json()["authenticated"] is True

        # H-1: 락이 해제된 고아 running 회차는 /api/overview 조회 시 자동 failed 복구되어 영구 고착 해제
        ov = http.get(f"{base}/api/overview", timeout=5).json()
        assert ov["sync"]["syncInProgress"] is False
        assert ov["serverStatus"] == "error"
        reclaimed_run = history.get_run(stale_run_id)
        assert reclaimed_run is not None
        assert reclaimed_run["status"] == "failed"

        # S-3(1): 워커 점유율 50% 이상(max_workers=2 -> 1개만 활성여도 close_connection=True) 시 로그 다운로드에 Connection: close 포함
        r_dl = http.get(f"{base}/api/logs/download?file=jeonnam-edumap-server.log", timeout=5)
        assert r_dl.status_code == 200
        assert r_dl.headers.get("Connection", "").lower() == "close"

        # S-3(2): 바디를 동반한 POST /api/auth/logout도 안전하게 바디 소비 후 200 응답
        r_logout = http.post(
            f"{base}/api/auth/logout",
            headers={"X-CSRF-Token": csrf},
            json={"reason": "manual"},
            timeout=5,
        )
        assert r_logout.status_code == 200

        # L-3: 재로그인 성공 시 요청 쿠키에 남아 있던 기존 세션 토큰은 서버에서 즉시 폐기
        r_login1 = http.post(f"{base}/api/auth/login", json={"username": "admin", "password": "pw"}, timeout=5)
        assert r_login1.status_code == 200
        old_tok = http.cookies.get(SESSION_COOKIE_NAME)
        assert old_tok and authenticator.sessions.get_session(old_tok) is not None

        r_login2 = http.post(f"{base}/api/auth/login", json={"username": "admin", "password": "pw"}, timeout=5)
        assert r_login2.status_code == 200
        new_tok = http.cookies.get(SESSION_COOKIE_NAME)
        assert new_tok and new_tok != old_tok
        assert authenticator.sessions.get_session(old_tok) is None
        assert authenticator.sessions.get_session(new_tok) is not None
    finally:
        http.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_m8_read_log_tail_lines_enforces_max_scan_bytes_for_newline_free_file(tmp_path: Path):
    """M-8: 개행이 전혀 없는 대용량 로그 파일도 max_scan_bytes 상한 내에서 안전하게 tail을 반환한다."""
    from pipeline.admin_server import AdminRequestHandler

    huge_single_line = tmp_path / "no_newline.log"
    payload = b"A" * (256 * 1024) + b"TAIL_MARKER_END"
    huge_single_line.write_bytes(payload)

    with huge_single_line.open("rb") as fp:
        lines, total_lines, matched_lines, tail_only = AdminRequestHandler._read_log_tail_lines(
            fp,
            len(payload),
            max_lines=100,
            max_scan_bytes=64 * 1024,
        )
    assert tail_only is True
    assert total_lines is None
    assert matched_lines is None
    assert len(lines) == 1
    assert lines[0].endswith("TAIL_MARKER_END")
    assert len(lines[0]) <= 4096


def test_csv_stream_error_after_headers_does_not_inject_500_json(tmp_path: Path):
    """1-1: chunked CSV 헤더 전송 이후 예외 발생 시 소켓에 HTTP 500 JSON을 덮어쓰지 않고 연결만 종료해야 한다."""
    import contextlib
    import socket
    from pipeline.admin_auth import SESSION_COOKIE_NAME

    history = HistoryStore(tmp_path / "history" / "edumap_history.db")
    public_dir = tmp_path / "public"
    public_dir.mkdir(parents=True, exist_ok=True)
    log_dir = tmp_path / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    auth = AdminAuthenticator(
        AdminAuthConfig(username="admin", password="secret-password", cookie_secure=False)
    )
    session = auth.sessions.create_session("admin")

    @contextlib.contextmanager
    def _broken_stream(**_kwargs):
        def _gen():
            yield b"\xef\xbb\xbfheader\r\n"
            raise RuntimeError("mid-stream db failure")

        yield 1, _gen()

    history.open_geocode_failures_csv_stream = _broken_stream  # type: ignore[method-assign]

    server = AdminHTTPServer(
        server_address=("127.0.0.1", 0),
        history_store=history,
        sync_state=SyncState(public_dir, history_store=history),
        build_meta={"appName": "jeonnam-edumap-server", "version": "v1.0.0"},
        authenticator=auth,
        log_dir=log_dir,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        sock = socket.create_connection(("127.0.0.1", port), timeout=5.0)
        try:
            req = (
                f"GET /api/geocode-failures/export.csv HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{port}\r\n"
                f"Cookie: {SESSION_COOKIE_NAME}={session.token}\r\n"
                f"Connection: close\r\n\r\n"
            ).encode("ascii")
            sock.sendall(req)
            chunks_raw: list[bytes] = []
            while True:
                data = sock.recv(4096)
                if not data:
                    break
                chunks_raw.append(data)
            raw_resp = b"".join(chunks_raw)
        finally:
            sock.close()

        assert raw_resp.startswith(b"HTTP/1.1 200 OK\r\n")
        assert b"HTTP/1.1 500" not in raw_resp
        assert b"internal_server_error" not in raw_resp
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_admin_server_rejects_chunked_login_and_supports_http10_csv_export(tmp_path: Path):
    """P2 #4: POST Transfer-Encoding: chunked 로그인 거절(411) 및 HTTP/1.0 CSV 비청크 스트리밍을 검증한다."""
    import socket
    from pipeline.admin_auth import SESSION_COOKIE_NAME

    history = HistoryStore(tmp_path / "history" / "edumap_history.db")
    public_dir = tmp_path / "public"
    public_dir.mkdir(parents=True, exist_ok=True)
    log_dir = tmp_path / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    auth = AdminAuthenticator(
        AdminAuthConfig(username="admin", password="secret-password", cookie_secure=False)
    )
    session = auth.sessions.create_session("admin")

    server = AdminHTTPServer(
        server_address=("127.0.0.1", 0),
        history_store=history,
        sync_state=SyncState(public_dir, history_store=history),
        build_meta={"appName": "jeonnam-edumap-server", "version": "v1.0.0"},
        authenticator=auth,
        log_dir=log_dir,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        # 1. Transfer-Encoding: chunked 로그인 요청은 411 Length Required로 차단
        sock1 = socket.create_connection(("127.0.0.1", port), timeout=5.0)
        try:
            req1 = (
                f"POST /api/auth/login HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{port}\r\n"
                f"Content-Type: application/json\r\n"
                f"Transfer-Encoding: chunked\r\n"
                f"Connection: close\r\n\r\n"
                f"2\r\n{{}}\r\n0\r\n\r\n"
            ).encode("ascii")
            sock1.sendall(req1)
            resp1 = b""
            while True:
                part = sock1.recv(4096)
                if not part:
                    break
                resp1 += part
        finally:
            sock1.close()
        assert b"411 Length Required" in resp1
        assert b"length_required" in resp1

        # 2. HTTP/1.0 CSV 내보내기 요청은 Transfer-Encoding: chunked 없이 원본 CSV 스트리밍 반환
        sock2 = socket.create_connection(("127.0.0.1", port), timeout=5.0)
        try:
            req2 = (
                f"GET /api/geocode-failures/export.csv HTTP/1.0\r\n"
                f"Host: 127.0.0.1:{port}\r\n"
                f"Cookie: {SESSION_COOKIE_NAME}={session.token}\r\n\r\n"
            ).encode("ascii")
            sock2.sendall(req2)
            resp2 = b""
            while True:
                part = sock2.recv(4096)
                if not part:
                    break
                resp2 += part
        finally:
            sock2.close()
        header_part, _, body_part = resp2.partition(b"\r\n\r\n")
        assert b"200 OK" in header_part
        assert b"Transfer-Encoding: chunked" not in header_part
        assert body_part.startswith(b"\xef\xbb\xbf")
        assert b"runId,storeId" in body_part
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_admin_bundle_op_lock_not_reported_as_sync_in_progress(tmp_path: Path):
    """관리자 내부 번들 작업 중 .sync.lock 점유는 syncInProgress가 아닌 adminTaskInProgress로 구분한다."""
    import requests
    from pipeline.admin_auth import SESSION_COOKIE_NAME
    from pipeline.scheduler import SyncProcessLock

    history = HistoryStore(tmp_path / "history" / "edumap_history.db")
    public_dir = tmp_path / "public"
    public_dir.mkdir(parents=True, exist_ok=True)
    log_dir = tmp_path / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    lock_path = tmp_path / ".sync.lock"
    auth = AdminAuthenticator(
        AdminAuthConfig(username="admin", password="secret-password", cookie_secure=False)
    )
    session = auth.sessions.create_session("admin")

    server = AdminHTTPServer(
        server_address=("127.0.0.1", 0),
        history_store=history,
        sync_state=SyncState(public_dir, history_store=history),
        build_meta={"appName": "jeonnam-edumap-server", "version": "v1.0.0"},
        authenticator=auth,
        log_dir=log_dir,
        sync_lock_path=lock_path,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base_url = f"http://127.0.0.1:{port}"
        http = requests.Session()
        http.trust_env = False
        http.cookies.set(SESSION_COOKIE_NAME, session.token)

        # 1. 관리자 내부 작업이 락을 점유한 상태: syncInProgress=False, adminTaskInProgress=True
        lock = SyncProcessLock(lock_path)
        server.begin_admin_bundle_op()
        lock.acquire(retry_attempts=1)
        try:
            resp = http.get(f"{base_url}/api/overview", timeout=5)
            assert resp.status_code == 200
            data = resp.json()
            assert data["serverStatus"] != "running"
            assert data["sync"]["syncInProgress"] is False
            assert data["sync"]["adminTaskInProgress"] is True
        finally:
            try:
                lock.release()
            finally:
                server.end_admin_bundle_op()

        # 2. 해제 후 정상 복귀
        resp_after = http.get(f"{base_url}/api/overview", timeout=5)
        assert resp_after.status_code == 200
        data_after = resp_after.json()
        assert data_after["sync"]["syncInProgress"] is False
        assert data_after["sync"]["adminTaskInProgress"] is False

        # 3. 외부 프로세스(CLI 등)가 락을 점유한 상태: 기존처럼 syncInProgress=True, adminTaskInProgress=False
        ext_lock = SyncProcessLock(lock_path)
        ext_lock.acquire(retry_attempts=1)
        try:
            resp_ext = http.get(f"{base_url}/api/overview", timeout=5)
            assert resp_ext.status_code == 200
            data_ext = resp_ext.json()
            assert data_ext["serverStatus"] == "running"
            assert data_ext["sync"]["syncInProgress"] is True
            assert data_ext["sync"]["adminTaskInProgress"] is False
        finally:
            ext_lock.release()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_admin_log_viewer_endpoints_use_debug_access_log(tmp_path: Path, caplog):
    """로그 뷰어 폴링(/api/logs, /api/logs/content)의 정상(200) 요청은 INFO 로그에 누적되지 않고 DEBUG로 기록된다."""
    import logging
    from pipeline.admin_auth import SESSION_COOKIE_NAME

    history = HistoryStore(tmp_path / "history" / "edumap_history.db")
    public_dir = tmp_path / "public"
    public_dir.mkdir(parents=True, exist_ok=True)
    log_dir = tmp_path / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    (log_dir / "jeonnam-edumap-server.log").write_text(
        "2026-12-22 15:00:00 [INFO] pipeline.server: ready\n",
        encoding="utf-8",
    )
    auth = AdminAuthenticator(
        AdminAuthConfig(username="admin", password="secret-password", cookie_secure=False)
    )
    session = auth.sessions.create_session("admin")

    server = AdminHTTPServer(
        server_address=("127.0.0.1", 0),
        history_store=history,
        sync_state=SyncState(public_dir, history_store=history),
        build_meta={"appName": "jeonnam-edumap-server", "version": "v1.0.0"},
        authenticator=auth,
        log_dir=log_dir,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base_url = f"http://127.0.0.1:{port}"
        http = requests.Session()
        http.trust_env = False
        http.cookies.set(SESSION_COOKIE_NAME, session.token)

        with caplog.at_level(logging.DEBUG, logger="pipeline.admin_server"):
            r1 = http.get(f"{base_url}/api/logs", timeout=5)
            r2 = http.get(
                f"{base_url}/api/logs/content?file=jeonnam-edumap-server.log&lines=200",
                timeout=5,
            )
            assert r1.status_code == 200
            assert r2.status_code == 200

            # 비인증 401 응답은 INFO 로그에 남아 감사 추적이 가능해야 한다.
            anon = requests.Session()
            anon.trust_env = False
            r3 = anon.get(f"{base_url}/api/logs", timeout=5)
            assert r3.status_code == 401

        info_msgs = [
            rec.getMessage()
            for rec in caplog.records
            if rec.name == "pipeline.admin_server" and rec.levelno >= logging.INFO
        ]
        debug_msgs = [
            rec.getMessage()
            for rec in caplog.records
            if rec.name == "pipeline.admin_server" and rec.levelno == logging.DEBUG
        ]
        assert any('"/api/logs' in m or "GET /api/logs " in m for m in debug_msgs)
        assert any("/api/logs/content" in m for m in debug_msgs)
        assert not any("GET /api/logs HTTP/1.1\" 200" in m for m in info_msgs)
        assert not any("/api/logs/content" in m and " 200 " in m for m in info_msgs)
        assert any("GET /api/logs HTTP/1.1\" 401" in m for m in info_msgs)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
