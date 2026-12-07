"""notifier.py 단위 테스트."""

from __future__ import annotations

import requests

from pipeline.notifier import (
    NoOpNotifier,
    NotifyClient,
    NotifyConfig,
    create_notifier_from_env,
)


def test_notify_client_sends_exact_headers_and_payload():
    captured: list[dict] = []

    class FakeResp:
        status_code = 200
        text = '{"status":"ok"}'

    class FakeSession:
        def post(self, url, json=None, headers=None, timeout=None):
            captured.append(
                {"url": url, "json": json, "headers": headers, "timeout": timeout}
            )
            return FakeResp()

    client = NotifyClient(
        NotifyConfig(
            url="https://api.darkkaiser.com:2443/api/v1/notifications",
            app_key="secret-key",
            application_id="jeonnam-edumap-server",
            timeout_seconds=10.0,
        ),
        session=FakeSession(),  # type: ignore[arg-type]
    )

    assert client.notify("신규 +5건 갱신 완료") is True
    assert client.notify_error("DOM 구조 변경 감지") is True

    assert len(captured) == 2
    first = captured[0]
    assert first["headers"]["X-App-Key"] == "secret-key"
    assert first["headers"]["X-Application-Id"] == "jeonnam-edumap-server"
    assert first["headers"]["Content-Type"] == "application/json"
    assert first["json"] == {
        "application_id": "jeonnam-edumap-server",
        "message": "신규 +5건 갱신 완료",
        "error_occurred": False,
    }
    assert captured[1]["json"]["error_occurred"] is True


def test_notify_client_handles_non_2xx_and_network_errors_safely():
    class ErrorResp:
        status_code = 500
        text = "오류" * 200

    class FailingSession:
        def __init__(self, raise_exc: bool) -> None:
            self.raise_exc = raise_exc

        def post(self, *args, **kwargs):
            if self.raise_exc:
                raise requests.ConnectionError("connection refused")
            return ErrorResp()

    cfg = NotifyConfig(
        url="https://api.darkkaiser.com:2443/api/v1/notifications",
        app_key="k",
        application_id="jeonnam-edumap-server",
    )

    c1 = NotifyClient(cfg, session=FailingSession(False))  # type: ignore[arg-type]
    assert c1.notify_error("fail test") is False

    c2 = NotifyClient(cfg, session=FailingSession(True))  # type: ignore[arg-type]
    assert c2.notify("network fail test") is False


def test_create_notifier_from_env_falls_back_to_noop():
    notifier = create_notifier_from_env(url="", app_key="", debug=True)
    assert isinstance(notifier, NoOpNotifier)
    assert notifier.notify("hello") is False


def test_notify_client_uses_thread_local_sessions():
    import threading

    client = NotifyClient(
        NotifyConfig(
            url="https://api.darkkaiser.com:2443/api/v1/notifications",
            app_key="k",
            application_id="jeonnam-edumap-server",
        )
    )
    sessions: list[requests.Session] = []

    def _capture() -> None:
        sessions.append(client._get_session())

    t1 = threading.Thread(target=_capture)
    t2 = threading.Thread(target=_capture)
    t1.start()
    t2.start()
    t1.join(timeout=5)
    t2.join(timeout=5)
    assert len(sessions) == 2
    assert sessions[0] is not sessions[1]


def test_base_notifier_shutdown_executor_reinitializes_safely():
    """A-06: BaseNotifier.shutdown_executor()가 워커 풀을 안전하게 종료하고 이후 재사용 시 재생성한다."""
    from pipeline.notifier import BaseNotifier

    ex1 = BaseNotifier._get_executor()
    assert ex1 is not None
    BaseNotifier.shutdown_executor(wait=True)
    assert BaseNotifier._executor is None
    ex2 = BaseNotifier._get_executor()
    assert ex2 is not None and ex2 is not ex1
    BaseNotifier.shutdown_executor(wait=False)
    # shutdown_executor(wait=False) 후에도 세마포어가 정상 초기화되어 추가 비동기 호출이 가능해야 함
    assert BaseNotifier._pending_semaphore.acquire(blocking=False) is True
    BaseNotifier._pending_semaphore.release()
    BaseNotifier.shutdown_executor(wait=True)


def test_l5_notify_client_retries_transient_error_and_5xx_but_not_4xx():
    """L-5: NotifyClient가 일시 네트워크/5xx 오류 시 1회 재시도로 복구하고 4xx는 재시도하지 않음을 검증한다."""

    class Resp:
        def __init__(self, status_code: int, text: str = "") -> None:
            self.status_code = status_code
            self.text = text

    # 1. 첫 시도 네트워크 오류 -> 재시도 성공
    class FlakyNetSession:
        def __init__(self) -> None:
            self.calls = 0

        def post(self, *args, **kwargs):
            self.calls += 1
            if self.calls == 1:
                raise requests.ConnectionError("transient network drop")
            return Resp(200, "ok")

    s_net = FlakyNetSession()
    cfg = NotifyConfig(
        url="https://api.darkkaiser.com:2443/api/v1/notifications",
        app_key="k",
        max_retries=1,
        retry_delay_seconds=0.0,
    )
    assert NotifyClient(cfg, session=s_net).notify("retry net") is True  # type: ignore[arg-type]
    assert s_net.calls == 2

    # 2. 첫 시도 503 -> 재시도 성공
    class Flaky503Session:
        def __init__(self) -> None:
            self.calls = 0

        def post(self, *args, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return Resp(503, "busy")
            return Resp(200, "ok")

    s_503 = Flaky503Session()
    assert NotifyClient(cfg, session=s_503).notify_error("retry 503") is True  # type: ignore[arg-type]
    assert s_503.calls == 2

    # 3. 400 클라이언트 오류 -> 재시도 없이 1회만 호출
    class Bad400Session:
        def __init__(self) -> None:
            self.calls = 0

        def post(self, *args, **kwargs):
            self.calls += 1
            return Resp(400, "bad request")

    s_400 = Bad400Session()
    assert NotifyClient(cfg, session=s_400).notify("no retry 400") is False  # type: ignore[arg-type]
    assert s_400.calls == 1
