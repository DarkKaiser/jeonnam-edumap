"""builder.py 단위 테스트."""

from __future__ import annotations

import gzip
import json
from datetime import datetime
from pathlib import Path

from pipeline.builder import (
    KST,
    build_atomic_bundle,
    compute_sha256,
    load_existing_manifest,
    load_existing_stores,
    write_seed_json,
)
from pipeline.normalizer import NormalizedStore


def test_build_atomic_bundle_and_roundtrip(tmp_path: Path):
    stores = [
        NormalizedStore(
            id="id001",
            source_seq_no=11257,
            name="비티알골프",
            category="SPORTS_GOODS",
            raw_category="스포츠용품점",
            sigungu="여수시",
            address="전남광주통합특별시 여수시 망마로61",
            latitude=34.7568,
            longitude=127.6612,
        ),
        NormalizedStore(
            id="id002",
            source_seq_no=11250,
            name="온라인예매처",
            category="ARTS_EXPERIENCE",
            raw_category="공연예매",
            sigungu="전남 외",
            address="온라인 예매",
            latitude=None,
            longitude=None,
        ),
    ]

    artifact = build_atomic_bundle(
        stores=stores,
        output_dir=tmp_path,
        now=datetime(2026, 12, 4, 3, 0, 0, tzinfo=KST),
    )

    assert artifact.data_path.exists()
    assert artifact.manifest_path.exists()
    assert not (tmp_path / "stores.json.gz.tmp").exists()
    assert not (tmp_path / "manifest.json.tmp").exists()

    manifest = load_existing_manifest(tmp_path)
    assert manifest is not None
    assert manifest["version"] == "20261204-030000-11257"
    assert manifest["maxSeqNo"] == 11257
    assert manifest["totalCount"] == 2
    assert manifest["geocodedCount"] == 1
    assert manifest["ungeocodedCount"] == 1
    assert manifest["dataFile"] == "stores.json.gz"
    assert manifest["sha256"] == compute_sha256(artifact.data_path)
    assert manifest["sigunguCounts"] == {"여수시": 1, "전남 외": 1}
    assert manifest["categoryCounts"] == {"ARTS_EXPERIENCE": 1, "SPORTS_GOODS": 1}

    restored = load_existing_stores(tmp_path)
    assert len(restored) == 2
    assert restored[0].id == "id001"
    assert restored[1].latitude is None

    # GZIP 원본 JSON 무결성 확인
    raw = json.loads(gzip.decompress(artifact.data_path.read_bytes()).decode("utf-8"))
    assert raw[0]["sourceSeqNo"] == 11257

    # 시드 JSON 생성 검증
    seed_path = tmp_path / "seed_stores.json"
    write_seed_json(stores, seed_path)
    seed_data = json.loads(seed_path.read_text(encoding="utf-8"))
    assert len(seed_data) == 2


def test_load_existing_stores_recovers_from_corrupted_gzip(tmp_path: Path):
    corrupted = tmp_path / "stores.json.gz"
    corrupted.write_bytes(b"not-a-valid-gzip-stream")
    assert load_existing_stores(tmp_path) == []
