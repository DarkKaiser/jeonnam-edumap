"""전남학생교육수당 데이터셋 수동 수집·지오코딩·정적 번들 생성 CLI."""

from __future__ import annotations

import argparse
import logging
import os
import re
import sys
from pathlib import Path

from pipeline.builder import build_atomic_bundle, load_existing_stores, write_seed_json
from pipeline.geocoder import (
    BaseGeocoderClient,
    GeocodeCache,
    KakaoGeocoderClient,
    NaverGeocoderClient,
    NoOpGeocoderClient,
    StoreGeocoder,
)
from pipeline.jge_fetcher import JgeFetcher
from pipeline.normalizer import load_records_from_file, normalize_records
from pipeline.notifier import create_notifier_from_env
from pipeline.scheduler import execute_sync


_ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _load_env_file_if_present(env_path: Path | None = None) -> None:
    """docker exec 수동 실행 시 ${DATA_DIR}/${APP_NAME}.env를 미설정 환경변수에 보완 로드한다."""
    if env_path is None:
        app_name = os.getenv("APP_NAME", "jeonnam-edumap-server")
        data_dir = Path(os.getenv("DATA_DIR", "/data"))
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


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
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
        "--incremental",
        action="store_true",
        help="기존 매장 고유 ID 기반 증분 수집 모드",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="공식 12개 카테고리 전체 재수집 모드",
    )
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        help="지오코딩 캐시의 기존 실패(lat=null) 항목을 재시도 (--full 시 기본 활성화)",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=None,
        help="테스트용 최대 수집 페이지 수 제한",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=float(os.getenv("FETCH_DELAY_SECONDS", "0.4")),
        help="페이지 요청 간 대기 시간(초)",
    )
    parser.add_argument(
        "--geocoder",
        choices=("kakao", "naver", "none"),
        default=os.getenv("GEOCODER_PROVIDER", "kakao"),
        help="지오코딩 공급자 (기본: kakao)",
    )
    parser.add_argument(
        "--checkpoint-every",
        type=int,
        default=int(os.getenv("CHECKPOINT_EVERY", "100")),
        help="지오코딩 캐시 중간 저장 주기(건수)",
    )
    parser.add_argument(
        "--cache",
        type=Path,
        default=Path(os.getenv("DATA_DIR", "/data")) / "cache" / "geocode_cache.json",
        help="지오코딩 영속 캐시 JSON 파일 경로",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(os.getenv("DATA_DIR", "/data")) / "public",
        help="manifest.json 및 stores.json.gz 출력 디렉토리",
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
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        stream=sys.stdout,
    )
    _load_env_file_if_present()
    args = parse_args(argv)

    full_sync = args.full or not args.incremental
    retry_failed_cache = args.retry_failed or (args.source == "jge" and full_sync)

    cache = GeocodeCache(args.cache)
    failed_csv = args.cache.parent / "failed_geocodes.csv"
    geocoder = StoreGeocoder(
        client=_build_geocoder_client(args.geocoder),
        cache=cache,
        failed_csv_path=failed_csv,
        checkpoint_every=args.checkpoint_every,
        retry_failed_cache=retry_failed_cache,
    )

    notifier = (
        create_notifier_from_env(
            url=os.getenv("NOTIFY_API_URL", ""),
            app_key=os.getenv("NOTIFY_APP_KEY", ""),
            application_id=os.getenv("NOTIFY_APPLICATION_ID", "jeonnam-edumap-server"),
            debug=True,
        )
        if args.notify
        else None
    )

    if args.source == "file":
        if args.input_file is None:
            raise SystemExit("--source file 사용 시 --input-file 경로가 필요합니다.")
        raw_records = load_records_from_file(args.input_file)
        stores = normalize_records(raw_records)
        stats = geocoder.geocode_all(stores)
        artifact = build_atomic_bundle(stores, args.output_dir)
        if args.seed_output:
            write_seed_json(stores, args.seed_output)
        logging.info(
            "파일 기반 번들 빌드 완료: version=%s, total=%d, geocoded=%d, failed=%d",
            artifact.manifest["version"],
            artifact.manifest["totalCount"],
            stats.succeeded,
            stats.failed,
        )
        return 0

    fetcher = JgeFetcher(delay_seconds=args.delay)
    outcome = execute_sync(
        fetcher=fetcher,
        geocoder=geocoder,
        public_dir=args.output_dir,
        full_sync=full_sync,
        notifier=notifier,
        notify_on_success=bool(args.notify),
        max_pages=args.max_pages,
    )
    if args.seed_output:
        stores = load_existing_stores(args.output_dir)
        if stores:
            write_seed_json(stores, args.seed_output)
    logging.info(
        "수집 완료: mode=%s, changed=%s, added=%d, removed=%d, total=%d, geocoded=%d, version=%s",
        outcome.mode,
        outcome.changed,
        outcome.added_count,
        outcome.removed_count,
        outcome.total_count,
        outcome.geocoded_count,
        outcome.version,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
