"""전남학생교육수당 데이터셋 수동 수집·지오코딩·정적 번들 생성 CLI."""

from __future__ import annotations

import argparse
import logging
import os
import re
import time
from pathlib import Path

from pipeline.builder import load_existing_stores, write_seed_json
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
from pipeline.normalizer import load_records_from_file
from pipeline.notifier import create_notifier_from_env
from pipeline.scheduler import (
    SyncAlreadyRunningError,
    SyncProcessLock,
    execute_sync,
    load_min_retention_ratio_from_env,
)


class _FileRecordFetcher:
    """--source file 모드에서도 execute_sync의 보호 가드·이력·알림·프로세스 락을 재사용하기 위한 어댑터."""

    def __init__(self, input_file: Path) -> None:
        self.input_file = input_file
        self.last_source_total_count: int | None = None

    def fetch_full_with_categories(self, max_pages_per_category: int | None = None):
        records = load_records_from_file(self.input_file)
        self.last_source_total_count = len(records)
        return records


_ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _load_env_file_if_present(env_path: Path | None = None) -> None:
    """docker exec 수동 실행 시 ${DATA_DIR}/${APP_NAME}.env를 미설정 환경변수에 보완 로드한다."""
    if env_path is None:
        app_name = (os.getenv("APP_NAME") or "jeonnam-edumap-server").strip() or "jeonnam-edumap-server"
        data_dir = Path((os.getenv("DATA_DIR") or "/data").strip() or "/data")
        env_path = data_dir / f"{app_name}.env"

    if not env_path.is_file():
        return

    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return

    for raw_line in lines:
        trimmed = raw_line.strip()
        if not trimmed or trimmed.startswith("#") or "=" not in trimmed:
            continue
        key, val = trimmed.split("=", 1)
        key = key.strip()
        if not _ENV_KEY_RE.match(key):
            continue
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        if not os.environ.get(key):
            os.environ[key] = val


def _build_geocoder_client(provider: str) -> BaseGeocoderClient:
    if provider == "none":
        return NoOpGeocoderClient()
    if provider == "naver":
        return NaverGeocoderClient(
            client_id=os.getenv("NAVER_NCP_CLIENT_ID", ""),
            client_secret=os.getenv("NAVER_NCP_CLIENT_SECRET", ""),
        )
    return KakaoGeocoderClient(rest_api_key=os.getenv("KAKAO_REST_API_KEY", ""))


def _env_bool(name: str, default: bool = False) -> bool:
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


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    data_dir = Path((os.getenv("DATA_DIR") or "/data").strip() or "/data")
    default_geocoder = (os.getenv("GEOCODER_PROVIDER") or "kakao").strip().lower()
    if default_geocoder not in ("kakao", "naver", "none"):
        default_geocoder = "kakao"
    parser = argparse.ArgumentParser(
        description="전남학생교육수당 사용처 수집·정규화·지오코딩 및 정적 번들 빌더"
    )
    parser.add_argument(
        "--source",
        choices=("jge", "file"),
        default="jge",
        help="데이터 원천 (jge: jge.go.kr 실시간 수집, file: CSV/JSON 파일 입력)",
    )
    parser.add_argument(
        "--input-file",
        type=Path,
        default=None,
        help="--source file 지정 시 입력 CSV/JSON 파일 경로",
    )
    parser.add_argument(
        "--no-retry-failed",
        action="store_true",
        help="지오코딩 캐시의 기존 실패(lat=null) 항목 재시도를 건너뜀",
    )
    parser.add_argument(
        "--retry-failed-days",
        type=int,
        default=max(0, _env_int("GEOCODE_FAILED_RETRY_DAYS", 14)),
        help="실패 캐시 재시도 쿨다운 일수 (기본: 14일, 0이면 즉시 재시도)",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=None,
        help="테스트용 최대 수집 페이지 수 제한 (운영 기본 --output-dir 덮어쓰기 시 보호 차단)",
    )
    parser.add_argument(
        "--allow-partial-overwrite",
        action="store_true",
        help="--max-pages 부분 수집으로 기본 운영 --output-dir 덮어쓰기를 명시적으로 허용",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=max(0.0, _env_float("FETCH_DELAY_SECONDS", 0.4)),
        help="페이지 요청 간 대기 시간(초)",
    )
    parser.add_argument(
        "--geocoder",
        choices=("kakao", "naver", "none"),
        default=default_geocoder,
        help="지오코딩 공급자 (기본: kakao)",
    )
    parser.add_argument(
        "--checkpoint-every",
        type=int,
        default=max(1, _env_int("CHECKPOINT_EVERY", 100)),
        help="지오코딩 캐시 중간 저장 주기(건수)",
    )
    parser.add_argument(
        "--cache",
        type=Path,
        default=data_dir / "cache" / DEFAULT_GEOCODE_CACHE_DB_NAME,
        help="지오코딩 영속 캐시 파일 경로 (기본: geocode_cache.db SQLite, .json 지정 시 JSON 호환)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=data_dir / "public",
        help="manifest.json 및 stores.json.gz 출력 디렉토리",
    )
    parser.add_argument(
        "--history-db",
        type=Path,
        default=None,
        help="수집 이력 SQLite DB 경로 (미지정 시 <output-dir 부모>/history/edumap_history.db)",
    )
    parser.add_argument(
        "--seed-output",
        type=Path,
        default=None,
        help="선택: 안드로이드 앱 assets/seed_stores.json 출력 경로",
    )
    parser.add_argument(
        "--notify",
        action="store_true",
        help="완료/오류 시 notify-server로 알림 발송",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    _load_env_file_if_present()
    data_dir = Path((os.getenv("DATA_DIR") or "/data").strip() or "/data")
    configure_logging(
        role="cli",
        debug=_env_bool("DEBUG", False),
        data_dir=data_dir,
    )
    logger = logging.getLogger(__name__)
    args = parse_args(argv)
    if args.max_pages is not None:
        if args.max_pages <= 0:
            raise SystemExit("--max-pages 값은 1 이상의 정수여야 합니다.")
        default_public_dir = (data_dir / "public").resolve()
        default_history_db = (data_dir / "history" / "edumap_history.db").resolve()
        default_cache_db = (data_dir / "cache" / DEFAULT_GEOCODE_CACHE_DB_NAME).resolve()
        resolved_history_db = (
            args.history_db or (args.output_dir.parent / "history" / "edumap_history.db")
        ).resolve()
        if not args.allow_partial_overwrite:
            if args.output_dir.resolve() == default_public_dir:
                raise SystemExit(
                    f"--max-pages 부분 수집으로 기본 운영 출력 디렉토리({args.output_dir})를 덮어쓸 수 없습니다. "
                    "별도의 --output-dir을 지정하거나 --allow-partial-overwrite 플래그를 사용하세요."
                )
            if resolved_history_db == default_history_db:
                raise SystemExit(
                    f"--max-pages 부분 수집으로 기본 운영 이력 DB({resolved_history_db})를 갱신할 수 없습니다 "
                    "(운영 마스터 대량 삭제 방지). 별도의 --history-db를 지정하거나 --allow-partial-overwrite 플래그를 사용하세요."
                )
            if args.cache.resolve() == default_cache_db:
                raise SystemExit(
                    f"--max-pages 부분 수집으로 기본 운영 지오코딩 캐시({args.cache})를 사용할 수 없습니다. "
                    "별도의 --cache 경로를 지정하거나 --allow-partial-overwrite 플래그를 사용하세요."
                )
    logged_in_execute_sync = False
    notifier = None
    geocoder_client: BaseGeocoderClient | None = None

    try:
        notifier = (
            create_notifier_from_env(
                url=os.getenv("NOTIFY_API_URL", ""),
                app_key=os.getenv("NOTIFY_APP_KEY", ""),
                application_id=os.getenv("NOTIFY_APPLICATION_ID", "jeonnam-edumap-server"),
                debug=_env_bool("DEBUG", False),
            )
            if args.notify
            else None
        )

        if args.source == "file" and args.input_file is None:
            raise SystemExit("--source file 사용 시 --input-file 경로가 필요합니다.")

        fail_rate_threshold = _env_float("NOTIFY_GEOCODE_FAIL_RATE_THRESHOLD", 0.10)
        min_retention_ratio = load_min_retention_ratio_from_env()
        lock_path = args.output_dir.parent / ".sync.lock"
        # 프로세스 락을 먼저 획득한 뒤 캐시 프리로드와 이력 DB 초기화를 수행해 동시 실행 경합과 stale 캐시를 방지한다.
        with SyncProcessLock(lock_path):
            cache = GeocodeCache(args.cache)
            failed_csv = args.cache.parent / "failed_geocodes.csv"
            geocoder_client = _build_geocoder_client(args.geocoder)
            geocoder = StoreGeocoder(
                client=geocoder_client,
                cache=cache,
                failed_csv_path=failed_csv,
                checkpoint_every=args.checkpoint_every,
                retry_failed_cache=not args.no_retry_failed,
                failed_cache_retry_days=max(0, args.retry_failed_days),
            )

            history_db_path = args.history_db or (
                args.output_dir.parent / "history" / "edumap_history.db"
            )
            history_store = HistoryStore(history_db_path)

            if args.source == "file":
                fetcher = _FileRecordFetcher(args.input_file)
                logged_in_execute_sync = True
                outcome = execute_sync(
                    fetcher=fetcher,  # type: ignore[arg-type]
                    geocoder=geocoder,
                    public_dir=args.output_dir,
                    notifier=notifier,
                    notify_on_success=bool(args.notify),
                    geocode_fail_rate_threshold=fail_rate_threshold,
                    min_retention_ratio=min_retention_ratio,
                    history_store=history_store,
                    trigger_source="cli",
                    use_process_lock=False,
                )
                logged_in_execute_sync = False
            else:
                fetcher = JgeFetcher(delay_seconds=args.delay)
                try:
                    logged_in_execute_sync = True
                    outcome = execute_sync(
                        fetcher=fetcher,
                        geocoder=geocoder,
                        public_dir=args.output_dir,
                        notifier=notifier,
                        notify_on_success=bool(args.notify),
                        geocode_fail_rate_threshold=fail_rate_threshold,
                        max_pages=args.max_pages,
                        min_retention_ratio=min_retention_ratio,
                        history_store=history_store,
                        trigger_source="cli",
                        use_process_lock=False,
                    )
                    logged_in_execute_sync = False
                finally:
                    fetcher.close()

        if args.seed_output:
            stores = load_existing_stores(args.output_dir)
            if stores:
                write_seed_json(stores, args.seed_output)
        logger.info(
            "수동 CLI 수집 완료: source=%s, mode=%s, changed=%s, added=%d, removed=%d, updated=%d, total=%d, geocoded=%d, version=%s",
            args.source,
            outcome.mode,
            outcome.changed,
            outcome.added_count,
            outcome.removed_count,
            outcome.updated_count,
            outcome.total_count,
            outcome.geocoded_count,
            outcome.version,
        )
        return 0
    except SyncAlreadyRunningError as exc:
        logger.warning("수동 CLI 수집 건너뜀 (다른 프로세스에서 이미 실행 중): %s", exc)
        return 2
    except Exception as exc:
        if not logged_in_execute_sync:
            logger.exception("수동 CLI 수집 실패: %s: %s", type(exc).__name__, exc)
            if notifier is not None:
                try:
                    notifier.notify_error(
                        f"[전남학생교육수당 수동 CLI 수집 오류]\n"
                        f"오류: {type(exc).__name__}: {exc}"
                    )
                except Exception:
                    logger.exception("CLI 오류 알림 발송 중 추가 오류가 발생했습니다.")
        raise
    finally:
        if geocoder_client is not None:
            try:
                geocoder_client.close()
            except Exception:
                pass
        logging.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
