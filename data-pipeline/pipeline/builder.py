"""원자적(Atomic) 정적 번들 빌더 (stores.json.gz -> manifest.json) 및 시드 생성기."""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
import os
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Optional

from pipeline.normalizer import NormalizedStore

logger = logging.getLogger(__name__)

KST = timezone(timedelta(hours=9))
SCHEMA_VERSION = 1
DATA_FILE_NAME = "stores.json.gz"
MANIFEST_FILE_NAME = "manifest.json"


@dataclass(frozen=True)
class BuildArtifact:
    manifest: dict
    manifest_path: Path
    data_path: Path


def compute_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with file_path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_existing_manifest(output_dir: Path) -> Optional[dict]:
    manifest_path = output_dir / MANIFEST_FILE_NAME
    if not manifest_path.exists():
        return None
    try:
        return json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def load_existing_stores(output_dir: Path) -> list[NormalizedStore]:
    data_path = output_dir / DATA_FILE_NAME
    if not data_path.exists():
        return []
    try:
        with gzip.open(data_path, "rt", encoding="utf-8") as gz:
            raw_list = json.load(gz)
        if not isinstance(raw_list, list):
            logger.warning("기존 번들 형식이 리스트가 아닙니다(%s): 빈 목록으로 복구합니다.", data_path)
            return []
        return [NormalizedStore.from_dict(item) for item in raw_list]
    except (OSError, gzip.BadGzipFile, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        logger.warning("기존 번들(%s) 로드 실패, 전체 재동기화로 복구합니다: %s", data_path, exc)
        return []


def build_atomic_bundle(
    stores: list[NormalizedStore],
    output_dir: Path,
    now: Optional[datetime] = None,
    source_total_count: Optional[int] = None,
    is_manual_rebuild: bool = False,
) -> BuildArtifact:
    """stores.json.gz를 검증 후 먼저 교체하고, 마지막에 manifest.json을 원자적으로 교체한다."""
    output_dir.mkdir(parents=True, exist_ok=True)
    ts = (now or datetime.now(KST)).astimezone(KST)

    payload_dicts = [s.to_dict() for s in stores]
    json_bytes = json.dumps(
        payload_dicts,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")

    pid = os.getpid()
    data_path = output_dir / DATA_FILE_NAME
    data_tmp = output_dir / f"{DATA_FILE_NAME}.{pid}.tmp"
    manifest_path = output_dir / MANIFEST_FILE_NAME
    manifest_tmp = output_dir / f"{MANIFEST_FILE_NAME}.{pid}.tmp"

    try:
        # 1. 임시 gzip 작성(fsync 포함) 및 복원 무결성 검증
        with data_tmp.open("wb") as raw_fp:
            with gzip.GzipFile(
                filename="",
                mode="wb",
                fileobj=raw_fp,
                compresslevel=6,
                mtime=0,
            ) as gz:
                gz.write(json_bytes)
            raw_fp.flush()
            try:
                os.fsync(raw_fp.fileno())
            except OSError:
                pass

        with gzip.open(data_tmp, "rb") as gz:
            restored = json.loads(gz.read().decode("utf-8"))
            if len(restored) != len(stores):
                raise RuntimeError("GZIP 복원 검증 실패: 레코드 수가 일치하지 않습니다.")

        sha256_hex = compute_sha256(data_tmp)
        max_seq_no = max(
            source_total_count or 0,
            max((s.source_seq_no for s in stores), default=0),
        )
        geocoded_count = sum(
            1 for s in stores if s.latitude is not None and s.longitude is not None
        )
        ungeocoded_count = len(stores) - geocoded_count

        sigungu_counts = dict(sorted(Counter(s.sigungu for s in stores).items()))
        category_counts = dict(sorted(Counter(s.category for s in stores).items()))

        version = f"{ts.strftime('%Y%m%d-%H%M%S')}-{max_seq_no}"
        manifest = {
            "schemaVersion": SCHEMA_VERSION,
            "version": version,
            "generatedAt": ts.isoformat(timespec="seconds"),
            "maxSeqNo": max_seq_no,
            "totalCount": len(stores),
            "geocodedCount": geocoded_count,
            "ungeocodedCount": ungeocoded_count,
            "dataFile": DATA_FILE_NAME,
            "sha256": sha256_hex,
            "sigunguCounts": sigungu_counts,
            "categoryCounts": category_counts,
        }
        if is_manual_rebuild:
            manifest["manualRebuild"] = True

        manifest_payload = json.dumps(manifest, ensure_ascii=False, indent=2)
        with manifest_tmp.open("w", encoding="utf-8") as mfp:
            mfp.write(manifest_payload)
            mfp.flush()
            try:
                os.fsync(mfp.fileno())
            except OSError:
                pass

        # 2. 원자적 교체 순서 보장: stores.json.gz 먼저 교체 -> manifest.json 마지막 교체
        os.replace(data_tmp, data_path)
        os.replace(manifest_tmp, manifest_path)
    except Exception:
        for tmp in (data_tmp, manifest_tmp):
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass
        raise

    return BuildArtifact(
        manifest=manifest,
        manifest_path=manifest_path,
        data_path=data_path,
    )


def write_seed_json(stores: list[NormalizedStore], target_path: Path) -> None:
    """안드로이드 앱 내장용 assets/seed_stores.json을 생성한다."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.with_suffix(".json.tmp")
    tmp_path.write_text(
        json.dumps([s.to_dict() for s in stores], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.replace(tmp_path, target_path)
