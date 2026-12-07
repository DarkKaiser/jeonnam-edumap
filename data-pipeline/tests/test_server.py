"""server.py 단위 테스트."""

from __future__ import annotations

import gzip
import json
import threading
from pathlib import Path

import requests

from pipeline.builder import build_atomic_bundle
from pipeline.normalizer import NormalizedStore
from pipeline.notifier import BaseNotifier
from pipeline.scheduler import SyncState
from pipeline.server import EduMapHTTPServer


class SpyNotifier(BaseNotifier):
    def __init__(self) -> None:
        self.errors: list[str] = []

    def notify(self, message: str) -> bool:
        return True

    def notify_error(self, message: str) -> bool:
        self.errors.append(message)
        return True


def test_http_server_endpoints_etag_and_security(tmp_path: Path):
    public_dir = tmp_path / "public"
    build_atomic_bundle(
        stores=[
            NormalizedStore(
                id="s001",
                source_seq_no=1000,
                name="여수문구",
                category="EDUCATION",
                raw_category="문방구",
                sigungu="여수시",
                address="전남광주통합특별시 여수시 중앙로 1",
                latitude=34.7604,
                longitude=127.6622,
            )
        ],
        output_dir=public_dir,
    )

    state = SyncState(public_dir)
    notifier = SpyNotifier()
    server = EduMapHTTPServer(
        server_address=("127.0.0.1", 0),
        public_dir=public_dir,
        sync_state=state,
        build_meta={
            "appName": "jeonnam-edumap-server",
            "version": "v1.0.0",
            "gitCommit": "abc1234",
            "buildNumber": "7",
        },
        notifier=notifier,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    base = f"http://127.0.0.1:{port}"
    http = requests.Session()
    http.trust_env = False
    try:
        # 1. /health 확인 (내부 lastError 원문은 비노출, hasError 플래그만 노출)
        state.mark_failed("RuntimeError: internal secret detail")
        r_health = http.get(f"{base}/health", timeout=5)
        assert r_health.status_code == 200
        health_json = r_health.json()
        assert health_json["status"] == "ok"
        assert health_json["ready"] is True
        assert health_json["version"] == "v1.0.0"
        assert health_json["totalCount"] == 1
        assert "lastError" not in health_json
        assert health_json["hasError"] is True

        # 2. /manifest.json + ETag 304 확인 (Weak ETag 및 304 Content-Length 미전송 포함)
        r_manifest = http.get(f"{base}/manifest.json", timeout=5)
        assert r_manifest.status_code == 200
        assert r_manifest.headers["Cache-Control"] == "no-cache"
        etag = r_manifest.headers["ETag"]
        assert r_manifest.json()["totalCount"] == 1

        r_not_mod = http.get(
            f"{base}/manifest.json",
            headers={"If-None-Match": f"W/{etag}"},
            timeout=5,
        )
        assert r_not_mod.status_code == 304
        assert "Content-Length" not in r_not_mod.headers

        # 3. /stores.json.gz HEAD & GET 확인
        r_head = http.head(f"{base}/stores.json.gz", timeout=5)
        assert r_head.status_code == 200
        assert r_head.headers["Content-Type"] == "application/gzip"
        assert r_head.headers["Cache-Control"] == "no-cache"

        r_gz = http.get(f"{base}/stores.json.gz", timeout=5)
        assert r_gz.status_code == 200
        stores = json.loads(gzip.decompress(r_gz.content).decode("utf-8"))
        assert stores[0]["name"] == "여수문구"

        # 4. 미허용 경로 및 경로 순회 차단
        assert http.get(f"{base}/", timeout=5).status_code == 404
        assert http.get(f"{base}/../config.env", timeout=5).status_code == 404

        # 5. 비허용 HTTP 메서드는 405 Method Not Allowed JSON + Allow 헤더 반환 (A-02)
        r_post = http.post(f"{base}/manifest.json", data="ignored", timeout=5)
        assert r_post.status_code == 405
        assert r_post.json()["error"] == "method_not_allowed"
        assert r_post.headers["Allow"] == "GET, HEAD"

        r_opt = http.options(f"{base}/health", timeout=5)
        assert r_opt.status_code == 405

        # 6. 5xx 알림 쿨다운 검증 (60초 내 동일 경로/예외는 1회만 허용)
        assert server.notify_error_with_cooldown(("/manifest.json", "OSError"), "err1", cooldown_seconds=60.0) is True
        assert server.notify_error_with_cooldown(("/manifest.json", "OSError"), "err2", cooldown_seconds=60.0) is False
        assert server.notify_error_with_cooldown(("/stores.json.gz", "OSError"), "err3", cooldown_seconds=60.0) is True
    finally:
        http.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_e2_e4_dataset_not_ready_503_and_worker_limit_503(tmp_path: Path):
    """E-4(초기 미준비 503 + Retry-After) 및 E-2(동시 스레드 상한 초과 시 503 server_busy) 검증."""
    empty_public = tmp_path / "empty_public"
    empty_public.mkdir(parents=True, exist_ok=True)
    state = SyncState(empty_public)
    server = EduMapHTTPServer(
        server_address=("127.0.0.1", 0),
        public_dir=empty_public,
        sync_state=state,
        build_meta={"appName": "jeonnam-edumap-server", "version": "v1.0.0"},
        max_workers=1,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    base = f"http://127.0.0.1:{port}"
    http = requests.Session()
    http.trust_env = False
    try:
        # E-4: 번들 미생성 상태에서 /health는 ready=False, /manifest.json은 503 반환
        r_health_empty = http.get(f"{base}/health", timeout=5)
        assert r_health_empty.status_code == 200
        assert r_health_empty.json()["ready"] is False

        r_unready = http.get(f"{base}/manifest.json", timeout=5)
        assert r_unready.status_code == 503
        assert r_unready.json()["error"] == "dataset_not_ready"
        assert r_unready.headers.get("Retry-After") == "60"

        # E-2: max_workers=1 슬롯이 기존 Keep-Alive 연결로 점유된 상태에서
        # 별도 클라이언트가 동시 접속하면 즉시 503 server_busy를 반환해야 함
        http2 = requests.Session()
        http2.trust_env = False
        try:
            r_busy = http2.get(f"{base}/health", timeout=5)
            assert r_busy.status_code == 503
            assert r_busy.json()["error"] == "server_busy"
        finally:
            http2.close()
    finally:
        http.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_keepalive_connection_close_under_load_and_missing_kakao_key_error(
    tmp_path: Path, monkeypatch
):
    """활성 워커 50% 이상 점유 시 Connection: close 전환 및 KAKAO_REST_API_KEY 누락 시 인증 오류 발생 검증."""
    import pytest
    from pipeline.geocoder import GeocoderAuthError, NoOpGeocoderClient
    from pipeline.server import build_geocoder_client_from_env

    # KAKAO_REST_API_KEY 누락 시 NoOp 폴백 대신 GeocoderAuthError 발생 (좌표 0건 번들 배포 방지)
    monkeypatch.setenv("GEOCODER_PROVIDER", "kakao")
    monkeypatch.setenv("KAKAO_REST_API_KEY", "")
    with pytest.raises(GeocoderAuthError):
        build_geocoder_client_from_env()

    monkeypatch.setenv("GEOCODER_PROVIDER", "none")
    assert isinstance(build_geocoder_client_from_env(), NoOpGeocoderClient)

    # max_workers=2 환경에서 1개 연결(50% 점유) 처리 시 Connection: close를 응답해 Keep-Alive 고갈 방지
    public_dir = tmp_path / "public_ka"
    public_dir.mkdir(parents=True, exist_ok=True)
    server = EduMapHTTPServer(
        server_address=("127.0.0.1", 0),
        public_dir=public_dir,
        sync_state=SyncState(public_dir),
        build_meta={"appName": "jeonnam-edumap-server", "version": "v1.0.0"},
        max_workers=2,
    )
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    http = requests.Session()
    http.trust_env = False
    try:
        resp = http.get(f"http://127.0.0.1:{port}/health", timeout=5)
        assert resp.status_code == 200
        assert resp.headers.get("Connection", "").lower() == "close"
    finally:
        http.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_l3_m7_etag_cache_checks_inode_and_busy_503_nonblocking_drain(tmp_path: Path):
    """L-3(ETag 캐시 st_ino 검증) 및 M-7(슬로우 유휴 커넥션에 대한 논블로킹 503 즉시 반환) 검증."""
    import io
    import socket
    import time

    public_dir = tmp_path / "public_ino"
    public_dir.mkdir(parents=True, exist_ok=True)
    server = EduMapHTTPServer(
        server_address=("127.0.0.1", 0),
        public_dir=public_dir,
        sync_state=SyncState(public_dir),
        build_meta={"appName": "jeonnam-edumap-server", "version": "v1.0.0"},
        max_workers=1,
    )

    # L-3: 동일 mtime_ns/size라도 st_ino가 다르면 ETag를 재계산해야 함
    f_path = public_dir / "manifest.json"
    etag1 = server.get_file_etag_from_fp(f_path, io.BytesIO(b"aaaa"), 1000, 4, st_ino=101)
    etag2 = server.get_file_etag_from_fp(f_path, io.BytesIO(b"bbbb"), 1000, 4, st_ino=202)
    assert etag1 != etag2

    # M-7: 워커 포화 상태에서 요청 바이트를 안 보내는 커넥션에도 즉시 503 반환
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    http = requests.Session()
    http.trust_env = False
    try:
        # 1개 워커를 Keep-Alive로 점유
        assert http.get(f"http://127.0.0.1:{port}/health", timeout=5).status_code == 200
        sock = socket.create_connection(("127.0.0.1", port), timeout=2.0)
        try:
            t0 = time.monotonic()
            data = sock.recv(4096)
            elapsed = time.monotonic() - t0
            assert b"503 Service Unavailable" in data
            assert elapsed < 0.5
        finally:
            sock.close()
    finally:
        http.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_file_stream_error_after_headers_does_not_inject_500_json(tmp_path: Path):
    """1-1: 정적 파일 헤더 전송 이후 바디 쓰기 중 비-네트워크 예외 발생 시 500 JSON을 덮어쓰지 않는다."""
    import io
    from pipeline.server import EduMapRequestHandler

    public_dir = tmp_path / "public_err"
    build_atomic_bundle(
        stores=[
            NormalizedStore(
                id="s001",
                source_seq_no=1,
                name="여수문구",
                category="EDUCATION",
                raw_category="문방구",
                sigungu="여수시",
                address="전남광주통합특별시 여수시 중앙로 1",
                latitude=34.7604,
                longitude=127.6622,
            )
        ],
        output_dir=public_dir,
    )
    notifier = SpyNotifier()
    server = EduMapHTTPServer(
        server_address=("127.0.0.1", 0),
        public_dir=public_dir,
        sync_state=SyncState(public_dir),
        build_meta={"appName": "jeonnam-edumap-server", "version": "v1.0.0"},
        notifier=notifier,
    )
    try:
        handler = EduMapRequestHandler.__new__(EduMapRequestHandler)
        handler.server = server
        handler.path = "/manifest.json"
        handler.headers = {}  # type: ignore[assignment]
        handler.request_version = "HTTP/1.1"
        handler.command = "GET"
        handler.requestline = "GET /manifest.json HTTP/1.1"
        handler.close_connection = False
        buf = io.BytesIO()

        class _ExplodingWriter:
            def __init__(self) -> None:
                self._wrote_headers = False

            def write(self, data: bytes) -> int:
                buf.write(data)
                if b"\r\n\r\n" in buf.getvalue():
                    if self._wrote_headers:
                        raise RuntimeError("unexpected stream write failure")
                    self._wrote_headers = True
                return len(data)

            def flush(self) -> None:
                pass

        handler.wfile = _ExplodingWriter()  # type: ignore[assignment]
        handler.address_string = lambda: "127.0.0.1"  # type: ignore[method-assign]
        handler._handle(head_only=False)

        raw_out = buf.getvalue()
        assert raw_out.startswith(b"HTTP/1.1 200 OK\r\n")
        assert b"HTTP/1.1 500" not in raw_out
        assert b"internal_server_error" not in raw_out
        assert handler.close_connection is True
    finally:
        server.server_close()
