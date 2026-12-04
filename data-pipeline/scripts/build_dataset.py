"""전남학생교육수당 데이터셋 수동 수집·지오코딩·정적 번들 생성 CLI."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from pipeline.builder import build_atomic_bundle, write_seed_json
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
        help="기존 manifest의 maxSeqNo 기준 증분 수집 모드",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="공식 12개 카테고리 전체 재수집 모드",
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
    args = parse_args(argv)

    cache = GeocodeCache(args.cache)
    failed_csv = args.cache.parent / "failed_geocodes.csv"
    geocoder = StoreGeocoder(
        client=_build_geocoder_client(args.geocoder),
        cache=cache,
        failed_csv_path=failed_csv,
        checkpoint_every=args.checkpoint_every,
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
        full_sync=args.full or not args.incremental,
        notifier=notifier,
        notify_on_success=bool(args.notify),
        max_pages=args.max_pages,
    )
    logging.info(
        "수집 완료: mode=%s, changed=%s, added=%d, total=%d, geocoded=%d, version=%s",
        outcome.mode,
        outcome.changed,
        outcome.added_count,
        outcome.total_count,
        outcome.geocoded_count,
        outcome.version,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
