"""logging_config.py 단위 테스트."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from pipeline.logging_config import (
    DEFAULT_LOG_BACKUP_COUNT,
    DEFAULT_LOG_MAX_BYTES,
    KST,
    DailySizeRotatingFileHandler,
    KSTFormatter,
    LogConfig,
    configure_logging,
    load_log_config_from_env,
    resolve_log_filenames,
)


@pytest.fixture(autouse=True)
def _restore_root_logger():
    """테스트 종료 후 루트 로거 핸들러와 레벨을 원래 상태로 복원한다."""
    root = logging.getLogger()
    original_handlers = list(root.handlers)
    original_level = root.level
    yield
    for handler in list(root.handlers):
        if handler not in original_handlers:
            root.removeHandler(handler)
            try:
                handler.close()
            except Exception:
                pass
    for handler in original_handlers:
        if handler not in root.handlers:
            root.addHandler(handler)
    root.setLevel(original_level)


def test_resolve_log_filenames_server_and_cli():
    assert resolve_log_filenames("server") == (
        "jeonnam-edumap-server.log",
        "jeonnam-edumap-server.error.log",
    )
    assert resolve_log_filenames("cli") == (
        "jeonnam-edumap-server.cli.log",
        "jeonnam-edumap-server.cli-error.log",
    )


def test_configure_logging_writes_console_main_and_error_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    log_dir = tmp_path / "logs"
    result = configure_logging(
        role="server",
        config=LogConfig(
            enabled=True,
            log_dir=log_dir,
            level=logging.INFO,
            max_bytes=1024 * 1024,
            backup_count=5,
        ),
    )

    assert result.file_logging_active is True
    assert result.main_log_path == log_dir / "jeonnam-edumap-server.log"
    assert result.error_log_path == log_dir / "jeonnam-edumap-server.error.log"

    test_logger = logging.getLogger("pipeline.test_sample")
    test_logger.debug("디버그 메시지 숨김")
    test_logger.info("수집 시작 안내")
    test_logger.warning("지오코딩 재시도 경고")
    test_logger.error("치명적 크롤링 오류 발생")

    for h in result.handlers:
        h.flush()

    stdout = capsys.readouterr().out
    main_text = result.main_log_path.read_text(encoding="utf-8")
    error_text = result.error_log_path.read_text(encoding="utf-8")

    # 콘솔 & 전체 로그 파일에는 INFO/WARNING/ERROR 모두 기록, DEBUG 제외
    for text in (stdout, main_text):
        assert "디버그 메시지 숨김" not in text
        assert "수집 시작 안내" in text
        assert "지오코딩 재시도 경고" in text
        assert "치명적 크롤링 오류 발생" in text

    # 에러 전용 로그 파일에는 ERROR 이상만 기록
    assert "수집 시작 안내" not in error_text
    assert "지오코딩 재시도 경고" not in error_text
    assert "치명적 크롤링 오류 발생" in error_text


def test_configure_logging_cli_uses_separate_filenames(tmp_path: Path):
    log_dir = tmp_path / "logs"
    result = configure_logging(
        role="cli",
        config=LogConfig(
            enabled=True,
            log_dir=log_dir,
            level=logging.INFO,
            max_bytes=1024 * 1024,
            backup_count=5,
        ),
    )
    assert result.file_logging_active is True
    assert result.main_log_path == log_dir / "jeonnam-edumap-server.cli.log"
    assert result.error_log_path == log_dir / "jeonnam-edumap-server.cli-error.log"

    logging.getLogger("scripts.build_dataset").info("수동 CLI 수집 시작")
    logging.getLogger("scripts.build_dataset").error("수동 CLI 오류")
    for h in result.handlers:
        h.flush()

    assert "수동 CLI 수집 시작" in result.main_log_path.read_text(encoding="utf-8")
    assert "수동 CLI 오류" in result.error_log_path.read_text(encoding="utf-8")


def test_configure_logging_disabled_and_unwritable_fallback(tmp_path: Path):
    # 1. 비활성화 시 파일 생성 안 함
    disabled = configure_logging(
        role="server",
        config=LogConfig(
            enabled=False,
            log_dir=tmp_path / "disabled_logs",
            level=logging.INFO,
            max_bytes=1024,
            backup_count=3,
        ),
    )
    assert disabled.file_logging_active is False
    assert disabled.main_log_path is None
    assert not (tmp_path / "disabled_logs").exists()

    # 2. 디렉토리 대신 일반 파일 경로를 넘겨 OSError 유도 -> 크래시 없이 콘솔 폴백
    blocking_file = tmp_path / "not_a_dir"
    blocking_file.write_text("file", encoding="utf-8")
    fallback = configure_logging(
        role="server",
        config=LogConfig(
            enabled=True,
            log_dir=blocking_file,
            level=logging.INFO,
            max_bytes=1024,
            backup_count=3,
        ),
    )
    assert fallback.file_logging_active is False
    assert fallback.main_log_path is None
    assert len(fallback.handlers) == 1


def test_daily_size_rotating_handler_size_rotation_and_backup_cleanup(tmp_path: Path):
    fixed_now = datetime(2026, 12, 6, 10, 0, 0, tzinfo=KST)
    log_path = tmp_path / "jeonnam-edumap-server.log"

    handler = DailySizeRotatingFileHandler(
        filename=log_path,
        max_bytes=140,
        backup_count=2,
        now_provider=lambda: fixed_now,
    )
    handler.setFormatter(KSTFormatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S"))

    test_logger = logging.getLogger("test.size_rotation")
    test_logger.handlers.clear()
    test_logger.propagate = False
    test_logger.setLevel(logging.INFO)
    test_logger.addHandler(handler)

    try:
        for i in range(6):
            test_logger.info("로그테스트메시지-%02d-%s", i, "X" * 60)
        handler.flush()
    finally:
        test_logger.removeHandler(handler)
        handler.close()

    backups = sorted(p.name for p in tmp_path.glob("jeonnam-edumap-server.log.*"))
    assert log_path.exists()
    # backup_count=2 이므로 가장 최신 2개 백업만 남아야 함
    assert len(backups) == 2
    assert all(name.startswith("jeonnam-edumap-server.log.2026-12-06.") for name in backups)


def test_daily_size_rotating_handler_daily_and_hybrid_rotation(tmp_path: Path):
    current_time = [datetime(2026, 12, 6, 23, 59, 0, tzinfo=KST)]
    log_path = tmp_path / "jeonnam-edumap-server.log"

    handler = DailySizeRotatingFileHandler(
        filename=log_path,
        max_bytes=200,
        backup_count=10,
        now_provider=lambda: current_time[0],
    )
    handler.setFormatter(KSTFormatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S"))

    test_logger = logging.getLogger("test.daily_hybrid_rotation")
    test_logger.handlers.clear()
    test_logger.propagate = False
    test_logger.setLevel(logging.INFO)
    test_logger.addHandler(handler)

    try:
        # 12/06: 용량 초과로 1차 분할 발생 (.2026-12-06.1)
        test_logger.info("day1-first-%s", "A" * 100)
        test_logger.info("day1-second-%s", "B" * 100)

        # 12/07 자정 경과 -> 기존 12/06 잔여분은 .2026-12-06.2 로 이어서 백업
        current_time[0] = datetime(2026, 12, 7, 0, 1, 0, tzinfo=KST)
        test_logger.info("day2-only")

        # 12/08 자정 경과 -> 12/07 은 분할 이력이 없으므로 .2026-12-07 로 백업
        current_time[0] = datetime(2026, 12, 8, 0, 1, 0, tzinfo=KST)
        test_logger.info("day3-active")
        handler.flush()
    finally:
        test_logger.removeHandler(handler)
        handler.close()

    assert (tmp_path / "jeonnam-edumap-server.log.2026-12-06.1").exists()
    assert (tmp_path / "jeonnam-edumap-server.log.2026-12-06.2").exists()
    assert (tmp_path / "jeonnam-edumap-server.log.2026-12-07").exists()
    assert "day2-only" in (tmp_path / "jeonnam-edumap-server.log.2026-12-07").read_text(encoding="utf-8")
    assert "day3-active" in log_path.read_text(encoding="utf-8")


def test_daily_size_rotating_handler_detects_previous_day_existing_file_and_oversized_single_line(
    tmp_path: Path,
):
    yesterday = datetime(2026, 12, 5, 18, 0, 0, tzinfo=KST)
    today = datetime(2026, 12, 6, 9, 0, 0, tzinfo=KST)
    log_path = tmp_path / "jeonnam-edumap-server.log"
    log_path.write_text("2026-12-05 18:00:00 [INFO] 어제 로그\n", encoding="utf-8")
    ts = yesterday.timestamp()
    os.utime(log_path, (ts, ts))

    handler = DailySizeRotatingFileHandler(
        filename=log_path,
        max_bytes=50,  # 단일 메시지보다 작은 값으로도 무한 롤오버 없이 기록되어야 함
        backup_count=5,
        now_provider=lambda: today,
    )
    handler.setFormatter(KSTFormatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S"))

    test_logger = logging.getLogger("test.existing_yesterday")
    test_logger.handlers.clear()
    test_logger.propagate = False
    test_logger.setLevel(logging.INFO)
    test_logger.addHandler(handler)

    try:
        test_logger.info("오늘 매우 긴 단일 로그 메시지 %s", "Z" * 100)
        handler.flush()
    finally:
        test_logger.removeHandler(handler)
        handler.close()

    yesterday_backup = tmp_path / "jeonnam-edumap-server.log.2026-12-05"
    assert yesterday_backup.exists()
    assert "어제 로그" in yesterday_backup.read_text(encoding="utf-8")
    assert "오늘 매우 긴 단일 로그 메시지" in log_path.read_text(encoding="utf-8")


def test_load_log_config_from_env_parses_and_falls_back_safely(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("LOG_DIR", raising=False)
    monkeypatch.delenv("LOG_ENABLED", raising=False)
    monkeypatch.delenv("LOG_LEVEL", raising=False)
    monkeypatch.delenv("LOG_MAX_BYTES", raising=False)
    monkeypatch.delenv("LOG_BACKUP_COUNT", raising=False)
    monkeypatch.delenv("APP_NAME", raising=False)

    cfg = load_log_config_from_env(debug=False)
    assert cfg.enabled is True
    assert cfg.log_dir == tmp_path / "logs"
    assert cfg.level == logging.INFO
    assert cfg.max_bytes == DEFAULT_LOG_MAX_BYTES
    assert cfg.backup_count == DEFAULT_LOG_BACKUP_COUNT

    custom_dir = tmp_path / "custom_logs"
    monkeypatch.setenv("LOG_ENABLED", "false")
    monkeypatch.setenv("LOG_DIR", str(custom_dir))
    monkeypatch.setenv("LOG_LEVEL", "warning")
    monkeypatch.setenv("LOG_MAX_BYTES", "2048")
    monkeypatch.setenv("LOG_BACKUP_COUNT", "14")
    cfg2 = load_log_config_from_env(debug=True)
    assert cfg2.enabled is False
    assert cfg2.log_dir == custom_dir
    assert cfg2.level == logging.WARNING
    assert cfg2.max_bytes == 2048
    assert cfg2.backup_count == 14

    # 잘못된 값 -> 안전한 기본값 폴백
    monkeypatch.setenv("LOG_LEVEL", "INVALID_LEVEL")
    monkeypatch.setenv("LOG_MAX_BYTES", "not-a-number")
    monkeypatch.setenv("LOG_BACKUP_COUNT", "-5")
    cfg3 = load_log_config_from_env(debug=True)
    assert cfg3.level == logging.DEBUG
    assert cfg3.max_bytes == DEFAULT_LOG_MAX_BYTES
    assert cfg3.backup_count == 0


def test_daily_size_rotating_handler_enforces_max_total_bytes(tmp_path: Path):
    """백업 파일 총합이 max_total_bytes를 초과하면 backup_count 미만이어도 가장 오래된 백업부터 정리한다."""
    log_path = tmp_path / "jeonnam-edumap-server.log"
    current_time = [datetime(2026, 12, 6, 10, 0, 0, tzinfo=KST)]
    handler = DailySizeRotatingFileHandler(
        filename=log_path,
        max_bytes=120,
        backup_count=50,
        max_total_bytes=300,
        now_provider=lambda: current_time[0],
    )
    handler.setFormatter(KSTFormatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S"))
    test_logger = logging.getLogger("test.max_total_bytes")
    test_logger.handlers.clear()
    test_logger.propagate = False
    test_logger.setLevel(logging.INFO)
    test_logger.addHandler(handler)
    try:
        for i in range(6):
            test_logger.info("log-entry-%d-%s", i, "X" * 80)
        handler.flush()
    finally:
        test_logger.removeHandler(handler)
        handler.close()

    backups = sorted(tmp_path.glob("jeonnam-edumap-server.log.2026-12-06.*"))
    assert len(backups) >= 1
    assert sum(p.stat().st_size for p in backups) <= 300


def test_daily_size_rotating_handler_formats_record_only_once(tmp_path: Path):
    """로그 레코드 1건당 포매팅은 1회만 수행되어야 한다(이중 포매팅 제거)."""
    log_path = tmp_path / "jeonnam-edumap-server.log"

    class CountingFormatter(KSTFormatter):
        def __init__(self) -> None:
            super().__init__("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S")
            self.calls = 0

        def format(self, record: logging.LogRecord) -> str:
            self.calls += 1
            return super().format(record)

    fmt = CountingFormatter()
    handler = DailySizeRotatingFileHandler(
        filename=log_path,
        max_bytes=200,
        backup_count=5,
        now_provider=lambda: datetime(2026, 12, 6, 12, 0, 0, tzinfo=KST),
    )
    handler.setFormatter(fmt)

    test_logger = logging.getLogger("test.single_format")
    test_logger.handlers.clear()
    test_logger.propagate = False
    test_logger.setLevel(logging.INFO)
    test_logger.addHandler(handler)
    try:
        for i in range(5):
            test_logger.info("단일포매팅검증-%d-%s", i, "A" * 50)
        handler.flush()
    finally:
        test_logger.removeHandler(handler)
        handler.close()

    assert fmt.calls == 5


def test_daily_size_rotating_handler_preserves_error_backups_over_normal_backups(tmp_path: Path):
    """총 용량 상한 초과 시 날짜가 더 오래된 error 로그 백업보다 일반 로그 백업을 우선 정리한다."""
    log_path = tmp_path / "jeonnam-edumap-server.log"
    old_error_backup = tmp_path / "jeonnam-edumap-server.error.log.2026-12-01"
    old_error_backup.write_text("E" * 150, encoding="utf-8")

    # 일반 로그 백업이 여러 개 생성되어 총합이 max_total_bytes(320)를 초과하도록 유도
    handler = DailySizeRotatingFileHandler(
        filename=log_path,
        max_bytes=100,
        backup_count=50,
        max_total_bytes=320,
        now_provider=lambda: datetime(2026, 12, 6, 10, 0, 0, tzinfo=KST),
    )
    handler.setFormatter(KSTFormatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S"))

    test_logger = logging.getLogger("test.preserve_error_backup")
    test_logger.handlers.clear()
    test_logger.propagate = False
    test_logger.setLevel(logging.INFO)
    test_logger.addHandler(handler)
    try:
        for i in range(6):
            test_logger.info("일반로그폭주-%d-%s", i, "N" * 70)
        handler.flush()
    finally:
        test_logger.removeHandler(handler)
        handler.close()

    # 오래된 에러 백업은 우선 보호되어 남아 있어야 하고, 전체 백업 총합은 상한 이하여야 함
    assert old_error_backup.exists()
    all_backups = list(tmp_path.glob("*.log.2026-*"))
    assert sum(p.stat().st_size for p in all_backups) <= 320
