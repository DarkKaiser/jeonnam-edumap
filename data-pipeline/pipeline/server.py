"""라즈베리파이 단일 컨테이너용 초경량 HTTP 정적 번들·헬스체크 서버."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import signal
import socket
import stat
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

from pipeline.admin_auth import AdminAuthenticator, load_admin_auth_config_from_env
from pipeline.admin_server import AdminHTTPServer
from pipeline.builder import DATA_FILE_NAME, MANIFEST_FILE_NAME
from pipeline.geocoder import (
    DEFAULT_GEOCODE_CACHE_DB_NAME,
    BaseGeocoderClient,
    GeocodeCache,
    KakaoGeocoderClient,
    NaverGeocoderClient,
    NoOpGeocoderClient,
    StoreGeocoder,
)
from pipeline.history_store import HistoryStore
from pipeline.jge_fetcher import JgeFetcher
from pipeline.logging_config import configure_logging
from pipeline.notifier import BaseNotifier, NoOpNotifier, create_notifier_from_env
from pipeline.scheduler import (
    BackgroundSyncScheduler,
    SyncAlreadyRunningError,
    SyncProcessLock,
    SyncState,
    execute_sync,
    load_min_retention_ratio_from_env,
)

logger = logging.getLogger(__name__)

DEFAULT_MAX_WORKERS = 32
_BUSY_503_RESPONSE = (
    b"HTTP/1.1 503 Service Unavailable\r\n"
    b"Content-Type: application/json; charset=utf-8\r\n"
    b"Content-Length: 25\r\n"
    b"Retry-After: 5\r\n"
    b"Connection: close\r\n"
    b"Cache-Control: no-cache\r\n"
    b"X-Content-Type-Options: nosniff\r\n\r\n"
    b'{"error":"server_busy"}\r\n'
)


class EduMapHTTPServer(ThreadingHTTPServer):
    """정적 파일 디렉토리·동기화 상태·빌드 메타데이터·알림 클라이언트를 보유한 HTTP 서버."""

    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = 64

    def __init__(
        self,
        server_address: tuple[str, int],
        public_dir: Path,
        sync_state: SyncState,
        build_meta: dict,
        notifier: Optional[BaseNotifier] = None,
        max_workers: int = DEFAULT_MAX_WORKERS,
    ) -> None:
        self.public_dir = public_dir
        self.sync_state = sync_state
        self.build_meta = build_meta
        self.notifier = notifier or NoOpNotifier()
        self.max_workers = max(1, int(max_workers))
        self._worker_semaphore = threading.BoundedSemaphore(self.max_workers)
        self._reject_semaphore = threading.BoundedSemaphore(16)
        self._active_workers_lock = threading.Lock()
        self._active_workers = 0
        self._etag_lock = threading.Lock()
        # key(path str) -> (st_ino, st_mtime_ns, st_size, etag)
        self._etag_cache: dict[str, tuple[int, int, int, str]] = {}
        self._error_notify_lock = threading.Lock()
        # key((path, exc_type)) -> last_notified_monotonic
        self._error_notify_last: dict[tuple[str, str], float] = {}
        super().__init__(server_address, EduMapRequestHandler)

    def should_close_keepalive(self) -> bool:
        """활성 워커가 절반 이상 점유 중이면 유휴 Keep-Alive 고갈을 막기 위해 연결을 즉시 닫도록 지시한다."""
        if self.max_workers <= 1:
            return False
        with self._active_workers_lock:
            return self._active_workers * 2 >= self.max_workers

    def _send_busy_503_and_close(self, request) -> None:
        """M-7: 별도 경량 거절 스레드에서 요청 헤더를 최대 20ms 드레인 후 503과 SHUT_WR을 전송해 메인 루프 블로킹과 TCP RST를 모두 방지한다."""
        try:
            request.settimeout(0.02)
            try:
                request.recv(4096)
            except OSError:
                pass
            request.sendall(_BUSY_503_RESPONSE)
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
            threading.Thread(target=_runner, name="edumap-busy-503", daemon=True).start()
        except Exception:
            self._reject_semaphore.release()
            self.close_request(request)

    def process_request(self, request, client_address) -> None:
        """동시 처리 스레드 상한을 제한해 연결 폭주·Slowloris 시 OOM을 방지한다."""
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

    def notify_error_with_cooldown(
        self,
        key: tuple[str, str],
        message: str,
        *,
        cooldown_seconds: float = 60.0,
    ) -> bool:
        """동일 경로/예외의 5xx 연쇄 발생 시 텔레그램 알림 폭주를 막기 위해 쿨다운을 적용한다."""
        now = time.monotonic()
        with self._error_notify_lock:
            last = self._error_notify_last.get(key)
            if last is not None and (now - last) < cooldown_seconds:
                return False
            self._error_notify_last[key] = now
            if len(self._error_notify_last) > 256:
                cutoff = now - cooldown_seconds
                self._error_notify_last = {
                    k: v for k, v in self._error_notify_last.items() if v >= cutoff
                }
        self.notifier.notify_error_async(message)
        return True

    def get_file_etag_from_fp(
        self,
        file_path: Path,
        fp,
        st_mtime_ns: int,
        st_size: int,
        st_ino: int = 0,
    ) -> str:
        """이미 열린 파일 디스크립터와 (ino, mtime_ns, size) 기준으로 ETag를 캐싱·계산해 TOCTOU를 제거한다."""
        key = str(file_path)
        with self._etag_lock:
            cached = self._etag_cache.get(key)
            if (
                cached is not None
                and cached[0] == st_ino
                and cached[1] == st_mtime_ns
                and cached[2] == st_size
            ):
                return cached[3]
        fp.seek(0)
        digest = hashlib.sha256()
        for chunk in iter(lambda: fp.read(65536), b""):
            digest.update(chunk)
        fp.seek(0)
        etag = f'"{digest.hexdigest()[:16]}"'
        with self._etag_lock:
            self._etag_cache[key] = (st_ino, st_mtime_ns, st_size, etag)
        return etag

    def get_file_etag(
        self,
        file_path: Path,
        st_mtime_ns: int,
        st_size: int,
        st_ino: int = 0,
    ) -> str:
        """파일의 (ino, mtime_ns, size) 기준으로 ETag를 캐싱해 304 요청 시 불필요한 디스크 읽기/해싱을 제거한다."""
        key = str(file_path)
        with self._etag_lock:
            cached = self._etag_cache.get(key)
            if (
                cached is not None
                and cached[0] == st_ino
                and cached[1] == st_mtime_ns
                and cached[2] == st_size
            ):
                return cached[3]
        with file_path.open("rb") as fp:
            return self.get_file_etag_from_fp(file_path, fp, st_mtime_ns, st_size, st_ino=st_ino)


class EduMapRequestHandler(BaseHTTPRequestHandler):
    """허용된 3개 엔드포인트(/health, /manifest.json, /stores.json.gz)만 안전 서빙한다."""

    server: EduMapHTTPServer  # type: ignore[assignment]
    protocol_version = "HTTP/1.1"
    timeout = 15.0

    def version_string(self) -> str:
        return "jeonnam-edumap"

    def send_response(self, code, message=None) -> None:
        self._headers_sent = True
        super().send_response(code, message)

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        path = urlsplit(getattr(self, "path", "") or "").path
        status_code = str(args[1]) if len(args) >= 2 else ""
        if path == "/health" and status_code == "200":
            logger.debug("%s - %s", self.address_string(), format % args)
            return
        logger.info("%s - %s", self.address_string(), format % args)

    def do_HEAD(self) -> None:
        self._handle(head_only=True)

    def do_GET(self) -> None:
        self._handle(head_only=False)

    def _send_method_not_allowed(self) -> None:
        # POST 등 요청 바디를 소비하지 않고 조기 종료하므로 Keep-Alive 스트림 오염 방지
        self.close_connection = True
        self._send_json(
            HTTPStatus.METHOD_NOT_ALLOWED,
            {"error": "method_not_allowed"},
            extra_headers=[("Allow", "GET, HEAD")],
        )

    def do_POST(self) -> None:
        self._send_method_not_allowed()

    def do_PUT(self) -> None:
        self._send_method_not_allowed()

    def do_DELETE(self) -> None:
        self._send_method_not_allowed()

    def do_PATCH(self) -> None:
        self._send_method_not_allowed()

    def do_OPTIONS(self) -> None:
        self._send_method_not_allowed()

    def _handle(self, head_only: bool) -> None:
        self._headers_sent = False
        try:
            if self.server.should_close_keepalive():
                self.close_connection = True
            path = urlsplit(self.path).path
            if path == "/health":
                self._serve_health(head_only=head_only)
            elif path == f"/{MANIFEST_FILE_NAME}":
                self._serve_file(
                    file_path=self.server.public_dir / MANIFEST_FILE_NAME,
                    content_type="application/json; charset=utf-8",
                    cache_control="no-cache",
                    head_only=head_only,
                )
            elif path == f"/{DATA_FILE_NAME}":
                self._serve_file(
                    file_path=self.server.public_dir / DATA_FILE_NAME,
                    content_type="application/gzip",
                    cache_control="no-cache",
                    head_only=head_only,
                )
            else:
                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    {"error": "not_found"},
                    head_only=head_only,
                )
        except (BrokenPipeError, ConnectionResetError, TimeoutError) as exc:
            # 모바일 클라이언트의 정상 네트워크 끊김은 서버 500 오류 알림 대상에서 제외
            logger.debug("클라이언트 연결 종료 (path=%s): %s", self.path, exc)
        except Exception as exc:
            logger.exception("HTTP 요청 처리 중 5xx 오류 발생 (path=%s): %s", self.path, exc)
            err_path = urlsplit(getattr(self, "path", "") or "").path
            self.server.notify_error_with_cooldown(
                (err_path, type(exc).__name__),
                f"[전남학생교육수당 서버 HTTP 500 오류]\n"
                f"경로: {self.path}\n"
                f"오류: {type(exc).__name__}: {exc}",
            )
            if getattr(self, "_headers_sent", False):
                self.close_connection = True
            else:
                try:
                    self._send_json(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        {"error": "internal_server_error"},
                        head_only=head_only,
                    )
                except OSError:
                    pass

    @staticmethod
    def _etag_matches(if_none_match: Optional[str], current_etag: str) -> bool:
        """RFC 9110 If-None-Match 헤더(단일, 쉼표 다중 목록, Weak ETag, '*')를 판별한다."""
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

    def _serve_health(self, head_only: bool) -> None:
        snap = self.server.sync_state.snapshot()
        # 공개 엔드포인트에는 내부 예외 원문(lastError) 대신 오류 유무(hasError)만 노출
        has_error = bool(snap.pop("lastError", None))
        is_ready = bool(snap.get("datasetVersion")) and int(snap.get("totalCount", 0)) > 0
        body = {
            "status": "ok",
            "ready": is_ready,
            **self.server.build_meta,
            **snap,
            "hasError": has_error,
        }
        self._send_json(
            HTTPStatus.OK,
            body,
            cache_control="no-cache",
            head_only=head_only,
        )

    def _serve_file(
        self,
        file_path: Path,
        content_type: str,
        cache_control: str,
        head_only: bool,
    ) -> None:
        try:
            with file_path.open("rb") as fp:
                st = os.fstat(fp.fileno())
                if not stat.S_ISREG(st.st_mode):
                    raise FileNotFoundError
                etag = self.server.get_file_etag_from_fp(
                    file_path, fp, st.st_mtime_ns, st.st_size, st_ino=st.st_ino
                )

                if self._etag_matches(self.headers.get("If-None-Match"), etag):
                    self.send_response(HTTPStatus.NOT_MODIFIED)
                    if self.close_connection:
                        self.send_header("Connection", "close")
                    self.send_header("ETag", etag)
                    self.send_header("Cache-Control", cache_control)
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers()
                    return

                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(st.st_size))
                if self.close_connection:
                    self.send_header("Connection", "close")
                self.send_header("Cache-Control", cache_control)
                self.send_header("ETag", etag)
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                if not head_only:
                    fp.seek(0)
                    remaining = st.st_size
                    while remaining > 0:
                        chunk = fp.read(min(65536, remaining))
                        if not chunk:
                            self.close_connection = True
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
        except (FileNotFoundError, IsADirectoryError):
            self._send_json(
                HTTPStatus.SERVICE_UNAVAILABLE,
                {"error": "dataset_not_ready"},
                cache_control="no-cache",
                head_only=head_only,
                extra_headers=[("Retry-After", "60")],
            )

    def _send_json(
        self,
        status: HTTPStatus,
        payload: dict,
        cache_control: str = "no-cache",
        head_only: bool = False,
        extra_headers: Optional[list[tuple[str, str]]] = None,
    ) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        if self.close_connection:
            self.send_header("Connection", "close")
        self.send_header("Cache-Control", cache_control)
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra_headers:
            for k, v in extra_headers:
                self.send_header(k, v)
        self.end_headers()
        if not head_only:
            self.wfile.write(raw)


def _env_bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None or not val.strip():
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def _env_int(name: str, default: int) -> int:
    val = os.getenv(name)
    if val is None or not val.strip():
        return default
    try:
        return int(val.strip())
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    val = os.getenv(name)
    if val is None or not val.strip():
        return default
    try:
        return float(val.strip())
    except ValueError:
        return default


def build_geocoder_client_from_env(
    stop_event: Optional[threading.Event] = None,
) -> BaseGeocoderClient:
    provider = os.getenv("GEOCODER_PROVIDER", "kakao").strip().lower()
    if provider == "none":
        return NoOpGeocoderClient()
    if provider == "naver":
        return NaverGeocoderClient(
            client_id=os.getenv("NAVER_NCP_CLIENT_ID", ""),
            client_secret=os.getenv("NAVER_NCP_CLIENT_SECRET", ""),
            stop_event=stop_event,
        )
    # KAKAO_REST_API_KEY가 비어 있을 때 NoOp 폴백으로 좌표 0건 번들이 정상 배포되는 사고를 방지
    return KakaoGeocoderClient(
        rest_api_key=os.getenv("KAKAO_REST_API_KEY", ""),
        stop_event=stop_event,
    )


def main() -> None:
    debug = _env_bool("DEBUG", False)
    host = (os.getenv("SERVER_HOST", "0.0.0.0") or "0.0.0.0").strip()
    port = _env_int("SERVER_PORT", 18080)
    data_dir = Path((os.getenv("DATA_DIR", "/data") or "/data").strip())
    cache_dir = data_dir / "cache"
    public_dir = data_dir / "public"
    history_dir = data_dir / "history"
    cache_dir.mkdir(parents=True, exist_ok=True)
    public_dir.mkdir(parents=True, exist_ok=True)
    history_dir.mkdir(parents=True, exist_ok=True)

    log_setup = configure_logging(
        role="server",
        debug=debug,
        data_dir=data_dir,
    )
    effective_log_dir = log_setup.log_dir or (data_dir / "logs")

    interval_hours = _env_float("SYNC_INTERVAL_HOURS", 168.0)
    run_on_startup = _env_bool("RUN_ON_STARTUP_IF_EMPTY", True)
    fetch_delay = _env_float("FETCH_DELAY_SECONDS", 0.4)
    checkpoint_every = _env_int("CHECKPOINT_EVERY", 100)
    failed_retry_days = max(0, _env_int("GEOCODE_FAILED_RETRY_DAYS", 14))
    notify_on_success = _env_bool("NOTIFY_ON_SUCCESS", True)
    fail_rate_threshold = _env_float("NOTIFY_GEOCODE_FAIL_RATE_THRESHOLD", 0.10)
    min_retention_ratio = load_min_retention_ratio_from_env()
    geocoder_provider = (os.getenv("GEOCODER_PROVIDER", "kakao") or "kakao").strip().lower()

    notifier = create_notifier_from_env(
        url=os.getenv("NOTIFY_API_URL", ""),
        app_key=os.getenv("NOTIFY_APP_KEY", ""),
        application_id=os.getenv("NOTIFY_APPLICATION_ID", "jeonnam-edumap-server"),
        debug=debug,
    )

    history_store = HistoryStore(history_dir / "edumap_history.db")
    sync_lock_path = data_dir / ".sync.lock"
    # M-5: 기동 시 고아 running 회차 정리를 프로세스 락 획득 블록 내부에서 수행해 TOCTOU 제거
    startup_lock = SyncProcessLock(sync_lock_path)
    try:
        startup_lock.acquire(retry_attempts=1)
    except SyncAlreadyRunningError:
        logger.warning(
            "다른 프로세스가 수집 락(%s)을 점유 중이어서 running 회차 중단 정리를 건너뜁니다.",
            sync_lock_path,
        )
    else:
        try:
            interrupted = history_store.mark_interrupted_runs()
            if interrupted > 0:
                logger.warning("이전 비정상 종료로 남아 있던 수집 실행 %d건을 중단 상태로 정리했습니다.", interrupted)
        finally:
            startup_lock.release()

    sync_state = SyncState(public_dir, history_store=history_store)
    sync_state.set_schedule_meta(
        interval_hours=interval_hours,
        geocoder_provider=geocoder_provider,
    )
    build_meta = {
        "appName": os.getenv("APP_NAME", "jeonnam-edumap-server"),
        "version": os.getenv("APP_VERSION", "dev"),
        "gitCommit": os.getenv("GIT_COMMIT_HASH", "unknown"),
        "buildNumber": os.getenv("BUILD_NUMBER", "local"),
    }

    def _run_sync(
        trigger_source: str = "scheduler",
        stop_event: Optional[threading.Event] = None,
        progress_callback=None,
    ):
        fetcher: Optional[JgeFetcher] = None
        geo_client: Optional[BaseGeocoderClient] = None
        try:
            # 프로세스 락을 먼저 획득한 뒤 캐시를 로드해 동시 실행 경합과 stale 캐시 스냅샷을 방지한다.
            with SyncProcessLock(sync_lock_path):
                fetcher = JgeFetcher(delay_seconds=fetch_delay, stop_event=stop_event)
                geo_client = build_geocoder_client_from_env(stop_event=stop_event)
                cache = GeocodeCache(cache_dir / DEFAULT_GEOCODE_CACHE_DB_NAME)
                geocoder = StoreGeocoder(
                    client=geo_client,
                    cache=cache,
                    failed_csv_path=cache_dir / "failed_geocodes.csv",
                    checkpoint_every=checkpoint_every,
                    retry_failed_cache=True,
                    failed_cache_retry_days=failed_retry_days,
                    stop_event=stop_event,
                )
                return execute_sync(
                    fetcher=fetcher,
                    geocoder=geocoder,
                    public_dir=public_dir,
                    notifier=notifier,
                    notify_on_success=notify_on_success,
                    geocode_fail_rate_threshold=fail_rate_threshold,
                    min_retention_ratio=min_retention_ratio,
                    history_store=history_store,
                    trigger_source=trigger_source,
                    use_process_lock=False,
                    progress_callback=progress_callback,
                )
        finally:
            if fetcher is not None:
                fetcher.close()
            if geo_client is not None:
                geo_client.close()

    scheduler = BackgroundSyncScheduler(
        sync_fn=_run_sync,
        state=sync_state,
        public_dir=public_dir,
        interval_hours=interval_hours,
        run_on_startup_if_empty=run_on_startup,
        history_store=history_store,
    )

    httpd = EduMapHTTPServer(
        server_address=(host, port),
        public_dir=public_dir,
        sync_state=sync_state,
        build_meta=build_meta,
        notifier=notifier,
    )

    # 전용 내부 포트 관리자 대시보드 서버 설정
    admin_enabled = _env_bool("ADMIN_ENABLED", True)
    admin_host = (os.getenv("ADMIN_HOST", "0.0.0.0") or "0.0.0.0").strip()
    admin_port = _env_int("ADMIN_PORT", 18081)
    admin_httpd: Optional[AdminHTTPServer] = None
    admin_thread: Optional[threading.Thread] = None

    if admin_enabled:
        auth_config = load_admin_auth_config_from_env()
        if not auth_config.is_configured:
            logger.warning(
                "ADMIN_PASSWORD 또는 ADMIN_PASSWORD_HASH가 설정되지 않아 관리자 대시보드(:%d) 로그인은 잠금 상태로 기동됩니다.",
                admin_port,
            )
        def _create_single_geocoder() -> StoreGeocoder:
            geo_client = build_geocoder_client_from_env(stop_event=scheduler.stop_event)
            cache = GeocodeCache(cache_dir / DEFAULT_GEOCODE_CACHE_DB_NAME, preload=False)
            return StoreGeocoder(
                client=geo_client,
                cache=cache,
                request_delay_seconds=0.05,
                retry_failed_cache=True,
                failed_cache_retry_days=0,
                stop_event=scheduler.stop_event,
            )

        authenticator = AdminAuthenticator(auth_config)
        admin_httpd = AdminHTTPServer(
            server_address=(admin_host, admin_port),
            history_store=history_store,
            sync_state=sync_state,
            build_meta=build_meta,
            authenticator=authenticator,
            log_dir=effective_log_dir,
            scheduler=scheduler,
            public_dir=public_dir,
            notifier=notifier,
            geocoder_factory=_create_single_geocoder,
        )
        admin_thread = threading.Thread(
            target=admin_httpd.serve_forever,
            name="edumap-admin-http",
            daemon=True,
        )
        admin_thread.start()

    shutting_down = threading.Event()
    received_signal: list[int] = []

    def _shutdown_handler(signum, _frame) -> None:
        if shutting_down.is_set():
            return
        shutting_down.set()
        received_signal.append(signum)
        # 시그널 컨텍스트에서는 로깅 락 데드락 방지를 위해 shutdown 스레드만 기동
        threading.Thread(
            target=httpd.shutdown,
            name="httpd-shutdown",
            daemon=True,
        ).start()

    signal.signal(signal.SIGTERM, _shutdown_handler)
    signal.signal(signal.SIGINT, _shutdown_handler)

    scheduler.start()
    logger.info(
        "jeonnam-edumap-server 시작 (public=http://%s:%d, admin=%s, data_dir=%s, log_file=%s, error_log_file=%s, version=%s)",
        host,
        port,
        f"http://{admin_host}:{admin_port}" if admin_httpd is not None else "disabled",
        data_dir,
        log_setup.main_log_path if log_setup.file_logging_active else "disabled",
        log_setup.error_log_path if log_setup.file_logging_active else "disabled",
        build_meta["version"],
    )
    try:
        httpd.serve_forever()
    finally:
        if received_signal:
            logger.info("종료 시그널 수신 (%s): 서버와 스케줄러를 안전하게 종료합니다.", received_signal[0])
        scheduler.stop_event.set()
        if admin_httpd is not None:
            admin_httpd.shutdown()
            if not admin_httpd.wait_admin_bundle_ops(timeout=10.0):
                logger.warning("종료 대기 시간(10초) 내에 관리자 DB/번들 작업이 완료되지 않았습니다.")
            admin_httpd.server_close()
        if admin_thread is not None:
            admin_thread.join(timeout=5.0)
        scheduler.stop(timeout=15.0)
        BaseNotifier.shutdown_executor(wait=False)
        httpd.server_close()
        logger.info("jeonnam-edumap-server 종료 완료.")
        logging.shutdown()


if __name__ == "__main__":
    main()
