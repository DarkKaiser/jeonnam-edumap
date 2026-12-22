"""전용 내부 포트(:18081) 기반 관리자 웹 대시보드 HTTP 서버."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import socket
import threading
import time
from collections import deque
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import parse_qs, urlsplit

from pipeline.admin_auth import SESSION_COOKIE_NAME, AdminAuthenticator, AdminSession
from pipeline.builder import KST, build_atomic_bundle, load_existing_manifest
from pipeline.categories import (
    JEONNAM_22_SIGUNGU,
    OFFICIAL_CATEGORIES,
    OTHER_CATEGORY,
)
from pipeline.geocoder import (
    DEFAULT_GEOCODE_CACHE_DB_NAME,
    FAIL_REASON_LABELS,
    FAIL_REASON_TRANSIENT_ERROR,
    GeocodeCache,
    GeocoderAuthError,
    GeocoderError,
    GeocoderQuotaError,
    GeocoderTransientError,
    StoreGeocoder,
)
from pipeline.history_store import HistoryStore
from pipeline.notifier import BaseNotifier, NoOpNotifier
from pipeline.scheduler import (
    BackgroundSyncScheduler,
    SyncAlreadyRunningError,
    SyncProcessLock,
    SyncState,
)

logger = logging.getLogger(__name__)

_RUN_CHANGES_PATH_RE = re.compile(r"^/api/runs/(\d{1,12})/changes$")
_STORE_DETAIL_PATH_RE = re.compile(r"^/api/stores/([A-Za-z0-9_-]{1,64})$")
_STORE_MANUAL_COORDS_PATH_RE = re.compile(r"^/api/stores/([A-Za-z0-9_-]{1,64})/manual-coords$")
_STORE_MANUAL_COORDS_DELETE_PATH_RE = re.compile(
    r"^/api/stores/([A-Za-z0-9_-]{1,64})/manual-coords/delete$"
)
_STORE_GEOCODE_RETRY_PATH_RE = re.compile(r"^/api/stores/([A-Za-z0-9_-]{1,64})/geocode-retry$")
# 로그 파일 화이트리스트: *.log 및 일자/용량 로테이션 파일(*.log.YYYY-MM-DD, *.log.YYYY-MM-DD.N, *.log.N)만 허용
_SAFE_LOG_FILENAME_RE = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._-]{0,100}\.log(?:\.\d{4}-\d{2}-\d{2}(?:\.\d{1,4})?|\.\d{1,4})?$"
)
_ERROR_LOG_FILENAME_RE = re.compile(r"(?:^|[.-])error\.log(?:\.|$)", re.IGNORECASE)
_LOG_ENTRY_START_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} \[")
_LOG_ERROR_LINE_RE = re.compile(
    r"\[(?:ERROR|CRITICAL)\]|Traceback \(most recent call last\)",
    re.IGNORECASE,
)
_LOG_WARN_LINE_RE = re.compile(
    r"\[(?:WARN|WARNING|ERROR|CRITICAL)\]|Traceback \(most recent call last\)",
    re.IGNORECASE,
)
_KOREA_LAT_MIN = 33.0
_KOREA_LAT_MAX = 39.0
_KOREA_LNG_MIN = 124.0
_KOREA_LNG_MAX = 132.0
_MAX_SQLITE_INT = (1 << 63) - 1
_LOG_TAIL_CHUNK_BYTES = 64 * 1024  # 대용량 로그 역방향 tail 읽기 청크 크기(64KB)
_MAX_LOG_SEARCH_BYTES = 20 * 1024 * 1024  # 키워드 검색 최대 스캔 바이트 상한(20MB)
_STATIC_ASSETS: dict[str, tuple[str, str]] = {
    "/static/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/static/app.js": ("app.js", "application/javascript; charset=utf-8"),
    "/static/theme-init.js": ("theme-init.js", "application/javascript; charset=utf-8"),
    "/static/login.js": ("login.js", "application/javascript; charset=utf-8"),
    "/static/logo.svg": ("logo.svg", "image/svg+xml; charset=utf-8"),
}
# 정상(2xx/3xx) 요청 시 운영 INFO 로그에 반복 누적되지 않도록 DEBUG로 낮추는 경로
_QUIET_ACCESS_LOG_PATHS: frozenset[str] = frozenset({
    "/api/overview",
    "/api/logs",
    "/api/logs/content",
    "/static/styles.css",
    "/static/app.js",
    "/static/theme-init.js",
    "/static/login.js",
    "/static/logo.svg",
    "/favicon.ico",
})
_ADMIN_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)
MAX_REQUEST_BODY_BYTES = 64 * 1024  # 64KB
DEFAULT_ADMIN_MAX_WORKERS = 16
_ADMIN_BUSY_503_RESPONSE = (
    b"HTTP/1.1 503 Service Unavailable\r\n"
    b"Content-Type: application/json; charset=utf-8\r\n"
    b"Content-Length: 25\r\n"
    b"Retry-After: 5\r\n"
    b"Connection: close\r\n"
    b"Cache-Control: no-store\r\n"
    b"X-Content-Type-Options: nosniff\r\n\r\n"
    b'{"error":"server_busy"}\r\n'
)


class AdminHTTPServer(ThreadingHTTPServer):
    """내부 전용 포트에서 대시보드 UI 및 관리 API를 제공하는 스레드 안전 HTTP 서버."""

    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = 64

    def __init__(
        self,
        server_address: tuple[str, int],
        *,
        history_store: HistoryStore,
        sync_state: SyncState,
        build_meta: dict,
        authenticator: AdminAuthenticator,
        log_dir: Path,
        scheduler: Optional[BackgroundSyncScheduler] = None,
        ui_dir: Optional[Path] = None,
        sync_lock_path: Optional[Path] = None,
        public_dir: Optional[Path] = None,
        notifier: Optional[BaseNotifier] = None,
        geocoder_factory: Optional[Callable[[], StoreGeocoder]] = None,
        notify_test_cooldown_seconds: float = 10.0,
        max_workers: int = DEFAULT_ADMIN_MAX_WORKERS,
    ) -> None:
        self.history_store = history_store
        self.sync_state = sync_state
        self.build_meta = build_meta
        self.started_monotonic: float = time.monotonic()
        self.authenticator = authenticator
        self.log_dir = log_dir
        self.scheduler = scheduler
        self.ui_dir = ui_dir or (Path(__file__).resolve().parent / "admin_ui")
        self.public_dir: Optional[Path] = (
            public_dir
            if public_dir is not None
            else (scheduler.public_dir if scheduler is not None else None)
        )
        self.notifier = notifier
        self.geocoder_factory = geocoder_factory
        self.notify_test_cooldown_seconds = max(0.0, float(notify_test_cooldown_seconds))
        self._notify_test_lock = threading.Lock()
        self._last_notify_test_monotonic: float = 0.0
        self._bundle_ops_lock = threading.Lock()
        self._bundle_ops_cond = threading.Condition(self._bundle_ops_lock)
        self._active_bundle_ops = 0
        self.max_workers = max(1, int(max_workers))
        self._worker_semaphore = threading.BoundedSemaphore(self.max_workers)
        self._reject_semaphore = threading.BoundedSemaphore(16)
        self._active_workers_lock = threading.Lock()
        self._active_workers = 0
        self._static_etag_lock = threading.Lock()
        # key(filename) -> (st_ino, st_mtime_ns, st_size, etag)
        self._static_etag_cache: dict[str, tuple[int, int, int, str]] = {}
        if sync_lock_path is not None:
            self.sync_lock_path: Optional[Path] = sync_lock_path
        elif scheduler is not None:
            self.sync_lock_path = scheduler.public_dir.parent / ".sync.lock"
        elif self.public_dir is not None:
            self.sync_lock_path = self.public_dir.parent / ".sync.lock"
        else:
            self.sync_lock_path = None
        super().__init__(server_address, AdminRequestHandler)

    def begin_admin_bundle_op(self) -> None:
        """관리자 내부 번들 작업(수동 좌표·단건/일괄 지오코딩 재시도)의 락 점유를 추적한다."""
        with self._bundle_ops_lock:
            self._active_bundle_ops += 1

    def end_admin_bundle_op(self) -> None:
        with self._bundle_ops_cond:
            self._active_bundle_ops = max(0, self._active_bundle_ops - 1)
            if self._active_bundle_ops == 0:
                self._bundle_ops_cond.notify_all()

    def has_active_admin_bundle_op(self) -> bool:
        with self._bundle_ops_lock:
            return self._active_bundle_ops > 0

    def wait_admin_bundle_ops(self, timeout: float = 10.0) -> bool:
        """서버 종료 시 진행 중인 관리자 DB/번들 쓰기 작업이 안전하게 완료될 때까지 대기한다."""
        deadline = time.monotonic() + max(0.0, float(timeout))
        with self._bundle_ops_cond:
            while self._active_bundle_ops > 0:
                remaining = deadline - time.monotonic()
                if remaining <= 0.0:
                    return False
                self._bundle_ops_cond.wait(timeout=remaining)
            return True

    def should_close_keepalive(self) -> bool:
        """활성 워커가 절반 이상 점유 중이면 브라우저 유휴 Keep-Alive로 인한 503 고갈을 방지한다."""
        if self.max_workers <= 1:
            return False
        with self._active_workers_lock:
            return self._active_workers * 2 >= self.max_workers

    def get_static_etag(
        self,
        file_path: Path,
        st_ino: int,
        st_mtime_ns: int,
        st_size: int,
    ) -> tuple[str, Optional[bytes]]:
        """정적 UI 파일의 (ino, mtime_ns, size) 기준 ETag를 캐싱한다. 캐시 미스 시 읽은 바이트도 함께 반환한다."""
        key = str(file_path)
        with self._static_etag_lock:
            cached = self._static_etag_cache.get(key)
            if (
                cached is not None
                and cached[0] == st_ino
                and cached[1] == st_mtime_ns
                and cached[2] == st_size
            ):
                return cached[3], None
        raw = file_path.read_bytes()
        etag = f'"{hashlib.sha256(raw).hexdigest()[:16]}"'
        with self._static_etag_lock:
            self._static_etag_cache[key] = (st_ino, st_mtime_ns, st_size, etag)
        return etag, raw

    def _send_busy_503_and_close(self, request) -> None:
        """M-7: 별도 경량 거절 스레드에서 요청 헤더를 최대 20ms 드레인 후 503과 SHUT_WR을 전송해 메인 루프 블로킹과 TCP RST를 모두 방지한다."""
        try:
            request.settimeout(0.02)
            try:
                request.recv(4096)
            except OSError:
                pass
            request.sendall(_ADMIN_BUSY_503_RESPONSE)
            try:
                request.shutdown(socket.SHUT_WR)
            except OSError:
                pass
        except OSError:
            pass
        finally:
            self.close_request(request)

    def _reject_busy_async(self, request) -> None:
        if not self._reject_semaphore.acquire(blocking=False):
            self.close_request(request)
            return

        def _runner() -> None:
            try:
                self._send_busy_503_and_close(request)
            finally:
                self._reject_semaphore.release()

        try:
            threading.Thread(target=_runner, name="edumap-admin-busy-503", daemon=True).start()
        except Exception:
            self._reject_semaphore.release()
            self.close_request(request)

    def process_request(self, request, client_address) -> None:
        """동시 처리 스레드 상한을 제한해 관리자 포트 연결 폭주 시 리소스 고갈을 방지한다."""
        if not self._worker_semaphore.acquire(blocking=False):
            self._reject_busy_async(request)
            return
        with self._active_workers_lock:
            self._active_workers += 1
        try:
            super().process_request(request, client_address)
        except Exception:
            with self._active_workers_lock:
                self._active_workers = max(0, self._active_workers - 1)
            self._worker_semaphore.release()
            raise

    def process_request_thread(self, request, client_address) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            with self._active_workers_lock:
                self._active_workers = max(0, self._active_workers - 1)
            self._worker_semaphore.release()


class AdminRequestHandler(BaseHTTPRequestHandler):
    """세션 인증 및 CSRF 검증을 수행하는 관리자 대시보드 요청 핸들러."""

    server: AdminHTTPServer  # type: ignore[assignment]
    protocol_version = "HTTP/1.1"
    timeout = 15.0

    def version_string(self) -> str:
        return "jeonnam-edumap-admin"

    def send_response(self, code, message=None) -> None:
        self._headers_sent = True
        super().send_response(code, message)

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        path = urlsplit(getattr(self, "path", "") or "").path
        if path in _QUIET_ACCESS_LOG_PATHS:
            status_code = None
            if len(args) >= 2:
                try:
                    status_code = int(args[1])
                except (TypeError, ValueError):
                    status_code = None
            if status_code is None or status_code < 400:
                logger.debug("[admin] %s - %s", self.address_string(), format % args)
                return
        logger.info("[admin] %s - %s", self.address_string(), format % args)

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def _send_method_not_allowed(self) -> None:
        self.close_connection = True
        self._send_json(
            HTTPStatus.METHOD_NOT_ALLOWED,
            {"error": "method_not_allowed"},
            extra_headers=[("Allow", "GET, POST")],
        )

    def do_HEAD(self) -> None:
        self._send_method_not_allowed()

    def do_PUT(self) -> None:
        self._send_method_not_allowed()

    def do_DELETE(self) -> None:
        self._send_method_not_allowed()

    def do_PATCH(self) -> None:
        self._send_method_not_allowed()

    def do_OPTIONS(self) -> None:
        self._send_method_not_allowed()

    # ------------------------------------------------------------------
    # 인증 / 쿠키 / 응답 헬퍼
    # ------------------------------------------------------------------

    def _extract_session_token(self) -> Optional[str]:
        """H-3: 동일 호스트 다른 포트의 비표준 쿠키가 섞여 있어도 세션 쿠키만 독립·안전하게 추출한다."""
        raw_cookie = self.headers.get("Cookie")
        if not raw_cookie:
            return None
        for part in raw_cookie.split(";"):
            item = part.strip()
            if not item or "=" not in item:
                continue
            key, val = item.split("=", 1)
            if key.strip() == SESSION_COOKIE_NAME:
                cleaned = val.strip()
                if len(cleaned) >= 2 and cleaned[0] == '"' and cleaned[-1] == '"':
                    cleaned = cleaned[1:-1]
                return cleaned or None
        return None

    def _current_session(self) -> Optional[AdminSession]:
        return self.server.authenticator.sessions.get_session(
            self._extract_session_token()
        )

    def _build_session_cookie_header(self, token: str, max_age: int) -> str:
        parts = [
            f"{SESSION_COOKIE_NAME}={token}",
            "Path=/",
            "HttpOnly",
            "SameSite=Strict",
            f"Max-Age={max_age}",
        ]
        if self.server.authenticator.config.cookie_secure:
            parts.append("Secure")
        return "; ".join(parts)

    def _send_common_security_headers(self, *, cache_control: str = "no-store") -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", cache_control)
        self.send_header("Content-Security-Policy", _ADMIN_CSP)

    def _send_bytes(
        self,
        status: HTTPStatus,
        body: bytes,
        content_type: str,
        *,
        cache_control: str = "no-store",
        extra_headers: Optional[list[tuple[str, str]]] = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if self.close_connection:
            self.send_header("Connection", "close")
        self._send_common_security_headers(cache_control=cache_control)
        if extra_headers:
            for k, v in extra_headers:
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(
        self,
        status: HTTPStatus,
        payload: dict,
        *,
        extra_headers: Optional[list[tuple[str, str]]] = None,
    ) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(
            status,
            raw,
            "application/json; charset=utf-8",
            extra_headers=extra_headers,
        )

    def _send_redirect(self, location: str) -> None:
        self.send_response(HTTPStatus.FOUND)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        if self.close_connection:
            self.send_header("Connection", "close")
        self._send_common_security_headers()
        self.end_headers()

    def _has_transfer_encoding(self) -> bool:
        return bool((self.headers.get("Transfer-Encoding") or "").strip())

    def _drain_optional_post_body(self) -> None:
        """S-3: 바디를 사용하지 않는 POST 엔드포인트에서 선택 바디를 소비해 HTTP/1.1 Keep-Alive 오염을 방지한다."""
        if self._has_transfer_encoding():
            self.close_connection = True
            return
        raw_len = self.headers.get("Content-Length")
        if not raw_len:
            return
        try:
            length = int(raw_len)
        except ValueError:
            self.close_connection = True
            return
        if length <= 0:
            return
        if length > MAX_REQUEST_BODY_BYTES:
            self.close_connection = True
            return
        self.rfile.read(length)

    def _read_json_body(self) -> Optional[dict]:
        if self._has_transfer_encoding():
            self.close_connection = True
            return None
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.close_connection = True
            return None
        if length < 0 or length > MAX_REQUEST_BODY_BYTES:
            # 바디를 소비하지 않고 조기 거절하므로 HTTP/1.1 Keep-Alive 스트림 오염 방지
            self.close_connection = True
            return None
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        return parsed if isinstance(parsed, dict) else None

    @staticmethod
    def _query_int(
        params: dict[str, list[str]],
        name: str,
        default: int,
        *,
        minimum: int = 1,
        maximum: int = 5000,
    ) -> int:
        vals = params.get(name)
        if not vals or not vals[0].strip():
            return default
        try:
            val = int(vals[0].strip())
        except ValueError:
            return default
        return max(minimum, min(maximum, val))

    @staticmethod
    def _query_opt_int(
        params: dict[str, list[str]],
        name: str,
        *,
        minimum: int = 1,
        maximum: int = _MAX_SQLITE_INT,
    ) -> Optional[int]:
        vals = params.get(name)
        if not vals or not vals[0].strip():
            return None
        try:
            val = int(vals[0].strip())
        except ValueError:
            return None
        if val < minimum or val > maximum:
            return None
        return val

    @staticmethod
    def _query_str(params: dict[str, list[str]], name: str) -> Optional[str]:
        vals = params.get(name)
        if not vals:
            return None
        v = vals[0].strip()
        return v or None

    @staticmethod
    def _etag_matches(if_none_match: Optional[str], current_etag: str) -> bool:
        if not if_none_match:
            return False
        raw = if_none_match.strip()
        if raw == "*":
            return True
        norm_current = current_etag[2:] if current_etag.startswith("W/") else current_etag
        for token in raw.split(","):
            cand = token.strip()
            if cand.startswith("W/"):
                cand = cand[2:].strip()
            if cand == norm_current:
                return True
        return False

    def _serve_ui_file(
        self,
        filename: str,
        content_type: str,
        *,
        cacheable: bool = False,
    ) -> None:
        target = self.server.ui_dir / filename
        if not target.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "ui_asset_not_found"})
            return
        if not cacheable:
            self._send_bytes(HTTPStatus.OK, target.read_bytes(), content_type)
            return
        try:
            st = target.stat()
            etag, cached_body = self.server.get_static_etag(
                target, st.st_ino, st.st_mtime_ns, st.st_size
            )
        except OSError:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "ui_asset_not_found"})
            return
        if self._etag_matches(self.headers.get("If-None-Match"), etag):
            self.send_response(HTTPStatus.NOT_MODIFIED)
            if self.close_connection:
                self.send_header("Connection", "close")
            self._send_common_security_headers(cache_control="no-cache")
            self.send_header("ETag", etag)
            self.end_headers()
            return
        body = cached_body if cached_body is not None else target.read_bytes()
        self._send_bytes(
            HTTPStatus.OK,
            body,
            content_type,
            cache_control="no-cache",
            extra_headers=[("ETag", etag)],
        )

    # ------------------------------------------------------------------
    # 라우팅
    # ------------------------------------------------------------------

    def _dispatch(self, method: str) -> None:
        self._headers_sent = False
        try:
            if self.server.should_close_keepalive():
                self.close_connection = True
            parsed = urlsplit(self.path)
            path = parsed.path
            params = parse_qs(parsed.query, keep_blank_values=False)

            # 1. 인증 불필요 경로 (파비콘, 정적 리소스 & 로그인)
            if method == "GET" and path == "/favicon.ico":
                self._serve_ui_file("logo.svg", "image/svg+xml; charset=utf-8", cacheable=True)
                return

            if method == "GET" and path in _STATIC_ASSETS:
                fname, ctype = _STATIC_ASSETS[path]
                self._serve_ui_file(fname, ctype, cacheable=True)
                return

            if method == "GET" and path == "/login":
                if self._current_session() is not None:
                    self._send_redirect("/")
                    return
                self._serve_ui_file("login.html", "text/html; charset=utf-8")
                return

            if method == "POST" and path == "/api/auth/login":
                self._handle_login()
                return

            # 2. 이하 모든 경로는 세션 인증 필수
            session = self._current_session()
            if session is None:
                if method == "POST":
                    self.close_connection = True
                if path.startswith("/api/"):
                    self._send_json(
                        HTTPStatus.UNAUTHORIZED,
                        {"error": "unauthorized", "message": "로그인이 필요합니다."},
                    )
                else:
                    self._send_redirect("/login")
                return

            # 상태 변경 POST 요청은 CSRF 토큰 검증 필수
            if method == "POST":
                csrf_header = self.headers.get("X-CSRF-Token")
                if not self.server.authenticator.sessions.verify_csrf(session, csrf_header):
                    self.close_connection = True
                    self._send_json(
                        HTTPStatus.FORBIDDEN,
                        {"error": "invalid_csrf", "message": "보안 토큰(CSRF)이 유효하지 않습니다."},
                    )
                    return

            if method == "GET" and path in ("/", "/index.html"):
                self._serve_ui_file("index.html", "text/html; charset=utf-8")
                return

            if method == "GET" and path == "/api/auth/me":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "authenticated": True,
                        "username": session.username,
                        "csrfToken": session.csrf_token,
                    },
                )
                return

            if method == "POST" and path == "/api/auth/logout":
                self._drain_optional_post_body()
                self.server.authenticator.sessions.revoke_session(session.token)
                expired_cookie = self._build_session_cookie_header("", max_age=0)
                self._send_json(
                    HTTPStatus.OK,
                    {"ok": True},
                    extra_headers=[("Set-Cookie", expired_cookie)],
                )
                return

            if method == "GET" and path == "/api/overview":
                self._handle_overview(session)
                return

            if method == "GET" and path == "/api/stats/distribution":
                self._send_json(HTTPStatus.OK, self.server.history_store.get_distribution_stats())
                return

            if method == "GET" and path == "/api/runs":
                page = self._query_int(params, "page", 1, maximum=10000)
                page_size = self._query_int(params, "page_size", 30, maximum=200)
                completed_only = (self._query_str(params, "completed_only") or "").lower() in (
                    "1",
                    "true",
                    "yes",
                )
                self._send_json(
                    HTTPStatus.OK,
                    self.server.history_store.list_runs(
                        page=page,
                        page_size=page_size,
                        completed_only=completed_only,
                        status=self._query_str(params, "status"),
                    ),
                )
                return

            run_changes_match = _RUN_CHANGES_PATH_RE.match(path) if method == "GET" else None
            if run_changes_match:
                run_id = int(run_changes_match.group(1))
                result = self.server.history_store.list_run_changes(
                    run_id,
                    change_type=self._query_str(params, "change_type"),
                    q=self._query_str(params, "q"),
                    page=self._query_int(params, "page", 1, maximum=10000),
                    page_size=self._query_int(params, "page_size", 50, maximum=200),
                )
                if result is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "run_not_found"})
                    return
                self._send_json(HTTPStatus.OK, result)
                return

            if method == "GET" and path == "/api/stores":
                result = self.server.history_store.list_stores(
                    q=self._query_str(params, "q"),
                    status=self._query_str(params, "status"),
                    sigungu=self._query_str(params, "sigungu"),
                    category=self._query_str(params, "category"),
                    geocode_status=self._query_str(params, "geocode_status"),
                    sort=self._query_str(params, "sort"),
                    page=self._query_int(params, "page", 1, maximum=10000),
                    page_size=self._query_int(params, "page_size", 50, maximum=200),
                )
                self._send_json(HTTPStatus.OK, result)
                return

            if method == "GET" and path == "/api/stores/export.csv":
                self._handle_export_stores_csv(params)
                return

            store_detail_match = _STORE_DETAIL_PATH_RE.match(path) if method == "GET" else None
            if store_detail_match:
                store_id = store_detail_match.group(1)
                detail = self.server.history_store.get_store_detail(store_id)
                if detail is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "store_not_found"})
                    return
                self._send_json(HTTPStatus.OK, detail)
                return

            manual_coords_match = (
                _STORE_MANUAL_COORDS_PATH_RE.match(path) if method == "POST" else None
            )
            if manual_coords_match:
                self._handle_set_manual_coords(session, manual_coords_match.group(1))
                return

            manual_coords_del_match = (
                _STORE_MANUAL_COORDS_DELETE_PATH_RE.match(path) if method == "POST" else None
            )
            if manual_coords_del_match:
                self._drain_optional_post_body()
                self._handle_delete_manual_coords(session, manual_coords_del_match.group(1))
                return

            if method == "POST" and path == "/api/stores/geocode-retry-batch":
                self._handle_geocode_retry_batch(session)
                return

            geocode_retry_match = (
                _STORE_GEOCODE_RETRY_PATH_RE.match(path) if method == "POST" else None
            )
            if geocode_retry_match:
                self._handle_geocode_retry(session, geocode_retry_match.group(1))
                return

            if method == "GET" and path == "/api/geocode-failures":
                exclude_online = (self._query_str(params, "exclude_online_url") or "").lower() in (
                    "1",
                    "true",
                    "yes",
                )
                result = self.server.history_store.list_geocode_failures(
                    run_id=self._query_opt_int(params, "run_id"),
                    reason_code=self._query_str(params, "reason_code"),
                    sigungu=self._query_str(params, "sigungu"),
                    q=self._query_str(params, "q"),
                    exclude_online_url=exclude_online,
                    page=self._query_int(params, "page", 1, maximum=10000),
                    page_size=self._query_int(params, "page_size", 50, maximum=200),
                )
                self._send_json(HTTPStatus.OK, result)
                return

            if method == "GET" and path == "/api/geocode-failures/export.csv":
                self._handle_export_failures_csv(params)
                return

            if method == "GET" and path == "/api/logs":
                self._handle_list_logs()
                return

            if method == "GET" and path == "/api/logs/content":
                self._handle_read_log(params)
                return

            if method == "GET" and path == "/api/logs/download":
                self._handle_download_log(params)
                return

            if method == "POST" and path == "/api/sync/trigger":
                self._drain_optional_post_body()
                self._handle_trigger_sync(session)
                return

            if method == "POST" and path == "/api/notify/test":
                self._drain_optional_post_body()
                self._handle_notify_test(session)
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            logger.debug("[admin] 클라이언트 연결 종료 (path=%s)", self.path)
        except Exception as exc:
            logger.exception("[admin] 요청 처리 중 오류 발생 (path=%s): %s", self.path, exc)
            if getattr(self, "_headers_sent", False):
                self.close_connection = True
            else:
                try:
                    self._send_json(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        {"error": "internal_server_error"},
                    )
                except OSError:
                    pass

    # ------------------------------------------------------------------
    # 개별 핸들러
    # ------------------------------------------------------------------

    def _handle_login(self) -> None:
        # 크로스-사이트 simple form POST(enctype="text/plain")로 인한 IP 잠금(Self-DoS) 차단
        content_type = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            # 요청 바디를 소비하지 않고 조기 응답하므로 HTTP/1.1 Keep-Alive 스트림 오염 방지
            self.close_connection = True
            self._send_json(
                HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                {"error": "unsupported_media_type", "message": "Content-Type은 application/json이어야 합니다."},
            )
            return

        if self._has_transfer_encoding():
            self.close_connection = True
            self._send_json(
                HTTPStatus.LENGTH_REQUIRED,
                {
                    "error": "length_required",
                    "message": "Transfer-Encoding 요청은 지원하지 않습니다. Content-Length 헤더를 사용해 주세요.",
                },
            )
            return

        body = self._read_json_body()
        if body is None:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "invalid_json", "message": "잘못된 요청 형식입니다."},
            )
            return

        username = str(body.get("username") or "")
        password = str(body.get("password") or "")
        client_ip = self.client_address[0] if self.client_address else "unknown"

        result = self.server.authenticator.authenticate(username, password, client_ip)
        if not result.ok or result.session is None:
            status = HTTPStatus.TOO_MANY_REQUESTS if result.locked else HTTPStatus.UNAUTHORIZED
            payload = {
                "ok": False,
                "error": "locked" if result.locked else "invalid_credentials",
                "message": result.error_message,
                "retryAfterSeconds": result.retry_after_seconds,
            }
            extra = (
                [("Retry-After", str(result.retry_after_seconds))]
                if result.locked and result.retry_after_seconds > 0
                else None
            )
            self._send_json(status, payload, extra_headers=extra)
            return

        # L-3: 재로그인 성공 시 요청에 남아 있던 기존 세션 쿠키는 즉시 폐기
        old_token = self._extract_session_token()
        if old_token and old_token != result.session.token:
            self.server.authenticator.sessions.revoke_session(old_token)

        cookie_header = self._build_session_cookie_header(
            result.session.token,
            max_age=self.server.authenticator.config.session_ttl_seconds,
        )
        self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "username": result.session.username,
                "csrfToken": result.session.csrf_token,
            },
            extra_headers=[("Set-Cookie", cookie_header)],
        )

    def _handle_overview(self, session: AdminSession) -> None:
        if self.server.scheduler is not None and hasattr(
            self.server.scheduler, "refresh_schedule_if_external_completed"
        ):
            try:
                self.server.scheduler.refresh_schedule_if_external_completed()
            except Exception:
                logger.debug("[admin] 외부 수집 완료 스케줄 동기화 확인 중 예외를 무시했습니다.", exc_info=True)
        sync_snap = self.server.sync_state.admin_snapshot()
        hist_stats = self.server.history_store.get_overview_stats()

        latest_run = hist_stats.get("latestRun")
        latest_run_status = latest_run.get("status") if latest_run else None
        latest_run_time = (
            (latest_run.get("finishedAt") or latest_run.get("startedAt") or "")
            if latest_run
            else ""
        )
        sync_last_time = sync_snap.get("lastSyncAt") or ""

        in_process_running = bool(
            sync_snap["syncInProgress"]
            or (self.server.scheduler is not None and self.server.scheduler.is_running_locally())
        )
        admin_bundle_op_active = self.server.has_active_admin_bundle_op()
        sync_lock_held = (
            not in_process_running
            and not admin_bundle_op_active
            and self.server.sync_lock_path is not None
            and SyncProcessLock.is_locked(self.server.sync_lock_path)
        )

        # H-1: 외부 CLI 비정상 종료 등으로 프로세스 락이 해제됐는데 DB에 running 회차가 고아 상태로 남은 경우
        # 프로세스 락을 직접 획득한 블록 내부에서만 정리해 TOCTOU 경쟁 조건을 차단한다.
        if (
            latest_run_status == "running"
            and not in_process_running
            and not admin_bundle_op_active
            and not sync_lock_held
            and self.server.sync_lock_path is not None
        ):
            reclaim_lock = SyncProcessLock(self.server.sync_lock_path)
            try:
                reclaim_lock.acquire(retry_attempts=1)
            except SyncAlreadyRunningError:
                sync_lock_held = True
            except OSError:
                pass
            else:
                try:
                    reclaimed = self.server.history_store.mark_interrupted_runs(
                        min_age_seconds=10.0,
                        reason="외부 수집 프로세스가 비정상 종료되어 중단 상태로 자동 정리되었습니다.",
                    )
                finally:
                    reclaim_lock.release()
                if reclaimed > 0:
                    logger.warning(
                        "[admin] 고아 running 수집 회차 %d건을 자동 중단 정리했습니다.",
                        reclaimed,
                    )
                    hist_stats = self.server.history_store.get_overview_stats()
                    latest_run = hist_stats.get("latestRun")
                    latest_run_status = latest_run.get("status") if latest_run else None
                    latest_run_time = (
                        (latest_run.get("finishedAt") or latest_run.get("startedAt") or "")
                        if latest_run
                        else ""
                    )

        effective_in_progress = bool(
            in_process_running or sync_lock_held or latest_run_status == "running"
        )
        sync_snap["syncInProgress"] = effective_in_progress
        sync_snap["adminTaskInProgress"] = admin_bundle_op_active

        latest_run_dt = BackgroundSyncScheduler._parse_kst_datetime(latest_run_time)
        sync_last_dt = BackgroundSyncScheduler._parse_kst_datetime(sync_last_time)
        latest_is_newer_or_equal = (
            (latest_run_dt >= sync_last_dt)
            if (latest_run_dt is not None and sync_last_dt is not None)
            else (latest_run_time >= sync_last_time)
        )

        if effective_in_progress:
            server_status = "running"
        elif sync_snap["lastSyncStatus"] == "failed" or (
            latest_run_status == "failed"
            and (
                sync_snap["lastSyncStatus"] in ("ready", "idle")
                or latest_is_newer_or_equal
            )
        ):
            server_status = "error"
        elif sync_snap["lastSyncStatus"] in ("success", "ready") or latest_run_status in (
            "success",
            "no_change",
        ):
            server_status = "ok"
        else:
            server_status = "idle"

        categories = [
            {"code": c.code, "displayName": c.display_name}
            for c in (*OFFICIAL_CATEGORIES, OTHER_CATEGORY)
        ]
        sigungus = [*JEONNAM_22_SIGUNGU, "전남 외"]

        self._send_json(
            HTTPStatus.OK,
            {
                "serverTime": datetime.now(KST).isoformat(timespec="seconds"),
                "serverStatus": server_status,
                "uptimeSeconds": max(0, int(time.monotonic() - self.server.started_monotonic)),
                "user": {
                    "username": session.username,
                    "csrfToken": session.csrf_token,
                },
                "buildMeta": self.server.build_meta,
                "sync": sync_snap,
                "history": hist_stats,
                "canTriggerSync": self.server.scheduler is not None,
                "canTestNotify": bool(
                    self.server.notifier is not None
                    and not isinstance(self.server.notifier, NoOpNotifier)
                ),
                "canGeocodeRetry": self.server.geocoder_factory is not None,
                "categories": categories,
                "sigungus": sigungus,
                "failReasons": FAIL_REASON_LABELS,
            },
        )

    def _handle_trigger_sync(self, session: AdminSession) -> None:
        if self.server.scheduler is None:
            self._send_json(
                HTTPStatus.SERVICE_UNAVAILABLE,
                {"error": "scheduler_unavailable", "message": "스케줄러가 활성화되어 있지 않습니다."},
            )
            return

        if self.server.scheduler.is_running_locally():
            self._send_json(
                HTTPStatus.CONFLICT,
                {"error": "sync_already_running", "message": "이미 데이터 수집이 진행 중입니다."},
            )
            return

        if self.server.sync_lock_path is not None and SyncProcessLock.is_locked(
            self.server.sync_lock_path
        ):
            self._send_json(
                HTTPStatus.CONFLICT,
                {
                    "error": "sync_already_running",
                    "message": "이미 다른 프로세스(CLI 등)에서 데이터 수집이 진행 중입니다.",
                },
            )
            return

        started = self.server.scheduler.trigger_async(trigger_source="admin")
        if not started:
            self._send_json(
                HTTPStatus.CONFLICT,
                {"error": "sync_already_running", "message": "이미 데이터 수집이 진행 중입니다."},
            )
            return

        logger.info("관리자 대시보드에서 즉시 수집 실행 요청됨 (user=%s)", session.username)
        self._send_json(
            HTTPStatus.ACCEPTED,
            {"ok": True, "message": "백그라운드 즉시 수집을 시작했습니다."},
        )

    def _acquire_bundle_lock(self) -> tuple[Optional[SyncProcessLock], Optional[str]]:
        """수동 좌표 반영·단건 지오코딩 재빌드 전 수집 작업과의 충돌을 방지한다."""
        if (
            self.server.scheduler is not None
            and self.server.scheduler.is_running_locally()
        ) or self.server.sync_state.snapshot().get("syncInProgress"):
            return None, "데이터 수집이 진행 중입니다. 수집이 완료된 후 다시 시도해 주세요."
        if self.server.sync_lock_path is None:
            return None, None
        lock = SyncProcessLock(self.server.sync_lock_path)
        self.server.begin_admin_bundle_op()
        try:
            lock.acquire(retry_attempts=1)
        except SyncAlreadyRunningError:
            self.server.end_admin_bundle_op()
            return None, "다른 수집 프로세스가 실행 중입니다. 완료 후 다시 시도해 주세요."
        except BaseException:
            self.server.end_admin_bundle_op()
            raise
        return lock, None

    def _release_bundle_lock(self, lock: Optional[SyncProcessLock]) -> None:
        if lock is None:
            return
        try:
            lock.release()
        finally:
            self.server.end_admin_bundle_op()

    def _rebuild_bundle_if_configured(self) -> tuple[bool, Optional[str]]:
        """현재 active 사용처 마스터로 정적 번들(stores.json.gz / manifest.json)을 즉시 원자적 재빌드한다."""
        public_dir = self.server.public_dir
        if public_dir is None:
            return False, None
        active_stores = self.server.history_store.list_active_normalized_stores()
        if not active_stores:
            return False, None
        existing_manifest = load_existing_manifest(public_dir)
        source_total = (
            existing_manifest.get("maxSeqNo")
            if isinstance(existing_manifest, dict)
            else None
        )
        artifact = build_atomic_bundle(
            active_stores,
            public_dir,
            source_total_count=source_total if isinstance(source_total, int) else None,
            is_manual_rebuild=True,
        )
        self.server.sync_state.refresh_bundle_manifest(artifact.manifest)
        return True, str(artifact.manifest.get("version") or "")

    def _handle_set_manual_coords(self, session: AdminSession, store_id: str) -> None:
        body = self._read_json_body()
        if body is None:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "invalid_json", "message": "잘못된 요청 형식입니다."},
            )
            return

        raw_lat = body.get("latitude")
        raw_lng = body.get("longitude")
        try:
            lat = float(raw_lat)
            lng = float(raw_lng)
        except (TypeError, ValueError):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "invalid_coordinates", "message": "위도와 경도를 올바른 숫자로 입력해 주세요."},
            )
            return
        if not (math.isfinite(lat) and math.isfinite(lng)):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "invalid_coordinates", "message": "유효한 위도·경도 숫자가 아닙니다."},
            )
            return
        if not (_KOREA_LAT_MIN <= lat <= _KOREA_LAT_MAX and _KOREA_LNG_MIN <= lng <= _KOREA_LNG_MAX):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {
                    "error": "coordinates_out_of_range",
                    "message": (
                        f"대한민국 유효 좌표 범위(위도 {_KOREA_LAT_MIN}~{_KOREA_LAT_MAX}, "
                        f"경도 {_KOREA_LNG_MIN}~{_KOREA_LNG_MAX})를 벗어났습니다."
                    ),
                },
            )
            return

        memo = str(body.get("memo") or "").strip()

        lock, conflict_msg = self._acquire_bundle_lock()
        if conflict_msg is not None:
            self._send_json(
                HTTPStatus.CONFLICT,
                {"error": "sync_in_progress", "message": conflict_msg},
            )
            return

        try:
            detail = self.server.history_store.set_manual_coordinate(
                store_id,
                lat,
                lng,
                memo=memo,
                updated_by=session.username,
            )
            if detail is None:
                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    {"error": "store_not_found", "message": "해당 사용처를 찾을 수 없습니다."},
                )
                return
            is_active = detail["store"]["status"] == "active"
            rebuilt, version = self._rebuild_bundle_if_configured() if is_active else (False, None)
        finally:
            self._release_bundle_lock(lock)

        logger.info(
            "관리자 수동 좌표 저장 완료 (user=%s, store_id=%s, lat=%.6f, lng=%.6f, bundleRebuilt=%s)",
            session.username,
            store_id,
            lat,
            lng,
            rebuilt,
        )
        msg = (
            f"수동 좌표를 저장하고 앱 배포 데이터({version})에 즉시 반영했습니다."
            if rebuilt
            else (
                "수동 좌표를 저장했습니다 (삭제 매장은 앱 배포 제외)."
                if not is_active
                else "수동 좌표를 저장했습니다."
            )
        )
        self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "message": msg,
                "detail": detail,
                "bundleRebuilt": rebuilt,
                "datasetVersion": version,
            },
        )

    def _handle_delete_manual_coords(self, session: AdminSession, store_id: str) -> None:
        lock, conflict_msg = self._acquire_bundle_lock()
        if conflict_msg is not None:
            self._send_json(
                HTTPStatus.CONFLICT,
                {"error": "sync_in_progress", "message": conflict_msg},
            )
            return

        try:
            detail = self.server.history_store.clear_manual_coordinate(store_id)
            if detail is None:
                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    {"error": "store_not_found", "message": "해당 사용처를 찾을 수 없습니다."},
                )
                return
            # 다음 정기 수집에서 기존 잘못된 자동 좌표가 캐시 히트로 부활하지 않도록 캐시 엔트리를 함께 제거한다.
            if self.server.public_dir is not None:
                cache_db_path = (
                    self.server.public_dir.parent / "cache" / DEFAULT_GEOCODE_CACHE_DB_NAME
                )
                if cache_db_path.is_file():
                    try:
                        store_info = detail.get("store") or {}
                        cache_key = (
                            f"{store_info.get('sigungu', '')}|"
                            f"{store_info.get('address', '')}|"
                            f"{store_info.get('name', '')}"
                        )
                        cache = GeocodeCache(cache_db_path, preload=False)
                        cache.delete(cache_key)
                        cache.save()
                    except Exception:
                        logger.debug(
                            "[admin] 수동 좌표 해제 시 지오코딩 캐시 정리 중 예외를 무시했습니다.",
                            exc_info=True,
                        )
            is_active = detail["store"]["status"] == "active"
            rebuilt, version = self._rebuild_bundle_if_configured() if is_active else (False, None)
        finally:
            self._release_bundle_lock(lock)

        logger.info(
            "관리자 수동 좌표 해제 완료 (user=%s, store_id=%s, bundleRebuilt=%s)",
            session.username,
            store_id,
            rebuilt,
        )
        msg = (
            f"수동 좌표 지정을 해제하고 앱 배포 데이터({version})을 갱신했습니다."
            if rebuilt
            else (
                "수동 좌표 지정을 해제했습니다 (삭제 매장은 앱 배포 제외)."
                if not is_active
                else "수동 좌표 지정을 해제했습니다."
            )
        )
        self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "message": msg,
                "detail": detail,
                "bundleRebuilt": rebuilt,
                "datasetVersion": version,
            },
        )

    def _handle_geocode_retry(self, session: AdminSession, store_id: str) -> None:
        body = self._read_json_body()
        if body is None:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "invalid_json", "message": "잘못된 요청 형식입니다."},
            )
            return

        if self.server.geocoder_factory is None:
            self._send_json(
                HTTPStatus.SERVICE_UNAVAILABLE,
                {
                    "error": "geocoder_unavailable",
                    "message": "단건 지오코딩 재시도 기능이 활성화되어 있지 않습니다.",
                },
            )
            return

        store = self.server.history_store.get_normalized_store(store_id)
        if store is None:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                {"error": "store_not_found", "message": "해당 사용처를 찾을 수 없습니다."},
            )
            return

        custom_query = str(body.get("customQuery") or "").strip()
        should_apply = bool(body.get("apply", True))
        allow_overwrite_manual = bool(body.get("allowOverwriteManual", True))
        had_manual_before = (
            self.server.history_store.get_manual_coordinate(store_id) is not None
        )

        geocoder: Optional[StoreGeocoder] = None
        try:
            geocoder = self.server.geocoder_factory()
            if custom_query:
                result, api_calls = geocoder.geocode_custom_query(store, custom_query)
            else:
                result, api_calls = geocoder.geocode_store(store)
        except GeocoderAuthError as exc:
            self._send_json(
                HTTPStatus.BAD_GATEWAY,
                {"error": "geocoder_auth_error", "message": f"지오코딩 API 인증 오류: {exc}"},
            )
            return
        except GeocoderQuotaError as exc:
            self._send_json(
                HTTPStatus.TOO_MANY_REQUESTS,
                {"error": "geocoder_quota_error", "message": f"지오코딩 API 호출 한도 초과: {exc}"},
            )
            return
        except InterruptedError:
            self._send_json(
                HTTPStatus.SERVICE_UNAVAILABLE,
                {"error": "server_shutting_down", "message": "서버 종료 요청으로 지오코딩이 중단되었습니다."},
            )
            return
        except (GeocoderTransientError, GeocoderError) as exc:
            self._send_json(
                HTTPStatus.BAD_GATEWAY,
                {"error": "geocoder_error", "message": f"지오코딩 처리 오류: {exc}"},
            )
            return
        finally:
            if geocoder is not None:
                try:
                    geocoder.client.close()
                except Exception:
                    pass

        matched = result.latitude is not None and result.longitude is not None
        applied = False
        rebuilt = False
        is_active = True
        version: Optional[str] = None
        detail: Optional[dict] = None

        if matched and should_apply:
            lock, conflict_msg = self._acquire_bundle_lock()
            if conflict_msg is not None:
                self._send_json(
                    HTTPStatus.CONFLICT,
                    {"error": "sync_in_progress", "message": conflict_msg},
                )
                return
            try:
                current_store = self.server.history_store.get_normalized_store(store_id)
                if current_store is None:
                    self._send_json(
                        HTTPStatus.NOT_FOUND,
                        {"error": "store_not_found", "message": "해당 사용처를 찾을 수 없습니다."},
                    )
                    return
                if current_store.sigungu != store.sigungu or current_store.address != store.address:
                    self._send_json(
                        HTTPStatus.CONFLICT,
                        {
                            "error": "store_changed",
                            "message": "지오코딩 도중 사용처 주소가 변경되었습니다. 다시 시도해 주세요.",
                        },
                    )
                    return
                current_manual = self.server.history_store.get_manual_coordinate(store_id)
                if current_manual is not None and (not allow_overwrite_manual or not had_manual_before):
                    self._send_json(
                        HTTPStatus.CONFLICT,
                        {
                            "error": "manual_coord_conflict",
                            "message": "지오코딩 도중 수동 좌표가 지정되었습니다. 새로고침 후 다시 확인해 주세요.",
                        },
                    )
                    return

                detail = self.server.history_store.apply_single_geocode_result(store_id, result)
                if detail is not None:
                    is_active = detail["store"]["status"] == "active"
                try:
                    cache_key = geocoder._cache_key(current_store)
                    geocoder.cache.put(cache_key, result)
                    geocoder.cache.save()
                except Exception:
                    logger.debug("[admin] 단건 지오코딩 캐시 반영 중 예외를 무시했습니다.", exc_info=True)
                if is_active:
                    rebuilt, version = self._rebuild_bundle_if_configured()
                applied = True
            finally:
                self._release_bundle_lock(lock)

        logger.info(
            "관리자 단건 지오코딩 실행 (user=%s, store_id=%s, custom=%s, matched=%s, applied=%s, apiCalls=%d)",
            session.username,
            store_id,
            bool(custom_query),
            matched,
            applied,
            api_calls,
        )

        rcode = result.fail_reason_code
        self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "matched": matched,
                "applied": applied,
                "apiCalls": api_calls,
                "latitude": result.latitude,
                "longitude": result.longitude,
                "stage": result.stage,
                "matchedQuery": result.matched_query,
                "reasonCode": rcode,
                "reasonLabel": FAIL_REASON_LABELS.get(rcode, rcode) if rcode else None,
                "reasonDetail": result.fail_reason_detail,
                "attemptedQueries": list(result.attempted_queries),
                "detail": detail,
                "bundleRebuilt": rebuilt,
                "datasetVersion": version,
                "message": (
                    (
                        f"좌표를 찾아 앱 배포 데이터({version})에 즉시 반영했습니다."
                        if rebuilt
                        else (
                            "좌표를 이력 DB에 반영했습니다 (삭제 매장은 앱 배포 제외)."
                            if not is_active
                            else "좌표를 찾아 즉시 반영했습니다."
                        )
                    )
                    if applied
                    else (
                        "좌표를 찾았습니다."
                        if matched
                        else (result.fail_reason_detail or "일치하는 좌표를 찾지 못했습니다.")
                    )
                ),
            },
        )

    def _handle_geocode_retry_batch(self, session: AdminSession) -> None:
        """선택된 다건 사용처에 대해 락 1회 획득·순차 지오코딩 후 번들을 1회만 원자적 재빌드한다."""
        body = self._read_json_body()
        if body is None:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "invalid_json", "message": "잘못된 요청 형식입니다."},
            )
            return

        if self.server.geocoder_factory is None:
            self._send_json(
                HTTPStatus.SERVICE_UNAVAILABLE,
                {
                    "error": "geocoder_unavailable",
                    "message": "단건 지오코딩 재시도 기능이 활성화되어 있지 않습니다.",
                },
            )
            return

        raw_ids = body.get("storeIds")
        if not isinstance(raw_ids, list):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "invalid_store_ids", "message": "storeIds 배열을 전달해 주세요."},
            )
            return

        # 공백 제거 및 순서 보존 중복 제거
        store_ids: list[str] = []
        seen: set[str] = set()
        for x in raw_ids:
            sid = str(x or "").strip()
            if not sid or sid in seen:
                continue
            seen.add(sid)
            store_ids.append(sid)

        if not store_ids:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "empty_store_ids", "message": "재시도할 사용처를 1건 이상 선택해 주세요."},
            )
            return
        max_batch = 50
        if len(store_ids) > max_batch:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {
                    "error": "batch_too_large",
                    "message": f"한 번에 최대 {max_batch}건까지 일괄 재시도할 수 있습니다.",
                },
            )
            return

        geocoder: Optional[StoreGeocoder] = None
        items: list[dict] = []
        matched_results: list[tuple[int, str, object, object]] = []
        succeeded = 0
        failed = 0
        total_api_calls = 0
        aborted_reason: Optional[str] = None
        cache_dirty = False
        rebuilt = False
        version: Optional[str] = None
        lock: Optional[SyncProcessLock] = None
        error_response: Optional[tuple[HTTPStatus, dict]] = None

        try:
            # 1단계: 락 없이 대상 매장 스냅샷 조회 및 외부 지오코딩 API 호출 수행
            geocoder = self.server.geocoder_factory()
            manual_coords_map = self.server.history_store.get_manual_coordinates_map()
            stores_map = self.server.history_store.get_normalized_stores_with_status(store_ids)
            for store_id in store_ids:
                store_entry = stores_map.get(store_id)
                if store_entry is None:
                    failed += 1
                    items.append(
                        {
                            "storeId": store_id,
                            "name": store_id,
                            "ok": False,
                            "reasonCode": "store_not_found",
                            "reasonLabel": "대상 없음",
                            "reasonDetail": "해당 사용처를 찾을 수 없습니다.",
                        }
                    )
                    continue

                store, store_status = store_entry
                if store_status == "deleted":
                    failed += 1
                    items.append(
                        {
                            "storeId": store_id,
                            "name": store.name,
                            "ok": False,
                            "reasonCode": "store_deleted",
                            "reasonLabel": "삭제됨",
                            "reasonDetail": "삭제된 사용처는 일괄 재시도 대상에서 제외됩니다.",
                        }
                    )
                    continue

                if store_id in manual_coords_map:
                    failed += 1
                    items.append(
                        {
                            "storeId": store_id,
                            "name": store.name,
                            "ok": False,
                            "reasonCode": "manual_locked",
                            "reasonLabel": "수동 지정 보호",
                            "reasonDetail": "수동 좌표가 고정된 사용처입니다. 변경하려면 상세 화면에서 직접 수정하거나 해제하세요.",
                        }
                    )
                    continue

                if aborted_reason is not None:
                    failed += 1
                    items.append(
                        {
                            "storeId": store_id,
                            "name": store.name,
                            "ok": False,
                            "reasonCode": "aborted",
                            "reasonLabel": "중단됨",
                            "reasonDetail": aborted_reason,
                        }
                    )
                    continue

                try:
                    result, api_calls = geocoder.geocode_store(store)
                    total_api_calls += api_calls
                except InterruptedError:
                    aborted_reason = "서버 종료 요청으로 일괄 재시도가 중단되었습니다."
                    failed += 1
                    items.append(
                        {
                            "storeId": store_id,
                            "name": store.name,
                            "ok": False,
                            "reasonCode": "aborted",
                            "reasonLabel": "중단됨",
                            "reasonDetail": aborted_reason,
                        }
                    )
                    continue
                except (GeocoderAuthError, GeocoderQuotaError) as exc:
                    aborted_reason = f"지오코딩 API 중단({exc})"
                    failed += 1
                    items.append(
                        {
                            "storeId": store_id,
                            "name": store.name,
                            "ok": False,
                            "reasonCode": "api_aborted",
                            "reasonLabel": "API 중단",
                            "reasonDetail": str(exc),
                        }
                    )
                    continue
                except (GeocoderTransientError, GeocoderError) as exc:
                    failed += 1
                    items.append(
                        {
                            "storeId": store_id,
                            "name": store.name,
                            "ok": False,
                            "reasonCode": FAIL_REASON_TRANSIENT_ERROR,
                            "reasonLabel": FAIL_REASON_LABELS.get(
                                FAIL_REASON_TRANSIENT_ERROR, "API 일시 오류"
                            ),
                            "reasonDetail": str(exc),
                        }
                    )
                    continue

                matched = result.latitude is not None and result.longitude is not None
                if matched:
                    item_idx = len(items)
                    items.append(
                        {
                            "storeId": store_id,
                            "name": store.name,
                            "ok": True,
                            "latitude": result.latitude,
                            "longitude": result.longitude,
                            "stage": result.stage,
                            "reasonCode": None,
                            "reasonLabel": None,
                            "reasonDetail": "",
                        }
                    )
                    matched_results.append((item_idx, store_id, store, result))
                else:
                    rcode = result.fail_reason_code
                    failed += 1
                    items.append(
                        {
                            "storeId": store_id,
                            "name": store.name,
                            "ok": False,
                            "reasonCode": rcode,
                            "reasonLabel": FAIL_REASON_LABELS.get(rcode, rcode) if rcode else None,
                            "reasonDetail": result.fail_reason_detail or "일치하는 좌표를 찾지 못했습니다.",
                        }
                    )

            # 2단계: 성공 건이 있을 때만 번들 락을 짧게 획득해 변경 여부 재검증 후 DB·캐시·번들 1회 반영
            if matched_results:
                lock, conflict_msg = self._acquire_bundle_lock()
                if conflict_msg is not None:
                    error_response = (
                        HTTPStatus.CONFLICT,
                        {"error": "sync_in_progress", "message": conflict_msg},
                    )
                else:
                    latest_manual_map = self.server.history_store.get_manual_coordinates_map()
                    latest_stores_map = self.server.history_store.get_normalized_stores_with_status(
                        [sid for _, sid, _, _ in matched_results]
                    )
                    batch_to_apply: list[tuple[str, object]] = []
                    applied_stores: list[tuple[object, object]] = []
                    for item_idx, store_id, orig_store, result in matched_results:
                        latest_entry = latest_stores_map.get(store_id)
                        if latest_entry is None:
                            failed += 1
                            items[item_idx] = {
                                "storeId": store_id,
                                "name": orig_store.name,
                                "ok": False,
                                "reasonCode": "store_not_found",
                                "reasonLabel": "대상 없음",
                                "reasonDetail": "지오코딩 도중 해당 사용처가 제거되었습니다.",
                            }
                            continue
                        latest_store, latest_status = latest_entry
                        if latest_status == "deleted":
                            failed += 1
                            items[item_idx] = {
                                "storeId": store_id,
                                "name": latest_store.name,
                                "ok": False,
                                "reasonCode": "store_deleted",
                                "reasonLabel": "삭제됨",
                                "reasonDetail": "지오코딩 도중 삭제 상태로 변경되었습니다.",
                            }
                            continue
                        if store_id in latest_manual_map:
                            failed += 1
                            items[item_idx] = {
                                "storeId": store_id,
                                "name": latest_store.name,
                                "ok": False,
                                "reasonCode": "manual_locked",
                                "reasonLabel": "수동 지정 보호",
                                "reasonDetail": "지오코딩 도중 수동 좌표가 지정되어 반영을 건너뛰었습니다.",
                            }
                            continue
                        if (
                            latest_store.sigungu != orig_store.sigungu
                            or latest_store.address != orig_store.address
                        ):
                            failed += 1
                            items[item_idx] = {
                                "storeId": store_id,
                                "name": latest_store.name,
                                "ok": False,
                                "reasonCode": "store_changed",
                                "reasonLabel": "주소 변경됨",
                                "reasonDetail": "지오코딩 도중 사용처 주소가 변경되어 반영을 건너뛰었습니다.",
                            }
                            continue

                        batch_to_apply.append((store_id, result))
                        applied_stores.append((latest_store, result))

                    if batch_to_apply:
                        succeeded = self.server.history_store.apply_batch_geocode_results(
                            batch_to_apply  # type: ignore[arg-type]
                        )
                        for latest_store, result in applied_stores:
                            try:
                                cache_key = geocoder._cache_key(latest_store)  # type: ignore[arg-type]
                                geocoder.cache.put(cache_key, result)  # type: ignore[arg-type]
                                cache_dirty = True
                            except Exception:
                                logger.debug(
                                    "[admin] 일괄 지오코딩 캐시 반영 중 예외를 무시했습니다.",
                                    exc_info=True,
                                )

                    if cache_dirty:
                        try:
                            geocoder.cache.save()
                        except Exception:
                            logger.debug("[admin] 일괄 지오코딩 캐시 저장 중 예외를 무시했습니다.", exc_info=True)
                    if succeeded > 0:
                        rebuilt, version = self._rebuild_bundle_if_configured()
        except GeocoderAuthError as exc:
            error_response = (
                HTTPStatus.BAD_GATEWAY,
                {"error": "geocoder_auth_error", "message": f"지오코딩 API 인증 오류: {exc}"},
            )
        except GeocoderQuotaError as exc:
            error_response = (
                HTTPStatus.TOO_MANY_REQUESTS,
                {"error": "geocoder_quota_error", "message": f"지오코딩 API 호출 한도 초과: {exc}"},
            )
        except (GeocoderTransientError, GeocoderError) as exc:
            error_response = (
                HTTPStatus.BAD_GATEWAY,
                {"error": "geocoder_error", "message": f"지오코딩 초기화/처리 오류: {exc}"},
            )
        finally:
            if geocoder is not None:
                try:
                    geocoder.client.close()
                except Exception:
                    pass
            self._release_bundle_lock(lock)

        if error_response is not None:
            self._send_json(error_response[0], error_response[1])
            return

        logger.info(
            "관리자 지오코딩 일괄 재시도 완료 (user=%s, total=%d, succeeded=%d, failed=%d, apiCalls=%d, bundleRebuilt=%s)",
            session.username,
            len(store_ids),
            succeeded,
            failed,
            total_api_calls,
            rebuilt,
        )

        msg = (
            f"일괄 재시도 완료: 성공 {succeeded}건 · 실패 {failed}건"
            + (f" (앱 배포 데이터 {version} 반영)" if rebuilt else "")
        )
        if aborted_reason:
            msg = f"{msg} — {aborted_reason}"

        self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "total": len(store_ids),
                "succeeded": succeeded,
                "failed": failed,
                "apiCalls": total_api_calls,
                "bundleRebuilt": rebuilt,
                "datasetVersion": version,
                "abortedReason": aborted_reason,
                "items": items,
                "message": msg,
            },
        )

    def _handle_notify_test(self, session: AdminSession) -> None:
        notifier = self.server.notifier
        if notifier is None or isinstance(notifier, NoOpNotifier):
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {
                    "error": "notifier_not_configured",
                    "message": "NOTIFY_API_URL / NOTIFY_APP_KEY가 설정되지 않아 알림 테스트를 보낼 수 없습니다.",
                },
            )
            return

        now_mono = time.monotonic()
        with self.server._notify_test_lock:
            elapsed = now_mono - self.server._last_notify_test_monotonic
            cooldown = self.server.notify_test_cooldown_seconds
            if self.server._last_notify_test_monotonic > 0 and elapsed < cooldown:
                retry_after = max(1, int(math.ceil(cooldown - elapsed)))
                self._send_json(
                    HTTPStatus.TOO_MANY_REQUESTS,
                    {
                        "error": "cooldown_active",
                        "message": f"테스트 알림은 {retry_after}초 후에 다시 보낼 수 있습니다.",
                        "retryAfterSeconds": retry_after,
                    },
                    extra_headers=[("Retry-After", str(retry_after))],
                )
                return
            self.server._last_notify_test_monotonic = now_mono

        now_str = datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S")
        version = str(self.server.build_meta.get("version") or "dev")
        test_msg = (
            f"[전남학생교육수당 관리자 테스트 알림]\n"
            f"요청자: {session.username}\n"
            f"시각: {now_str} (KST)\n"
            f"서버 버전: {version}"
        )
        ok = False
        try:
            ok = bool(notifier.notify(test_msg))
        except Exception as exc:
            logger.warning("[admin] 테스트 알림 발송 중 예외: %s", exc)
            ok = False

        if not ok:
            self._send_json(
                HTTPStatus.BAD_GATEWAY,
                {
                    "ok": False,
                    "error": "notify_send_failed",
                    "message": "notify-server 전송에 실패했습니다. 서버 로그와 NOTIFY_API_URL 설정을 확인해 주세요.",
                },
            )
            return

        logger.info("관리자 테스트 알림 발송 성공 (user=%s)", session.username)
        self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "message": "텔레그램 테스트 알림을 정상 발송했습니다.",
            },
        )

    def _stream_csv_response(self, filename: str, chunks) -> None:
        headers_sent = False
        try:
            req_ver = str(getattr(self, "request_version", "HTTP/1.1") or "HTTP/1.1")
            use_chunked = req_ver >= "HTTP/1.1"
            if not use_chunked:
                self.close_connection = True
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            if use_chunked:
                self.send_header("Transfer-Encoding", "chunked")
            if self.close_connection:
                self.send_header("Connection", "close")
            self._send_common_security_headers()
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.end_headers()
            headers_sent = True

            for chunk in chunks:
                if not chunk:
                    continue
                if use_chunked:
                    self.wfile.write(f"{len(chunk):x}\r\n".encode("ascii"))
                    self.wfile.write(chunk)
                    self.wfile.write(b"\r\n")
                else:
                    self.wfile.write(chunk)
            if use_chunked:
                self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()
        except Exception:
            if headers_sent:
                self.close_connection = True
            raise

    def _handle_export_stores_csv(self, params: dict[str, list[str]]) -> None:
        """현재 필터·정렬 기준 전체 사용처 CSV를 chunked 스트리밍으로 내보낸다."""
        date_tag = datetime.now(KST).strftime("%Y%m%d")
        fname = f"edumap_stores_{date_tag}.csv"
        with self.server.history_store.open_stores_csv_stream(
            q=self._query_str(params, "q"),
            status=self._query_str(params, "status"),
            sigungu=self._query_str(params, "sigungu"),
            category=self._query_str(params, "category"),
            geocode_status=self._query_str(params, "geocode_status"),
            sort=self._query_str(params, "sort"),
        ) as chunks:
            self._stream_csv_response(fname, chunks)

    def _handle_export_failures_csv(self, params: dict[str, list[str]]) -> None:
        """지오코딩 실패 CSV를 HTTP/1.1 chunked 스트리밍으로 전송해 대용량 내보내기 시 메모리 피크를 억제한다."""
        exclude_online = (self._query_str(params, "exclude_online_url") or "").lower() in (
            "1",
            "true",
            "yes",
        )
        with self.server.history_store.open_geocode_failures_csv_stream(
            run_id=self._query_opt_int(params, "run_id"),
            reason_code=self._query_str(params, "reason_code"),
            sigungu=self._query_str(params, "sigungu"),
            q=self._query_str(params, "q"),
            exclude_online_url=exclude_online,
        ) as (target_run_id, chunks):
            fname = (
                f"geocode_failures_run_{target_run_id}.csv"
                if target_run_id is not None
                else "geocode_failures.csv"
            )
            self._stream_csv_response(fname, chunks)

    def _resolve_safe_log_file(self, filename: Optional[str]) -> Optional[Path]:
        if not filename or not _SAFE_LOG_FILENAME_RE.match(filename):
            return None
        if "/" in filename or "\\" in filename or ".." in filename:
            return None
        base_dir = self.server.log_dir.resolve()
        candidate = (base_dir / filename).resolve()
        try:
            candidate.relative_to(base_dir)
        except ValueError:
            return None
        if not candidate.is_file():
            return None
        return candidate

    def _handle_list_logs(self) -> None:
        log_dir = self.server.log_dir
        files: list[dict] = []
        if log_dir.is_dir():
            for entry in log_dir.iterdir():
                resolved = self._resolve_safe_log_file(entry.name)
                if resolved is None:
                    continue
                try:
                    st = resolved.stat()
                except OSError:
                    continue
                is_active = entry.name.endswith(".log")
                is_error = bool(_ERROR_LOG_FILENAME_RE.search(entry.name))
                files.append(
                    {
                        "name": entry.name,
                        "size": st.st_size,
                        "modifiedAt": datetime.fromtimestamp(st.st_mtime, tz=KST).isoformat(
                            timespec="seconds"
                        ),
                        "isActive": is_active,
                        "isError": is_error,
                    }
                )
        # 활성 로그 파일 우선순위 정렬:
        # 1) <app>.log  2) <app>.error.log  3) <app>.cli.log  4) <app>.cli-error.log  5) 기타 활성 로그
        app_name = str(self.server.build_meta.get("appName") or "jeonnam-edumap-server")
        priority_map = {
            f"{app_name}.log": 0,
            f"{app_name}.error.log": 1,
            f"{app_name}.cli.log": 2,
            f"{app_name}.cli-error.log": 3,
        }
        active_files = sorted(
            [f for f in files if f["isActive"]],
            key=lambda f: (priority_map.get(f["name"], 4), 1 if f["isError"] else 0, f["name"]),
        )
        rotated_files = sorted(
            [f for f in files if not f["isActive"]],
            key=lambda f: f["modifiedAt"],
            reverse=True,
        )
        self._send_json(
            HTTPStatus.OK,
            {
                "files": [*active_files, *rotated_files],
            },
        )

    @staticmethod
    def _read_log_tail_lines(
        fp,
        file_size: int,
        max_lines: int,
        *,
        max_scan_bytes: int = _MAX_LOG_SEARCH_BYTES,
    ) -> tuple[list[str], Optional[int], Optional[int], bool]:
        """키워드 필터가 없는 조회 시 파일 끝에서 역방향 청크 읽기로 최근 max_lines줄을 O(1)에 추출한다.

        M-8: 개행이 없는 초거대 비정상 로그 파일의 OOM을 막기 위해 최대 스캔 바이트 상한(max_scan_bytes)을 적용한다.
        반환: (lines, total_lines, matched_lines, tail_scanned_only)
        파일 시작점(offset=0)까지 도달한 경우에는 정확한 total_lines/matched_lines를 함께 반환한다.
        """
        if file_size <= 0:
            return [], 0, 0, False

        scan_limit = max(_LOG_TAIL_CHUNK_BYTES, int(max_scan_bytes))
        pos = file_size
        scanned_bytes = 0
        chunks: list[bytes] = []
        newline_count = 0
        # 파일 중간에서 멈출 경우 첫 불완전 줄을 제거해야 하므로 max_lines + 1개 개행이 모일 때까지 역방향 스캔
        while pos > 0 and newline_count <= max_lines and scanned_bytes < scan_limit:
            read_size = min(_LOG_TAIL_CHUNK_BYTES, pos, scan_limit - scanned_bytes)
            pos -= read_size
            fp.seek(pos)
            chunk = fp.read(read_size)
            if not chunk:
                break
            chunks.append(chunk)
            scanned_bytes += len(chunk)
            newline_count += chunk.count(b"\n")

        raw = b"".join(reversed(chunks))
        tail_scanned_only = pos > 0
        if tail_scanned_only:
            # UTF-8에서 0x0A(\n)는 멀티바이트 시퀀스 내부에 등장하지 않으므로 바이트 경계 절단이 안전함
            first_nl = raw.find(b"\n")
            if first_nl != -1:
                raw = raw[first_nl + 1 :]
            else:
                # 개행이 전혀 없는 초거대 단일 행일 때도 말미 일부를 안전하게 표시
                raw = raw[-4096:]

        raw_lines = raw.split(b"\n")
        if raw_lines and raw_lines[-1] == b"":
            raw_lines.pop()

        decoded_lines = [
            line.decode("utf-8", errors="replace").rstrip("\r")
            for line in raw_lines
        ]
        if tail_scanned_only:
            return decoded_lines[-max_lines:], None, None, True

        total = len(decoded_lines)
        return decoded_lines[-max_lines:], total, total, False

    def _handle_read_log(self, params: dict[str, list[str]]) -> None:
        filename = self._query_str(params, "file")
        target = self._resolve_safe_log_file(filename)
        if target is None:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "log_file_not_found"})
            return

        max_lines = self._query_int(params, "lines", 200, minimum=10, maximum=2000)
        keyword = (self._query_str(params, "q") or "").lower()
        level_filter = (self._query_str(params, "level") or "all").strip().lower()
        if level_filter not in ("all", "warn", "error"):
            level_filter = "all"
        level_re = (
            _LOG_ERROR_LINE_RE
            if level_filter == "error"
            else (_LOG_WARN_LINE_RE if level_filter == "warn" else None)
        )

        lines: list[str]
        total_lines: Optional[int]
        matched_total: Optional[int]
        tail_scanned_only = False
        try:
            if not keyword and level_re is None:
                with target.open("rb") as fp:
                    st = os.fstat(fp.fileno())
                    lines, total_lines, matched_total, tail_scanned_only = (
                        self._read_log_tail_lines(fp, st.st_size, max_lines)
                    )
            else:
                matched: deque[str] = deque(maxlen=max_lines)
                scanned_total = 0
                scanned_matched = 0
                in_level_match = False
                with target.open("rb") as fp:
                    st = os.fstat(fp.fileno())
                    if st.st_size > _MAX_LOG_SEARCH_BYTES:
                        tail_scanned_only = True
                        fp.seek(st.st_size - _MAX_LOG_SEARCH_BYTES)
                        # 바이트 경계 중간 행을 건너뛰어 UTF-8 디코딩 깨짐 방지
                        fp.readline()
                    for raw_bytes in fp:
                        scanned_total += 1
                        line = raw_bytes.decode("utf-8", errors="replace").rstrip("\r\n")
                        if level_re is not None:
                            if _LOG_ENTRY_START_RE.match(line):
                                in_level_match = bool(level_re.search(line))
                            elif not in_level_match and level_re.search(line):
                                in_level_match = True
                            if not in_level_match:
                                continue
                        if keyword and keyword not in line.lower():
                            continue
                        scanned_matched += 1
                        matched.append(line)
                lines = list(matched)
                total_lines = None if tail_scanned_only else scanned_total
                matched_total = None if tail_scanned_only else scanned_matched
        except OSError as exc:
            logger.warning("[admin] 로그 파일 읽기 실패 (%s): %s", target.name, exc)
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": "log_read_failed", "message": "로그 파일을 읽는 중 오류가 발생했습니다."},
            )
            return

        self._send_json(
            HTTPStatus.OK,
            {
                "file": target.name,
                "size": st.st_size,
                "modifiedAt": datetime.fromtimestamp(st.st_mtime, tz=KST).isoformat(
                    timespec="seconds"
                ),
                "totalLines": total_lines,
                "matchedLines": matched_total,
                "returnedLines": len(lines),
                "tailScannedOnly": tail_scanned_only,
                "lines": lines,
            },
        )

    def _handle_download_log(self, params: dict[str, list[str]]) -> None:
        filename = self._query_str(params, "file")
        target = self._resolve_safe_log_file(filename)
        if target is None:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "log_file_not_found"})
            return
        headers_sent = False
        try:
            with target.open("rb") as fp:
                file_size = os.fstat(fp.fileno()).st_size
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(file_size))
                if self.close_connection:
                    self.send_header("Connection", "close")
                self._send_common_security_headers()
                self.send_header(
                    "Content-Disposition",
                    f'attachment; filename="{target.name}"',
                )
                self.end_headers()
                headers_sent = True

                # 활성 로그에 추가 쓰기가 발생해도 Content-Length를 초과 전송하지 않도록 정확히 file_size까지만 복사
                remaining = file_size
                while remaining > 0:
                    chunk = fp.read(min(65536, remaining))
                    if not chunk:
                        self.close_connection = True
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except OSError as exc:
            logger.warning("[admin] 로그 다운로드 실패 (%s): %s", target.name, exc)
            if headers_sent:
                self.close_connection = True
            else:
                status = (
                    HTTPStatus.NOT_FOUND
                    if isinstance(exc, FileNotFoundError)
                    else HTTPStatus.INTERNAL_SERVER_ERROR
                )
                err_code = "log_file_not_found" if status == HTTPStatus.NOT_FOUND else "log_download_failed"
                err_msg = (
                    "요청한 로그 파일을 찾을 수 없습니다."
                    if status == HTTPStatus.NOT_FOUND
                    else "로그 파일을 다운로드하는 중 오류가 발생했습니다."
                )
                self._send_json(status, {"error": err_code, "message": err_msg})
