"""notify-server REST API (POST /api/v1/notifications) 호환 알림 클라이언트."""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlparse

import requests

logger = logging.getLogger(__name__)

MAX_ERROR_BODY_CHARS = 256


@dataclass(frozen=True)
class NotifyConfig:
    url: str
    app_key: str
    application_id: str = "jeonnam-edumap-server"
    timeout_seconds: float = 10.0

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
    """알림 발송기 인터페이스."""

    def notify(self, message: str) -> bool:
        raise NotImplementedError

    def notify_error(self, message: str) -> bool:
        raise NotImplementedError

    def notify_async(self, message: str) -> None:
        threading.Thread(
            target=self.notify,
            args=(message,),
            name="notifier-info",
            daemon=True,
        ).start()

    def notify_error_async(self, message: str) -> None:
        threading.Thread(
            target=self.notify_error,
            args=(message,),
            name="notifier-error",
            daemon=True,
        ).start()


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
        )
        self.session = session or requests.Session()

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

        try:
            resp = self.session.post(
                self.config.url,
                json=payload,
                headers=headers,
                timeout=self.config.timeout_seconds,
            )
        except requests.RequestException as exc:
            logger.warning(
                "notify-server 알림 전송 실패 (app=%s, error=%s): %s",
                self.config.application_id,
                error_occurred,
                exc,
            )
            return False

        if 200 <= resp.status_code < 300:
            return True

        body = (resp.text or "").strip()
        if len(body) > MAX_ERROR_BODY_CHARS:
            body = body[:MAX_ERROR_BODY_CHARS] + "...(생략)"
        logger.warning(
            "notify-server 비정상 응답 (status=%d, app=%s, body=%s)",
            resp.status_code,
            self.config.application_id,
            body,
        )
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
