"""내부 관리자 대시보드 세션 기반 인증, PBKDF2 비밀번호 검증 및 브루트포스 방어 모듈."""

from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import hmac
import logging
import os
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

logger = logging.getLogger(__name__)

SESSION_COOKIE_NAME = "edumap_admin_session"
PBKDF2_PREFIX = "pbkdf2_sha256"
DEFAULT_PBKDF2_ITERATIONS = 260_000
DEFAULT_SESSION_TTL_HOURS = 24.0
DEFAULT_MAX_FAILED_ATTEMPTS = 5
DEFAULT_LOCKOUT_SECONDS = 300


def hash_password(password: str, iterations: int = DEFAULT_PBKDF2_ITERATIONS) -> str:
    """PBKDF2-SHA256 비밀번호 해시 문자열을 생성한다."""
    if not password:
        raise ValueError("비밀번호는 비어 있을 수 없습니다.")
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    salt_b64 = base64.b64encode(salt).decode("ascii")
    dk_b64 = base64.b64encode(dk).decode("ascii")
    return f"{PBKDF2_PREFIX}${iterations}${salt_b64}${dk_b64}"


def verify_password_hash(password: str, encoded: str) -> bool:
    """PBKDF2-SHA256 해시 문자열과 입력 비밀번호를 상수시간으로 검증한다."""
    try:
        parts = encoded.strip().split("$")
        if len(parts) != 4 or parts[0] != PBKDF2_PREFIX:
            return False
        iterations = int(parts[1])
        if iterations < 10_000:
            return False
        salt = base64.b64decode(parts[2].encode("ascii"), validate=True)
        expected = base64.b64decode(parts[3].encode("ascii"), validate=True)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


@dataclass(frozen=True)
class AdminAuthConfig:
    username: str = "admin"
    password: str = ""
    password_hash: str = ""
    session_ttl_seconds: int = int(DEFAULT_SESSION_TTL_HOURS * 3600)
    cookie_secure: bool = False
    max_failed_attempts: int = DEFAULT_MAX_FAILED_ATTEMPTS
    lockout_seconds: int = DEFAULT_LOCKOUT_SECONDS

    @property
    def is_configured(self) -> bool:
        return bool(self.password_hash.strip() or self.password)


@dataclass(frozen=True)
class AdminSession:
    token: str
    username: str
    csrf_token: str
    created_at: float
    expires_at: float


@dataclass(frozen=True)
class AuthAttemptResult:
    ok: bool
    session: Optional[AdminSession] = None
    locked: bool = False
    retry_after_seconds: int = 0
    error_message: str = ""


class SessionManager:
    """스레드 안전 인메모리 관리자 세션 스토어."""

    def __init__(
        self,
        ttl_seconds: int = int(DEFAULT_SESSION_TTL_HOURS * 3600),
        time_provider: Optional[Callable[[], float]] = None,
    ) -> None:
        self.ttl_seconds = max(60, int(ttl_seconds))
        self._now = time_provider or time.time
        self._lock = threading.Lock()
        self._sessions: dict[str, AdminSession] = {}

    def _purge_expired_locked(self, now: float) -> None:
        expired = [tok for tok, sess in self._sessions.items() if sess.expires_at <= now]
        for tok in expired:
            del self._sessions[tok]

    def create_session(self, username: str) -> AdminSession:
        now = self._now()
        session = AdminSession(
            token=secrets.token_urlsafe(32),
            username=username,
            csrf_token=secrets.token_urlsafe(24),
            created_at=now,
            expires_at=now + self.ttl_seconds,
        )
        with self._lock:
            self._purge_expired_locked(now)
            self._sessions[session.token] = session
        return session

    def get_session(self, token: Optional[str]) -> Optional[AdminSession]:
        if not token:
            return None
        now = self._now()
        with self._lock:
            session = self._sessions.get(token)
            if session is None:
                return None
            if session.expires_at <= now:
                del self._sessions[token]
                return None
            return session

    def revoke_session(self, token: Optional[str]) -> None:
        if not token:
            return
        with self._lock:
            self._sessions.pop(token, None)

    @staticmethod
    def verify_csrf(session: AdminSession, provided_token: Optional[str]) -> bool:
        if not provided_token:
            return False
        return hmac.compare_digest(session.csrf_token, provided_token.strip())


class LoginRateLimiter:
    """IP별 연속 로그인 실패 횟수를 추적해 브루트포스 공격을 방어한다."""

    def __init__(
        self,
        max_attempts: int = DEFAULT_MAX_FAILED_ATTEMPTS,
        lockout_seconds: int = DEFAULT_LOCKOUT_SECONDS,
        time_provider: Optional[Callable[[], float]] = None,
    ) -> None:
        self.max_attempts = max(1, int(max_attempts))
        self.lockout_seconds = max(10, int(lockout_seconds))
        self._now = time_provider or time.time
        self._lock = threading.Lock()
        # key -> (fail_count, locked_until)
        self._state: dict[str, tuple[int, float]] = {}

    def check_locked(self, client_key: str) -> int:
        now = self._now()
        with self._lock:
            entry = self._state.get(client_key)
            if entry is None:
                return 0
            _, locked_until = entry
            if locked_until > now:
                return max(1, int(locked_until - now))
            if locked_until > 0:
                del self._state[client_key]
            return 0

    def record_failure(self, client_key: str) -> tuple[bool, int]:
        now = self._now()
        with self._lock:
            count, locked_until = self._state.get(client_key, (0, 0.0))
            if locked_until > now:
                return True, max(1, int(locked_until - now))
            if locked_until > 0:
                count = 0
            count += 1
            if count >= self.max_attempts:
                new_until = now + self.lockout_seconds
                self._state[client_key] = (count, new_until)
                return True, self.lockout_seconds
            self._state[client_key] = (count, 0.0)
            return False, 0

    def reset(self, client_key: str) -> None:
        with self._lock:
            self._state.pop(client_key, None)


class AdminAuthenticator:
    """자격증명 검증 + 브루트포스 잠금 + 세션 발급을 통합 관리한다."""

    def __init__(
        self,
        config: AdminAuthConfig,
        time_provider: Optional[Callable[[], float]] = None,
    ) -> None:
        self.config = config
        self.sessions = SessionManager(
            ttl_seconds=config.session_ttl_seconds,
            time_provider=time_provider,
        )
        self.rate_limiter = LoginRateLimiter(
            max_attempts=config.max_failed_attempts,
            lockout_seconds=config.lockout_seconds,
            time_provider=time_provider,
        )

    def _verify_credentials(self, username: str, password: str) -> bool:
        if not self.config.is_configured:
            return False
        user_ok = hmac.compare_digest(
            (username or "").strip(),
            self.config.username.strip(),
        )
        if self.config.password_hash.strip():
            pw_ok = verify_password_hash(password or "", self.config.password_hash)
        else:
            pw_ok = hmac.compare_digest(password or "", self.config.password)
        return user_ok and pw_ok

    def authenticate(
        self,
        username: str,
        password: str,
        client_key: str,
    ) -> AuthAttemptResult:
        if not self.config.is_configured:
            return AuthAttemptResult(
                ok=False,
                error_message="관리자 비밀번호가 설정되지 않아 로그인할 수 없습니다.",
            )

        remaining = self.rate_limiter.check_locked(client_key)
        if remaining > 0:
            return AuthAttemptResult(
                ok=False,
                locked=True,
                retry_after_seconds=remaining,
                error_message=f"로그인 시도 횟수를 초과했습니다. {remaining}초 후 다시 시도하세요.",
            )

        if self._verify_credentials(username, password):
            self.rate_limiter.reset(client_key)
            session = self.sessions.create_session(self.config.username.strip())
            logger.info("관리자 대시보드 로그인 성공 (user=%s, ip=%s)", session.username, client_key)
            return AuthAttemptResult(ok=True, session=session)

        locked, retry_after = self.rate_limiter.record_failure(client_key)
        if locked:
            logger.error(
                "관리자 로그인 연속 실패로 IP 잠금 적용 (ip=%s, user=%s, lockout=%ds)",
                client_key,
                username,
                retry_after,
            )
            return AuthAttemptResult(
                ok=False,
                locked=True,
                retry_after_seconds=retry_after,
                error_message=f"로그인 {self.config.max_failed_attempts}회 연속 실패로 {retry_after}초간 잠겼습니다.",
            )

        logger.warning("관리자 대시보드 로그인 실패 (user=%s, ip=%s)", username, client_key)
        return AuthAttemptResult(
            ok=False,
            error_message="아이디 또는 비밀번호가 올바르지 않습니다.",
        )


def _env_bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None or not val.strip():
        return default
    return val.strip().lower() in ("1", "true", "yes", "on")


def load_admin_auth_config_from_env() -> AdminAuthConfig:
    ttl_hours = float(os.getenv("ADMIN_SESSION_TTL_HOURS", str(DEFAULT_SESSION_TTL_HOURS)))
    return AdminAuthConfig(
        username=(os.getenv("ADMIN_USERNAME", "admin") or "admin").strip() or "admin",
        password=os.getenv("ADMIN_PASSWORD", ""),
        password_hash=os.getenv("ADMIN_PASSWORD_HASH", "").strip(),
        session_ttl_seconds=max(60, int(ttl_hours * 3600)),
        cookie_secure=_env_bool("ADMIN_COOKIE_SECURE", False),
        max_failed_attempts=max(
            1, int(os.getenv("ADMIN_MAX_FAILED_ATTEMPTS", str(DEFAULT_MAX_FAILED_ATTEMPTS)))
        ),
        lockout_seconds=max(
            10, int(os.getenv("ADMIN_LOCKOUT_SECONDS", str(DEFAULT_LOCKOUT_SECONDS)))
        ),
    )


def _cli_main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="관리자 비밀번호 PBKDF2-SHA256 해시 생성기")
    parser.add_argument(
        "--hash-password",
        action="store_true",
        help="대화형으로 비밀번호를 입력받아 ADMIN_PASSWORD_HASH 값을 생성합니다.",
    )
    args = parser.parse_args(argv)
    if not args.hash_password:
        parser.print_help()
        return 0
    pw1 = getpass.getpass("관리자 비밀번호 입력: ")
    pw2 = getpass.getpass("관리자 비밀번호 확인: ")
    if not pw1:
        print("오류: 비밀번호는 비어 있을 수 없습니다.")
        return 1
    if pw1 != pw2:
        print("오류: 입력한 두 비밀번호가 일치하지 않습니다.")
        return 1
    print(f"ADMIN_PASSWORD_HASH={hash_password(pw1)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli_main())
