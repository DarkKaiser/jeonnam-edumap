"""notify-server REST API (POST /api/v1/notifications) 호환 알림 클라이언트."""

from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlparse

import requests

logger = logging.getLogger(__name__)

MAX_ERROR_BODY_CHARS = 256
_MAX_ASYNC_WORKERS = 2
_MAX_PENDING_ASYNC_TASKS = 32


@dataclass(frozen=True)
class NotifyConfig:
    url: str
    app_key: str
    application_id: str = "jeonnam-edumap-server"
    timeout_seconds: float = 10.0
    max_retries: int = 1
    retry_delay_seconds: float = 1.0

    def validate(self) -> None:
        if not self.url.strip():
            raise ValueError("notify-server URL이 누락되었습니다.")
        parsed = urlparse(self.url.strip())
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError(f"유효하지 않은 notify-server URL입니다: {self.url}")
        if not self.app_key.strip():
            raise ValueError("notify-server AppKey가 누락되었습니다.")
        if not self.application_id.strip():
            raise ValueError("notify-server ApplicationID가 누락되었습니다.")
        if self.timeout_seconds <= 0:
            raise ValueError("notify-server timeout은 0보다 커야 합니다.")


class BaseNotifier:
    """알림 발송기 인터페이스 (제한된 워커 풀로 비동기 전송 폭주 방지)."""

    _executor_lock = threading.Lock()
    _executor: Optional[ThreadPoolExecutor] = None
    _pending_semaphore = threading.BoundedSemaphore(_MAX_PENDING_ASYNC_TASKS)

    @classmethod
    def _get_executor(cls) -> ThreadPoolExecutor:
        with cls._executor_lock:
            if cls._executor is None:
                cls._executor = ThreadPoolExecutor(
                    max_workers=_MAX_ASYNC_WORKERS,
                    thread_name_prefix="notifier-worker",
                )
            return cls._executor

    @classmethod
    def shutdown_executor(cls, *, wait: bool = False) -> None:
        """서버 종료 시 비동기 알림 워커 풀을 안전하게 종료하고 대기 세마포어를 초기화한다."""
        with cls._executor_lock:
            executor = cls._executor
            cls._executor = None
            cls._pending_semaphore = threading.BoundedSemaphore(_MAX_PENDING_ASYNC_TASKS)
        if executor is not None:
            executor.shutdown(wait=wait, cancel_futures=not wait)

    def _submit_async(self, fn, message: str) -> None:
        sem = self._pending_semaphore
        if not sem.acquire(blocking=False):
            logger.warning("비동기 알림 대기 큐가 가득 차서 이번 알림 전송을 생략합니다.")
            return

        def _task() -> None:
            try:
                fn(message)
            except Exception:
                logger.exception("비동기 알림 작업 중 예기치 않은 오류가 발생했습니다.")
            finally:
                sem.release()

        try:
            self._get_executor().submit(_task)
        except Exception:
            sem.release()
            logger.exception("비동기 알림 작업 등록에 실패했습니다.")

    def notify(self, message: str) -> bool:
        raise NotImplementedError

    def notify_error(self, message: str) -> bool:
        raise NotImplementedError

    def notify_async(self, message: str) -> None:
        self._submit_async(self.notify, message)

    def notify_error_async(self, message: str) -> None:
        self._submit_async(self.notify_error, message)


class NoOpNotifier(BaseNotifier):
    """알림 미설정 또는 디버그 우회 시 사용하는 No-Op 알림 발송기."""

    def notify(self, message: str) -> bool:
        logger.debug("[NoOpNotifier][INFO] %s", message)
        return False

    def notify_error(self, message: str) -> bool:
        logger.debug("[NoOpNotifier][ERROR] %s", message)
        return False


class NotifyClient(BaseNotifier):
    """notify-server/pkg/notify/client.go와 100% 동일한 HTTP JSON 클라이언트."""

    def __init__(
        self,
        config: NotifyConfig,
        session: Optional[requests.Session] = None,
    ) -> None:
        config.validate()
        self.config = NotifyConfig(
            url=config.url.strip(),
            app_key=config.app_key.strip(),
            application_id=config.application_id.strip(),
            timeout_seconds=config.timeout_seconds,
            max_retries=max(0, int(config.max_retries)),
            retry_delay_seconds=max(0.0, float(config.retry_delay_seconds)),
        )
        self._injected_session = session
        self._thread_local = threading.local()

    def _get_session(self) -> requests.Session:
        if self._injected_session is not None:
            return self._injected_session
        sess = getattr(self._thread_local, "session", None)
        if sess is None:
            sess = requests.Session()
            self._thread_local.session = sess
        return sess

    def notify(self, message: str) -> bool:
        return self._send(message=message, error_occurred=False)

    def notify_error(self, message: str) -> bool:
        return self._send(message=message, error_occurred=True)

    def _send(self, message: str, error_occurred: bool) -> bool:
        trimmed = (message or "").strip()
        if not trimmed:
            logger.warning("전송할 알림 메시지가 비어 있어 무시합니다.")
            return False

        payload = {
            "application_id": self.config.application_id,
            "message": trimmed,
            "error_occurred": error_occurred,
        }
        headers = {
            "Content-Type": "application/json",
            "Cache-Control": "no-cache",
            "X-App-Key": self.config.app_key,
            "X-Application-Id": self.config.application_id,
        }

        total_attempts = self.config.max_retries + 1
        for attempt in range(total_attempts):
            try:
                resp = self._get_session().post(
                    self.config.url,
                    json=payload,
                    headers=headers,
                    timeout=self.config.timeout_seconds,
                )
                if 200 <= resp.status_code < 300:
                    return True
                body = (resp.text or "").strip()
                if resp.status_code >= 500 and attempt + 1 < total_attempts:
                    logger.warning(
                        "notify-server 일시 서버 오류 (status=%d, app=%s, 시도 %d/%d) — %.1f초 후 재시도",
                        resp.status_code,
                        self.config.application_id,
                        attempt + 1,
                        total_attempts,
                        self.config.retry_delay_seconds,
                    )
                    if self.config.retry_delay_seconds > 0:
                        time.sleep(self.config.retry_delay_seconds)
                    continue
            except requests.RequestException as exc:
                if attempt + 1 < total_attempts:
                    logger.warning(
                        "notify-server 알림 전송 일시 실패 (app=%s, error=%s, 시도 %d/%d): %s — %.1f초 후 재시도",
                        self.config.application_id,
                        error_occurred,
                        attempt + 1,
                        total_attempts,
                        exc,
                        self.config.retry_delay_seconds,
                    )
                    if self.config.retry_delay_seconds > 0:
                        time.sleep(self.config.retry_delay_seconds)
                    continue
                logger.warning(
                    "notify-server 알림 전송 실패 (app=%s, error=%s): %s",
                    self.config.application_id,
                    error_occurred,
                    exc,
                )
                return False

            if len(body) > MAX_ERROR_BODY_CHARS:
                body = body[:MAX_ERROR_BODY_CHARS] + "...(생략)"
            logger.warning(
                "notify-server 비정상 응답 (status=%d, app=%s, body=%s)",
                resp.status_code,
                self.config.application_id,
                body,
            )
            return False

        return False


def create_notifier_from_env(
    url: str,
    app_key: str,
    application_id: str = "jeonnam-edumap-server",
    debug: bool = False,
) -> BaseNotifier:
    """환경설정에서 NotifyClient를 생성한다. 미설정 시 경고 후 NoOpNotifier로 안전 폴백."""
    if not url.strip() or not app_key.strip():
        level = logging.INFO if debug else logging.WARNING
        logger.log(
            level,
            "NOTIFY_API_URL 또는 NOTIFY_APP_KEY가 설정되지 않아 notify-server 알림 없이 기동합니다.",
        )
        return NoOpNotifier()

    try:
        return NotifyClient(
            NotifyConfig(
                url=url,
                app_key=app_key,
                application_id=application_id or "jeonnam-edumap-server",
            )
        )
    except ValueError as exc:
        if debug:
            logger.warning("notify-server 설정 오류(디버그 모드 우회): %s", exc)
            return NoOpNotifier()
        raise
