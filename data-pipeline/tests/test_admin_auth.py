"""admin_auth.py 단위 테스트."""

from __future__ import annotations

from pipeline.admin_auth import (
    AdminAuthConfig,
    AdminAuthenticator,
    SessionManager,
    hash_password,
    verify_password_hash,
)


def test_pbkdf2_password_hash_and_verify():
    encoded = hash_password("super-secret-pw!", iterations=20_000)
    assert encoded.startswith("pbkdf2_sha256$20000$")
    assert verify_password_hash("super-secret-pw!", encoded) is True
    assert verify_password_hash("wrong-pw", encoded) is False
    assert verify_password_hash("super-secret-pw!", "invalid-format") is False
    assert verify_password_hash("super-secret-pw!", "pbkdf2_sha256$100$aa$bb") is False


def test_authenticator_session_csrf_and_bruteforce_lockout():
    now = [1000.0]
    encoded = hash_password("my-admin-pass", iterations=20_000)
    auth = AdminAuthenticator(
        AdminAuthConfig(
            username="admin",
            password_hash=encoded,
            session_ttl_seconds=120,
            max_failed_attempts=3,
            lockout_seconds=300,
        ),
        time_provider=lambda: now[0],
    )

    # 1~2회 실패: 일반 실패
    r1 = auth.authenticate("admin", "bad1", "192.168.0.10")
    assert r1.ok is False and r1.locked is False
    r2 = auth.authenticate("admin", "bad2", "192.168.0.10")
    assert r2.ok is False and r2.locked is False

    # 3회 연속 실패: 잠금
    r3 = auth.authenticate("admin", "bad3", "192.168.0.10")
    assert r3.ok is False and r3.locked is True
    assert r3.retry_after_seconds == 300

    # 잠금 중에는 올바른 비밀번호라도 차단
    r_locked = auth.authenticate("admin", "my-admin-pass", "192.168.0.10")
    assert r_locked.ok is False and r_locked.locked is True

    # 301초 경과 후 잠금 해제 -> 로그인 성공
    now[0] += 301.0
    ok = auth.authenticate("admin", "my-admin-pass", "192.168.0.10")
    assert ok.ok is True and ok.session is not None

    # 세션 조회 및 CSRF 검증
    sess = auth.sessions.get_session(ok.session.token)
    assert sess is not None
    assert SessionManager.verify_csrf(sess, sess.csrf_token) is True
    assert SessionManager.verify_csrf(sess, "wrong-csrf") is False

    # TTL 만료 후 세션 자동 무효화
    now[0] += 121.0
    assert auth.sessions.get_session(ok.session.token) is None


def test_authenticator_blocks_when_unconfigured():
    auth = AdminAuthenticator(AdminAuthConfig(username="admin", password="", password_hash=""))
    res = auth.authenticate("admin", "", "127.0.0.1")
    assert res.ok is False
    assert "비밀번호가 설정되지 않아" in res.error_message


def test_password_length_cap_and_rate_limiter_window_and_inflight():
    now = [1000.0]
    encoded = hash_password("ok-pw", iterations=20_000)
    # 1024바이트 초과 비밀번호는 즉시 거부
    assert verify_password_hash("a" * 2048, encoded) is False

    auth = AdminAuthenticator(
        AdminAuthConfig(
            username="admin",
            password_hash=encoded,
            max_failed_attempts=2,
            lockout_seconds=60,
        ),
        time_provider=lambda: now[0],
    )
    # 1회 실패 후 윈도우 TTL(900초) 경과하면 카운트가 초기화되어 재실패해도 즉시 잠기지 않음
    r1 = auth.authenticate("admin", "wrong1", "10.0.0.1")
    assert r1.ok is False and r1.locked is False
    now[0] += 901.0
    r2 = auth.authenticate("admin", "wrong2", "10.0.0.1")
    assert r2.ok is False and r2.locked is False

    # 동시 시도 슬롯(in-flight)이 max_attempts에 도달하면 추가 동시 요청 차단
    assert auth.rate_limiter.try_begin_attempt("10.0.0.2") == 0
    assert auth.rate_limiter.try_begin_attempt("10.0.0.2") == 0
    assert auth.rate_limiter.try_begin_attempt("10.0.0.2") > 0
    auth.rate_limiter.end_attempt("10.0.0.2")
    auth.rate_limiter.end_attempt("10.0.0.2")


def test_e3_invalid_hash_warning_and_log_injection_sanitization(caplog):
    """E-3: 잘못된 ADMIN_PASSWORD_HASH 기동 시 오류 로그 및 로그인 실패 로그 개행 위조 차단을 검증한다."""
    import logging

    with caplog.at_level(logging.WARNING, logger="pipeline.admin_auth"):
        bad_auth = AdminAuthenticator(
            AdminAuthConfig(
                username="admin",
                password_hash="not-a-valid-pbkdf2-hash",
                max_failed_attempts=5,
            )
        )
        assert any("ADMIN_PASSWORD_HASH 형식" in rec.message and rec.levelno >= logging.ERROR for rec in caplog.records)

        caplog.clear()
        bad_auth.authenticate("evil\n2026-12-07 [INFO] 로그인 성공", "wrong", "192.168.0.5")
        warn_msgs = [rec.getMessage() for rec in caplog.records]
        assert warn_msgs
        assert all("\n" not in msg and "\r" not in msg for msg in warn_msgs)


def test_rate_limiter_lru_eviction_preserves_active_attacker():
    """max_entries 초과 시 활발히 실패 중인 IP가 아닌 가장 오래된 비활성 IP가 먼저 축출되어야 한다."""
    from pipeline.admin_auth import LoginRateLimiter

    now = [1000.0]
    limiter = LoginRateLimiter(
        max_attempts=5,
        lockout_seconds=300,
        time_provider=lambda: now[0],
        max_entries=100,
    )
    # attacker IP 먼저 1회 실패 후 99개 타 IP 채움 -> 총 100개
    limiter.record_failure("10.0.0.1")
    for i in range(2, 101):
        limiter.record_failure(f"10.0.0.{i}")
    # attacker IP가 다시 실패하면 LRU 맨 뒤로 이동해야 함
    limiter.record_failure("10.0.0.1")
    # 신규 IP 1개 추가 시 10.0.0.1이 아닌 가장 오래된 10.0.0.2가 축출되어야 함
    limiter.record_failure("10.0.0.101")
    assert "10.0.0.1" in limiter._state
    assert limiter._state["10.0.0.1"][0] == 2
    assert "10.0.0.2" not in limiter._state


def test_rate_limiter_preserves_locked_ip_on_eviction_and_invalid_hash_skips_lockout():
    """3-2: max_entries 초과 시 잠긴 IP 보호(미잠금 우선 축출) 및 잘못된 해시 형식 시 잠금 없는 명확한 오류 반환 검증."""
    from pipeline.admin_auth import LoginRateLimiter

    now = [1000.0]
    limiter = LoginRateLimiter(
        max_attempts=2,
        lockout_seconds=300,
        time_provider=lambda: now[0],
        max_entries=100,
    )
    # 가장 먼저 등록된 10.0.0.1을 잠금 상태로 전환
    limiter.record_failure("10.0.0.1")
    locked, _ = limiter.record_failure("10.0.0.1")
    assert locked is True
    # 100개 추가 IP로 max_entries 초과 유발 -> 잠긴 10.0.0.1은 유지되고 미잠금 10.0.0.2가 먼저 축출
    for i in range(2, 102):
        limiter.record_failure(f"10.0.0.{i}")
    assert "10.0.0.1" in limiter._state
    assert limiter.check_locked("10.0.0.1") > 0
    assert "10.0.0.2" not in limiter._state

    # 잘못된 ADMIN_PASSWORD_HASH 형식은 브루트포스 잠금 없이 명확한 설정 오류 메시지 반환
    cfg = AdminAuthConfig(
        username="admin",
        password_hash="invalid-hash-format",
        max_failed_attempts=2,
        lockout_seconds=60,
    )
    assert cfg.has_invalid_password_hash is True
    auth = AdminAuthenticator(cfg, time_provider=lambda: now[0])
    for _ in range(4):
        res = auth.authenticate("admin", "any", "192.168.1.9")
        assert res.ok is False
        assert res.locked is False
        assert "ADMIN_PASSWORD_HASH" in res.error_message


def test_session_and_rate_limiter_default_to_monotonic_clock():
    """NTP 벽시계 점프 영향을 차단하기 위해 기본 시계로 time.monotonic을 사용한다."""
    import time
    from pipeline.admin_auth import LoginRateLimiter

    sm = SessionManager()
    rl = LoginRateLimiter()
    assert sm._now is time.monotonic
    assert rl._now is time.monotonic


def test_rate_limiter_finish_attempt_is_atomic():
    """동시 시도 슬롯 해제와 실패 카운트/성공 초기화가 단일 락에서 원자적으로 반영되는지 검증한다."""
    from pipeline.admin_auth import LoginRateLimiter

    now = [1000.0]
    limiter = LoginRateLimiter(max_attempts=2, lockout_seconds=60, time_provider=lambda: now[0])
    assert limiter.try_begin_attempt("10.0.0.9") == 0
    assert limiter.try_begin_attempt("10.0.0.9") == 0
    assert limiter.try_begin_attempt("10.0.0.9") > 0

    locked, retry_after = limiter.finish_attempt("10.0.0.9", succeeded=False)
    assert locked is False and retry_after == 0
    # 1회 실패 + 1개 in_flight == max_attempts(2) 이므로 여전히 추가 시도 차단
    assert limiter.try_begin_attempt("10.0.0.9") > 0

    locked2, retry_after2 = limiter.finish_attempt("10.0.0.9", succeeded=False)
    assert locked2 is True and retry_after2 == 60
    assert limiter.check_locked("10.0.0.9") > 0
    assert limiter._in_flight.get("10.0.0.9", 0) == 0

    # 성공 시 상태 및 in_flight 동시 초기화
    now[0] += 61.0
    assert limiter.try_begin_attempt("10.0.0.9") == 0
    locked3, retry_after3 = limiter.finish_attempt("10.0.0.9", succeeded=True)
    assert locked3 is False and retry_after3 == 0
    assert "10.0.0.9" not in limiter._state
    assert limiter._in_flight.get("10.0.0.9", 0) == 0
