"""콘솔 및 일자별·용량별 하이브리드 로테이션 파일 로깅 설정 모듈."""

from __future__ import annotations

import logging
import logging.handlers
import os
import re
import sys
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

KST = timezone(timedelta(hours=9))

DEFAULT_APP_NAME = "jeonnam-edumap-server"
DEFAULT_LOG_MAX_BYTES = 10 * 1024 * 1024  # 10MB
DEFAULT_LOG_BACKUP_COUNT = 30
DEFAULT_LOG_MAX_TOTAL_MB = 256
DEFAULT_LOG_MAX_TOTAL_BYTES = DEFAULT_LOG_MAX_TOTAL_MB * 1024 * 1024
DEFAULT_LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
DEFAULT_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
_ANY_BACKUP_LOG_RE = re.compile(r"^.+?\.log\.(\d{4}-\d{2}-\d{2})(?:\.(\d+))?$")
_ERROR_BACKUP_LOG_RE = re.compile(r"(?:^|[.-])error\.log\.", re.IGNORECASE)


class KSTFormatter(logging.Formatter):
    """OS/컨테이너 타임존 설정과 무관하게 KST(UTC+9) 기준으로 시각을 기록하는 포매터."""

    def converter(self, timestamp: Optional[float]) -> time.struct_time:
        ts = time.time() if timestamp is None else timestamp
        return datetime.fromtimestamp(ts, tz=KST).timetuple()


class DailySizeRotatingFileHandler(logging.handlers.BaseRotatingHandler):
    """KST 자정 일자 로테이션 + 단일 파일 최대 용량 초과 시 분할 로테이션을 함께 지원하는 핸들러.

    백업 파일명 규칙:
    - 일자 변경 시(해당 날짜 백업이 아직 없는 경우): `<filename>.YYYY-MM-DD`
    - 동일 일자 내 용량 초과 시(또는 해당 날짜 백업이 이미 존재하는 경우): `<filename>.YYYY-MM-DD.<순번>`
    - 전체 백업 파일 수가 `backup_count`를 초과하면 가장 오래된 파일부터 자동 삭제한다.
    """

    def __init__(
        self,
        filename: str | os.PathLike[str],
        max_bytes: int = DEFAULT_LOG_MAX_BYTES,
        backup_count: int = DEFAULT_LOG_BACKUP_COUNT,
        encoding: str = "utf-8",
        delay: bool = False,
        now_provider: Optional[Callable[[], datetime]] = None,
        max_total_bytes: int = 0,
    ) -> None:
        self.max_bytes = max(0, int(max_bytes))
        self.backup_count = max(0, int(backup_count))
        self.max_total_bytes = max(0, int(max_total_bytes))
        self._now_provider = now_provider or (lambda: datetime.now(KST))

        path = Path(filename)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._current_date: date = self._detect_initial_date(path)

        super().__init__(
            filename=os.fspath(path),
            mode="a",
            encoding=encoding,
            delay=delay,
        )
        base_name = os.path.basename(self.baseFilename)
        self._backup_pattern = re.compile(
            rf"^{re.escape(base_name)}\.(\d{{4}}-\d{{2}}-\d{{2}})(?:\.(\d+))?$"
        )

    def _now(self) -> datetime:
        current = self._now_provider()
        if current.tzinfo is None:
            return current.replace(tzinfo=KST)
        return current.astimezone(KST)

    def _detect_initial_date(self, path: Path) -> date:
        try:
            st = path.stat()
            if st.st_size > 0:
                return datetime.fromtimestamp(st.st_mtime, tz=KST).date()
        except OSError:
            pass
        return self._now().date()

    def _should_rollover_for_message(self, formatted_msg: str) -> int:
        now = self._now()
        if now.date() > self._current_date:
            return 1

        if self.max_bytes > 0:
            if self.stream is None:
                self.stream = self._open()
            msg = f"{formatted_msg}{self.terminator}"
            msg_bytes = len(msg.encode(self.encoding or "utf-8", errors="replace"))
            self.stream.flush()
            try:
                current_size = os.fstat(self.stream.fileno()).st_size
            except (OSError, AttributeError, ValueError):
                self.stream.seek(0, os.SEEK_END)
                current_size = self.stream.tell()
            if current_size > 0 and current_size + msg_bytes > self.max_bytes:
                return 1

        return 0

    def shouldRollover(self, record: logging.LogRecord) -> int:
        return self._should_rollover_for_message(self.format(record))

    def emit(self, record: logging.LogRecord) -> None:
        """레코드를 1회만 포매팅해 롤오버 판별과 파일 기록을 동시에 수행한다(이중 포매팅 제거)."""
        try:
            formatted = self.format(record)
            if self._should_rollover_for_message(formatted):
                self.doRollover()
            if self.stream is None:
                self.stream = self._open()
            self.stream.write(formatted + self.terminator)
            self.flush()
        except Exception:
            self.handleError(record)

    def _existing_backups_for_date(self, date_str: str) -> list[tuple[int, Path]]:
        parent = Path(self.baseFilename).parent
        matched: list[tuple[int, Path]] = []
        try:
            entries = list(parent.iterdir())
        except OSError:
            return matched

        for entry in entries:
            if not entry.is_file():
                continue
            m = self._backup_pattern.match(entry.name)
            if not m or m.group(1) != date_str:
                continue
            seq = int(m.group(2)) if m.group(2) is not None else 0
            matched.append((seq, entry))
        return matched

    def _next_backup_path(self, date_str: str, *, date_changed: bool) -> Path:
        existing = self._existing_backups_for_date(date_str)
        base = Path(self.baseFilename)
        if date_changed and not existing:
            return base.with_name(f"{base.name}.{date_str}")
        next_seq = max((seq for seq, _ in existing), default=0) + 1
        return base.with_name(f"{base.name}.{date_str}.{next_seq}")

    def _cleanup_old_backups(self) -> None:
        parent = Path(self.baseFilename).parent
        try:
            entries = list(parent.iterdir())
        except OSError:
            return

        if self.backup_count > 0:
            backups: list[tuple[str, int, Path]] = []
            for entry in entries:
                if not entry.is_file():
                    continue
                m = self._backup_pattern.match(entry.name)
                if not m:
                    continue
                date_str = m.group(1)
                seq = int(m.group(2)) if m.group(2) is not None else 0
                backups.append((date_str, seq, entry))

            backups.sort(key=lambda item: (item[0], item[1]))
            excess = len(backups) - self.backup_count
            for _, _, old_path in backups[: max(0, excess)]:
                try:
                    old_path.unlink()
                except OSError:
                    pass

        # 로그 디렉토리 전체 백업 파일 용량 상한(max_total_bytes) 초과 시
        # 일반 로그 백업을 우선 정리하고 에러 로그 백업은 후순위로 보호한다.
        if self.max_total_bytes > 0:
            try:
                all_entries = list(parent.iterdir())
            except OSError:
                return
            all_backups: list[tuple[int, str, int, float, int, Path]] = []
            total_size = 0
            for entry in all_entries:
                if not entry.is_file():
                    continue
                m = _ANY_BACKUP_LOG_RE.match(entry.name)
                if not m:
                    continue
                try:
                    st = entry.stat()
                except OSError:
                    continue
                is_error_backup = 1 if _ERROR_BACKUP_LOG_RE.search(entry.name) else 0
                date_str = m.group(1)
                seq = int(m.group(2)) if m.group(2) is not None else 0
                all_backups.append((is_error_backup, date_str, seq, st.st_mtime, st.st_size, entry))
                total_size += st.st_size

            if total_size > self.max_total_bytes:
                all_backups.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
                for _, _, _, _, size, old_path in all_backups:
                    if total_size <= self.max_total_bytes:
                        break
                    try:
                        old_path.unlink()
                        total_size -= size
                    except OSError:
                        pass

    def doRollover(self) -> None:
        if self.stream:
            self.stream.close()
            self.stream = None

        now = self._now()
        today = now.date()
        date_changed = today > self._current_date
        rollover_date_str = self._current_date.strftime("%Y-%m-%d")

        base_path = Path(self.baseFilename)
        if base_path.exists():
            try:
                has_content = base_path.stat().st_size > 0
            except OSError:
                has_content = False
            if has_content:
                target_path = self._next_backup_path(
                    rollover_date_str,
                    date_changed=date_changed,
                )
                os.replace(base_path, target_path)

        self._current_date = today
        self._cleanup_old_backups()

        if not self.delay:
            self.stream = self._open()


@dataclass(frozen=True)
class LogConfig:
    enabled: bool
    log_dir: Path
    level: int
    max_bytes: int
    backup_count: int
    app_name: str = DEFAULT_APP_NAME
    max_total_bytes: int = DEFAULT_LOG_MAX_TOTAL_BYTES


@dataclass(frozen=True)
class ConfiguredLogging:
    level: int
    file_logging_active: bool
    log_dir: Optional[Path]
    main_log_path: Optional[Path]
    error_log_path: Optional[Path]
    handlers: tuple[logging.Handler, ...]


def _parse_bool(value: Optional[str], default: bool) -> bool:
    if value is None or not value.strip():
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _parse_int(value: Optional[str], default: int, *, minimum: int = 0) -> int:
    if value is None or not value.strip():
        return default
    try:
        parsed = int(value.strip())
    except ValueError:
        return default
    return max(minimum, parsed)


def _parse_level(value: Optional[str], *, debug: bool) -> int:
    if value and value.strip():
        name = value.strip().upper()
        level = logging.getLevelName(name)
        if isinstance(level, int):
            return level
    return logging.DEBUG if debug else logging.INFO


def resolve_log_filenames(
    role: str = "server",
    app_name: str = DEFAULT_APP_NAME,
) -> tuple[str, str]:
    """실행 역할(server | cli)에 따른 (전체 로그 파일명, 에러 전용 로그 파일명)을 반환한다."""
    prefix = (app_name or DEFAULT_APP_NAME).strip() or DEFAULT_APP_NAME
    if role == "cli":
        return f"{prefix}.cli.log", f"{prefix}.cli-error.log"
    return f"{prefix}.log", f"{prefix}.error.log"


def load_log_config_from_env(
    *,
    debug: bool = False,
    data_dir: Optional[Path] = None,
) -> LogConfig:
    """환경변수에서 파일 로깅 설정을 읽어 LogConfig를 생성한다."""
    base_data_dir = data_dir or Path(os.getenv("DATA_DIR", "/data"))
    raw_log_dir = (os.getenv("LOG_DIR") or "").strip()
    log_dir = Path(raw_log_dir) if raw_log_dir else (base_data_dir / "logs")

    app_name = (os.getenv("APP_NAME") or DEFAULT_APP_NAME).strip() or DEFAULT_APP_NAME
    enabled = _parse_bool(os.getenv("LOG_ENABLED"), True)
    level = _parse_level(os.getenv("LOG_LEVEL"), debug=debug)
    max_bytes = _parse_int(
        os.getenv("LOG_MAX_BYTES"),
        DEFAULT_LOG_MAX_BYTES,
        minimum=0,
    )
    backup_count = _parse_int(
        os.getenv("LOG_BACKUP_COUNT"),
        DEFAULT_LOG_BACKUP_COUNT,
        minimum=0,
    )
    max_total_mb = _parse_int(
        os.getenv("LOG_MAX_TOTAL_MB"),
        DEFAULT_LOG_MAX_TOTAL_MB,
        minimum=0,
    )
    return LogConfig(
        enabled=enabled,
        log_dir=log_dir,
        level=level,
        max_bytes=max_bytes,
        backup_count=backup_count,
        app_name=app_name,
        max_total_bytes=max_total_mb * 1024 * 1024,
    )


def configure_logging(
    *,
    role: str = "server",
    debug: bool = False,
    data_dir: Optional[Path] = None,
    config: Optional[LogConfig] = None,
    now_provider: Optional[Callable[[], datetime]] = None,
) -> ConfiguredLogging:
    """루트 로거에 콘솔(stdout) + 일자별·용량별 로테이션 파일 핸들러(전체/에러 2파일)를 설정한다."""
    effective = config or load_log_config_from_env(debug=debug, data_dir=data_dir)

    root = logging.getLogger()
    for existing in list(root.handlers):
        root.removeHandler(existing)
        try:
            existing.close()
        except Exception:
            pass

    formatter = KSTFormatter(fmt=DEFAULT_LOG_FORMAT, datefmt=DEFAULT_DATE_FORMAT)
    handlers: list[logging.Handler] = []

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(effective.level)
    console_handler.setFormatter(formatter)
    root.addHandler(console_handler)
    handlers.append(console_handler)

    main_log_path: Optional[Path] = None
    error_log_path: Optional[Path] = None
    file_logging_active = False

    if effective.enabled:
        main_name, error_name = resolve_log_filenames(
            role=role,
            app_name=effective.app_name,
        )
        candidate_main = effective.log_dir / main_name
        candidate_error = effective.log_dir / error_name
        created_file_handlers: list[logging.Handler] = []
        try:
            effective.log_dir.mkdir(parents=True, exist_ok=True)

            main_handler = DailySizeRotatingFileHandler(
                filename=candidate_main,
                max_bytes=effective.max_bytes,
                backup_count=effective.backup_count,
                encoding="utf-8",
                now_provider=now_provider,
                max_total_bytes=effective.max_total_bytes,
            )
            main_handler.setLevel(effective.level)
            main_handler.setFormatter(formatter)
            created_file_handlers.append(main_handler)

            error_handler = DailySizeRotatingFileHandler(
                filename=candidate_error,
                max_bytes=effective.max_bytes,
                backup_count=effective.backup_count,
                encoding="utf-8",
                now_provider=now_provider,
                max_total_bytes=effective.max_total_bytes,
            )
            error_handler.setLevel(logging.ERROR)
            error_handler.setFormatter(formatter)
            created_file_handlers.append(error_handler)

            for fh in created_file_handlers:
                root.addHandler(fh)
                handlers.append(fh)

            main_log_path = candidate_main
            error_log_path = candidate_error
            file_logging_active = True
        except OSError as exc:
            for fh in created_file_handlers:
                try:
                    fh.close()
                except Exception:
                    pass
            root.setLevel(effective.level)
            logging.getLogger(__name__).warning(
                "파일 로깅 초기화 실패 (dir=%s): %s — 콘솔 출력만으로 계속 실행합니다.",
                effective.log_dir,
                exc,
            )

    root.setLevel(effective.level)
    return ConfiguredLogging(
        level=effective.level,
        file_logging_active=file_logging_active,
        log_dir=effective.log_dir if file_logging_active else None,
        main_log_path=main_log_path,
        error_log_path=error_log_path,
        handlers=tuple(handlers),
    )
