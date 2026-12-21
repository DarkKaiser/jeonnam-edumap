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
DEFAULT_FAILURE_WINDOW_SECONDS = 900
DEFAULT_MAX_SESSIONS = 100
MAX_PASSWORD_BYTES = 1024


def hash_password(password: str, iterations: int = DEFAULT_PBKDF2_ITERATIONS) -> str:
    """PBKDF2-SHA256 비밀번호 해시 문자열을 생성한다."""
    if not password:
        raise ValueError("비밀번호는 비어 있을 수 없습니다.")
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    salt_b64 = base64.b64encode(salt).decode("ascii")
    dk_b64 = base64.b64encode(dk).decode("ascii")
    return f"{PBKDF2_PREFIX}${iterations}${salt_b64}${dk_b64}"


def is_valid_password_hash_format(encoded: str) -> bool:
    """PBKDF2-SHA256 해시 문자열이 유효한 형식인지 검증한다."""
    try:
        parts = encoded.strip().split("$")
        if len(parts) != 4 or parts[0] != PBKDF2_PREFIX:
            return False
        iterations = int(parts[1])
        if iterations < 10_000:
            return False
        salt = base64.b64decode(parts[2].encode("ascii"), validate=True)
        expected = base64.b64decode(parts[3].encode("ascii"), validate=True)
        return len(salt) > 0 and len(expected) > 0
    except Exception:
        return False


def _sanitize_log_username(username: str, max_len: int = 64) -> str:
    """로그 위조(Log Forging) 방지를 위해 제어문자(개행 등)를 제거하고 길이를 제한한다."""
    cleaned = "".join(ch if 32 <= ord(ch) != 127 else " " for ch in (username or ""))
    cleaned = cleaned.strip()
    if len(cleaned) > max_len:
        return cleaned[:max_len] + "..."
    return cleaned or "<empty>"


def verify_password_hash(password: str, encoded: str) -> bool:
    """PBKDF2-SHA256 해시 문자열과 입력 비밀번호를 상수시간으로 검증한다."""
    try:
        pw_bytes = password.encode("utf-8")
        if len(pw_bytes) > MAX_PASSWORD_BYTES:
            return False
        parts = encoded.strip().split("$")
        if len(parts) != 4 or parts[0] != PBKDF2_PREFIX:
            return False
        iterations = int(parts[1])
        if iterations < 10_000:
            return False
        salt = base64.b64decode(parts[2].encode("ascii"), validate=True)
        expected = base64.b64decode(parts[3].encode("ascii"), validate=True)
        actual = hashlib.pbkdf2_hmac("sha256", pw_bytes, salt, iterations)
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

    @property
    def has_invalid_password_hash(self) -> bool:
        return bool(self.password_hash.strip()) and not is_valid_password_hash_format(
            self.password_hash
        )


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
        max_sessions: int = DEFAULT_MAX_SESSIONS,
    ) -> None:
        self.ttl_seconds = max(60, int(ttl_seconds))
        self.max_sessions = max(1, int(max_sessions))
        self._now = time_provider or time.monotonic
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
            while len(self._sessions) >= self.max_sessions:
                oldest_tok = next(iter(self._sessions))
                del self._sessions[oldest_tok]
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
        return hmac.compare_digest(
            session.csrf_token.encode("utf-8"),
            provided_token.strip().encode("utf-8"),
        )


class LoginRateLimiter:
    """IP별 연속 로그인 실패 횟수, 실패 윈도우 TTL 및 동시 시도 슬롯을 관리해 브루트포스를 방어한다."""

    def __init__(
        self,
        max_attempts: int = DEFAULT_MAX_FAILED_ATTEMPTS,
        lockout_seconds: int = DEFAULT_LOCKOUT_SECONDS,
        time_provider: Optional[Callable[[], float]] = None,
        window_seconds: int = DEFAULT_FAILURE_WINDOW_SECONDS,
        max_entries: int = 10_000,
    ) -> None:
        self.max_attempts = max(1, int(max_attempts))
        self.lockout_seconds = max(10, int(lockout_seconds))
        self.window_seconds = max(self.lockout_seconds, int(window_seconds))
        self.max_entries = max(100, int(max_entries))
        self._now = time_provider or time.monotonic
        self._lock = threading.Lock()
        # key -> (fail_count, locked_until, last_failed_at)
        self._state: dict[str, tuple[int, float, float]] = {}
        # key -> 현재 PBKDF2 검증 진행 중인 요청 수 (TOCTOU 우회 차단)
        self._in_flight: dict[str, int] = {}

    def _evict_overflow_locked(self, now: float) -> None:
        """max_entries 초과 시 현재 잠금 중인 IP를 보호하고 미잠금 오래된 IP부터 우선 축출한다."""
        if len(self._state) <= self.max_entries:
            return
        unlocked_keys = [
            k
            for k, (_count, locked_until, _last_failed_at) in self._state.items()
            if locked_until <= now and self._in_flight.get(k, 0) == 0
        ]
        for k in unlocked_keys:
            if len(self._state) <= self.max_entries:
                return
            del self._state[k]
        while len(self._state) > self.max_entries:
            oldest = next(iter(self._state))
            del self._state[oldest]

    def _purge_expired_locked(self, now: float) -> None:
        stale: list[str] = []
        for k, (_count, locked_until, last_failed_at) in self._state.items():
            if self._in_flight.get(k, 0) > 0:
                continue
            if locked_until > 0 and locked_until <= now:
                stale.append(k)
            elif locked_until == 0.0 and (now - last_failed_at) > self.window_seconds:
                stale.append(k)
        for k in stale:
            del self._state[k]
        self._evict_overflow_locked(now)

    def check_locked(self, client_key: str) -> int:
        now = self._now()
        with self._lock:
            entry = self._state.get(client_key)
            if entry is None:
                return 0
            _, locked_until, last_failed_at = entry
            if locked_until > now:
                return max(1, int(locked_until - now))
            if locked_until > 0 or (now - last_failed_at) > self.window_seconds:
                del self._state[client_key]
            return 0

    def try_begin_attempt(self, client_key: str) -> int:
        """잠금 여부와 동시 시도 상한을 원자적으로 확인하고 시도 슬롯을 예약한다. 0이면 허용, >0이면 대기 초."""
        now = self._now()
        with self._lock:
            self._purge_expired_locked(now)
            entry = self._state.get(client_key)
            count = 0
            if entry is not None:
                c, locked_until, last_failed_at = entry
                if locked_until > now:
                    return max(1, int(locked_until - now))
                if locked_until > 0 or (now - last_failed_at) > self.window_seconds:
                    del self._state[client_key]
                else:
                    count = c
            in_flight = self._in_flight.get(client_key, 0)
            if count + in_flight >= self.max_attempts:
                return self.lockout_seconds
            self._in_flight[client_key] = in_flight + 1
            return 0

    def end_attempt(self, client_key: str) -> None:
        with self._lock:
            cur = self._in_flight.get(client_key, 0)
            if cur <= 1:
                self._in_flight.pop(client_key, None)
            else:
                self._in_flight[client_key] = cur - 1

    def finish_attempt(self, client_key: str, *, succeeded: bool) -> tuple[bool, int]:
        """동시 시도 슬롯 해제와 성공 초기화/실패 기록을 단일 락에서 원자적으로 수행한다."""
        now = self._now()
        with self._lock:
            cur = self._in_flight.get(client_key, 0)
            if cur <= 1:
                self._in_flight.pop(client_key, None)
            else:
                self._in_flight[client_key] = cur - 1
            if succeeded:
                self._state.pop(client_key, None)
                return False, 0
            self._purge_expired_locked(now)
            count, locked_until, last_failed_at = self._state.get(client_key, (0, 0.0, now))
            if locked_until > now:
                return True, max(1, int(locked_until - now))
            if locked_until > 0 or (now - last_failed_at) > self.window_seconds:
                count = 0
            count += 1
            # LRU 순서 유지를 위해 기존 키를 제거 후 재삽입 (활발히 공격 중인 IP가 먼저 축출되지 않도록 방어)
            self._state.pop(client_key, None)
            if count >= self.max_attempts:
                new_until = now + self.lockout_seconds
                self._state[client_key] = (count, new_until, now)
                result = (True, self.lockout_seconds)
            else:
                self._state[client_key] = (count, 0.0, now)
                result = (False, 0)
            self._evict_overflow_locked(now)
            return result

    def record_failure(self, client_key: str) -> tuple[bool, int]:
        now = self._now()
        with self._lock:
            self._purge_expired_locked(now)
            count, locked_until, last_failed_at = self._state.get(client_key, (0, 0.0, now))
            if locked_until > now:
                return True, max(1, int(locked_until - now))
            if locked_until > 0 or (now - last_failed_at) > self.window_seconds:
                count = 0
            count += 1
            # LRU 순서 유지를 위해 기존 키를 제거 후 재삽입 (활발히 공격 중인 IP가 먼저 축출되지 않도록 방어)
            self._state.pop(client_key, None)
            if count >= self.max_attempts:
                new_until = now + self.lockout_seconds
                self._state[client_key] = (count, new_until, now)
                result = (True, self.lockout_seconds)
            else:
                self._state[client_key] = (count, 0.0, now)
                result = (False, 0)
            self._evict_overflow_locked(now)
            return result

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
        if config.password_hash.strip() and not is_valid_password_hash_format(config.password_hash):
            logger.error(
                "ADMIN_PASSWORD_HASH 형식이 올바르지 않습니다(pbkdf2_sha256$<iterations>$<salt_b64>$<hash_b64>, iterations>=10000). "
                "관리자 로그인이 실패할 수 있으니 'python -m pipeline.admin_auth --hash-password'로 다시 생성하세요."
            )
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
        raw_pw = password or ""
        if len(raw_pw.encode("utf-8")) > MAX_PASSWORD_BYTES:
            return False
        user_ok = hmac.compare_digest(
            (username or "").strip().encode("utf-8"),
            self.config.username.strip().encode("utf-8"),
        )
        if self.config.password_hash.strip():
            pw_ok = verify_password_hash(raw_pw, self.config.password_hash)
        else:
            pw_ok = hmac.compare_digest(
                raw_pw.encode("utf-8"),
                self.config.password.encode("utf-8"),
            )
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

        if self.config.has_invalid_password_hash:
            safe_user = _sanitize_log_username(username)
            logger.warning(
                "관리자 로그인 차단 - ADMIN_PASSWORD_HASH 형식 오류 (user=%s, ip=%s)",
                safe_user,
                client_key,
            )
            return AuthAttemptResult(
                ok=False,
                error_message="관리자 비밀번호 해시(ADMIN_PASSWORD_HASH) 형식이 올바르지 않아 로그인할 수 없습니다.",
            )

        remaining = self.rate_limiter.try_begin_attempt(client_key)
        if remaining > 0:
            return AuthAttemptResult(
                ok=False,
                locked=True,
                retry_after_seconds=remaining,
                error_message=f"로그인 시도 횟수를 초과했습니다. {remaining}초 후 다시 시도하세요.",
            )

        completed = False
        try:
            verified = self._verify_credentials(username, password)
            completed = True
        finally:
            if not completed:
                self.rate_limiter.end_attempt(client_key)

        locked, retry_after = self.rate_limiter.finish_attempt(
            client_key, succeeded=verified
        )
        if verified:
            session = self.sessions.create_session(self.config.username.strip())
            logger.info("관리자 대시보드 로그인 성공 (user=%s, ip=%s)", session.username, client_key)
            return AuthAttemptResult(ok=True, session=session)

        safe_user = _sanitize_log_username(username)
        if locked:
            logger.error(
                "관리자 로그인 연속 실패로 IP 잠금 적용 (ip=%s, user=%s, lockout=%ds)",
                client_key,
                safe_user,
                retry_after,
            )
            return AuthAttemptResult(
                ok=False,
                locked=True,
                retry_after_seconds=retry_after,
                error_message=f"로그인 {self.config.max_failed_attempts}회 연속 실패로 {retry_after}초간 잠겼습니다.",
            )

        logger.warning("관리자 대시보드 로그인 실패 (user=%s, ip=%s)", safe_user, client_key)
        return AuthAttemptResult(
            ok=False,
            error_message="아이디 또는 비밀번호가 올바르지 않습니다.",
        )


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


def load_admin_auth_config_from_env() -> AdminAuthConfig:
    ttl_hours = _env_float("ADMIN_SESSION_TTL_HOURS", DEFAULT_SESSION_TTL_HOURS)
    return AdminAuthConfig(
        username=(os.getenv("ADMIN_USERNAME", "admin") or "admin").strip() or "admin",
        password=os.getenv("ADMIN_PASSWORD", ""),
        password_hash=os.getenv("ADMIN_PASSWORD_HASH", "").strip(),
        session_ttl_seconds=max(60, int(ttl_hours * 3600)),
        cookie_secure=_env_bool("ADMIN_COOKIE_SECURE", False),
        max_failed_attempts=max(
            1, _env_int("ADMIN_MAX_FAILED_ATTEMPTS", DEFAULT_MAX_FAILED_ATTEMPTS)
        ),
        lockout_seconds=max(
            10, _env_int("ADMIN_LOCKOUT_SECONDS", DEFAULT_LOCKOUT_SECONDS)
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
