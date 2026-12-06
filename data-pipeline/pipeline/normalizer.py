"""전남광주통합특별시 주소 정규화, 공식 12개 업종 매핑, 중복 제거 및 파일 로더."""

from __future__ import annotations

import csv
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

from pipeline.categories import (
    JEONNAM_22_SIGUNGU,
    JEONNAM_SIGUNGU_ALIAS,
    resolve_category_code,
)
from pipeline.jge_fetcher import RawStoreRecord

OFFICIAL_METRO_PREFIX = "전남광주통합특별시"

# 다양한 비정규/오타 광역 접두사 패턴 (실측 오타: 잔라남도, 전감광주통합특별시, 광주통합 등 포함)
_PREFIX_PATTERN = re.compile(
    r"^(?:"
    r"전[남감]\s*광주\s*통합\s*특별시|"
    r"전[남감]\s*광주\s*특별\s*통합시|"
    r"전[남감]\s*광주\s*특별시|"
    r"전[남감]\s*광주\s*통합시|"
    r"광주\s*전남\s*통합\s*특별시|"
    r"광주\s*통합\s*특별시|"
    r"광주\s*통합|"
    r"전라남도|"
    r"잔라남도|"
    r"전남(?=\s*(?:목포|여수|순천|나주|광양|담양|곡성|구례|고흥|보성|화순|장흥|강진|해남|영암|무안|함평|영광|장성|완도|진도|신안))|"
    r"광주시(?=\s*(?:목포|여수|순천|나주|광양|담양|곡성|구례|고흥|보성|화순|장흥|강진|해남|영암|무안|함평|영광|장성|완도|진도|신안))|"
    r"광주(?=\s+(?:목포|여수|순천|나주|광양|담양|곡성|구례|고흥|보성|화순|장흥|강진|해남|영암|무안|함평|영광|장성|완도|진도|신안))"
    r")(?:\s+|(?=[가-힣]))"
)

_WHITESPACE_RE = re.compile(r"\s+")
_SIGUNGU_SHORT_TO_FULL = {s[:-1]: s for s in JEONNAM_22_SIGUNGU}
# '완도군.읍', '영광군, 읍' -> '완도읍', '영광읍' 보정 패턴
_SIGUNGU_DOT_EUP_RE = re.compile(r"^([가-힣]{2,3})(?:군|시)\s*[.,]\s*읍(?=\s|$)")
# 구 지번 '1050의 1번지', '1372의16' -> '1050-1번지', '1372-16'
_OLD_LOT_UI_RE = re.compile(r"(\d+)\s*의\s*(\d+)")


@dataclass
class NormalizedStore:
    id: str
    source_seq_no: int
    name: str
    category: str
    raw_category: str
    sigungu: str
    address: str
    phone: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "sourceSeqNo": self.source_seq_no,
            "name": self.name,
            "category": self.category,
            "rawCategory": self.raw_category,
            "sigungu": self.sigungu,
            "address": self.address,
            "phone": self.phone,
            "latitude": self.latitude,
            "longitude": self.longitude,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "NormalizedStore":
        return cls(
            id=str(data["id"]),
            source_seq_no=int(data.get("sourceSeqNo", 0)),
            name=str(data["name"]),
            category=str(data["category"]),
            raw_category=str(data.get("rawCategory", "")),
            sigungu=str(data["sigungu"]),
            address=str(data["address"]),
            phone=data.get("phone"),
            latitude=data.get("latitude"),
            longitude=data.get("longitude"),
        )


def normalize_sigungu(region: Optional[str], address: str = "") -> str:
    """원본 지역 컬럼과 주소에서 표준 시·군명(22개 시·군 또는 '전남 외')을 추출한다."""
    if region:
        cleaned = _WHITESPACE_RE.sub(" ", region.strip())
        if cleaned in JEONNAM_SIGUNGU_ALIAS:
            return JEONNAM_SIGUNGU_ALIAS[cleaned]
        compact = cleaned.replace(" ", "")
        if compact in JEONNAM_SIGUNGU_ALIAS:
            return JEONNAM_SIGUNGU_ALIAS[compact]

    # 지역 컬럼이 모호하면 주소에서 전남 22개 시·군 검색
    for sigungu in JEONNAM_22_SIGUNGU:
        if sigungu in address:
            return sigungu

    return "전남 외"


def normalize_address(raw_address: str, sigungu: str) -> str:
    """주소를 공식 표기('전남광주통합특별시 {시·군} {상세주소}')로 정규화한다."""
    addr = _WHITESPACE_RE.sub(" ", (raw_address or "").strip())
    if not addr:
        return ""

    # '전남 외' 지역은 원문 주소를 보존하되 구 지번 '111의1' 표기만 정리
    if sigungu == "전남 외":
        return _OLD_LOT_UI_RE.sub(r"\1-\2", addr)

    # 광역 접두사 제거 후 본문만 분리 (이중 접두사 방어를 위해 최대 2회 반복)
    body = addr
    for _ in range(2):
        stripped = _PREFIX_PATTERN.sub("", body).strip()
        if stripped == body:
            break
        body = stripped

    # '완도군.읍 ...' / '영광군, 읍 ...' -> '완도읍 ...' 보정
    dot_eup_match = _SIGUNGU_DOT_EUP_RE.match(body)
    detected_sigungu: Optional[str] = None
    if dot_eup_match:
        short_name = dot_eup_match.group(1)
        if short_name in _SIGUNGU_SHORT_TO_FULL:
            detected_sigungu = _SIGUNGU_SHORT_TO_FULL[short_name]
            body = f"{short_name}읍{body[dot_eup_match.end():]}".strip()

    # 본문 앞부분에 이미 표준 시·군명이 있는지 확인 ('순천시옥천길'처럼 공백 누락도 분리하되 '광양시청로'·'나주시청길' 등 행정기관 도로명 보호)
    if detected_sigungu is None:
        for full_name in JEONNAM_22_SIGUNGU:
            if body.startswith(full_name):
                rest = body[len(full_name) :]
                if not rest or rest[0].isspace():
                    detected_sigungu = full_name
                    body = rest.strip()
                    break
                if re.match(r"^[가-힣0-9]", rest) and not re.match(
                    r"^청(?:로|길|앞|별관|광장|서|사|\d)", rest
                ):
                    detected_sigungu = full_name
                    body = rest.strip()
                    break

    # '목포 산정동...' 같이 약칭으로 시작하는 경우 보정
    if detected_sigungu is None:
        first_token = body.split(" ", 1)[0] if body else ""
        if first_token in _SIGUNGU_SHORT_TO_FULL:
            detected_sigungu = _SIGUNGU_SHORT_TO_FULL[first_token]
            body = body[len(first_token) :].strip()

    # 구 지번 '1050의 1' -> '1050-1' 정규화
    body = _OLD_LOT_UI_RE.sub(r"\1-\2", body)

    final_sigungu = detected_sigungu or sigungu
    if body:
        return f"{OFFICIAL_METRO_PREFIX} {final_sigungu} {body}"
    return f"{OFFICIAL_METRO_PREFIX} {final_sigungu}"


def generate_stable_id(sigungu: str, name: str, address: str) -> str:
    """재수집 시에도 즐겨찾기가 유지되도록 정규화 키 기반 12자리 안정 해시 ID를 생성한다."""
    norm_name = re.sub(r"[^0-9a-zA-Z가-힣]", "", name).lower()
    norm_addr = re.sub(r"[^0-9a-zA-Z가-힣]", "", address).lower()
    seed = f"{sigungu}|{norm_name}|{norm_addr}"
    return hashlib.sha1(seed.encode("utf-8")).hexdigest()[:12]


def compute_raw_record_id(rec: RawStoreRecord) -> str:
    """원본 레코드를 정규화한 뒤 generate_stable_id와 100% 동일한 매장 고유 ID를 계산한다."""
    name = _WHITESPACE_RE.sub(" ", (rec.name or "").strip())
    sigungu = normalize_sigungu(rec.region, rec.address)
    address = normalize_address(rec.address, sigungu)
    return generate_stable_id(sigungu, name, address)


def normalize_records(records: Iterable[RawStoreRecord]) -> list[NormalizedStore]:
    """원본 레코드들을 정규화·분류하고 중복을 제거한다."""
    by_id: dict[str, tuple[NormalizedStore, bool]] = {}
    for rec in records:
        name = _WHITESPACE_RE.sub(" ", (rec.name or "").strip())
        if not name:
            continue
        sigungu = normalize_sigungu(rec.region, rec.address)
        address = normalize_address(rec.address, sigungu)
        raw_category = _WHITESPACE_RE.sub(" ", (rec.raw_category or "").strip())
        has_official_label = bool((rec.official_category_label or "").strip())
        category = resolve_category_code(
            official_label=rec.official_category_label,
            raw_category=raw_category,
        )
        phone = (rec.phone or "").strip() or None
        store_id = generate_stable_id(sigungu, name, address)

        candidate = NormalizedStore(
            id=store_id,
            source_seq_no=rec.source_seq_no,
            name=name,
            category=category,
            raw_category=raw_category,
            sigungu=sigungu,
            address=address,
            phone=phone,
        )
        existing_entry = by_id.get(store_id)
        if existing_entry is None:
            by_id[store_id] = (candidate, has_official_label)
        else:
            existing, existing_has_official = existing_entry
            # 공식 카테고리 라벨 보유 -> 비-OTHER 분류 -> 기존 수집본 유지 우선순위
            existing_rank = (
                1 if existing_has_official else 0,
                1 if existing.category != "OTHER" else 0,
            )
            candidate_rank = (
                1 if has_official_label else 0,
                1 if candidate.category != "OTHER" else 0,
            )
            if candidate_rank > existing_rank:
                by_id[store_id] = (candidate, has_official_label)

    return sorted(
        (store for store, _ in by_id.values()),
        key=lambda s: (s.sigungu, s.name, s.address, s.id),
    )


def load_records_from_file(file_path: Path) -> list[RawStoreRecord]:
    """CSV 또는 JSON 보조 입력 파일에서 RawStoreRecord 목록을 로드한다."""
    suffix = file_path.suffix.lower()
    if suffix == ".json":
        data = json.loads(file_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "stores" in data:
            data = data["stores"]
        records: list[RawStoreRecord] = []
        for idx, item in enumerate(data, start=1):
            records.append(
                RawStoreRecord(
                    source_seq_no=int(item.get("sourceSeqNo") or item.get("번호") or idx),
                    region=str(item.get("sigungu") or item.get("지역") or ""),
                    name=str(item.get("name") or item.get("상호명") or item.get("가맹점명") or ""),
                    raw_category=str(item.get("rawCategory") or item.get("업종") or ""),
                    address=str(item.get("address") or item.get("주소") or item.get("도로명주소") or ""),
                    official_category_label=item.get("category") or item.get("분류"),
                    phone=item.get("phone") or item.get("전화번호"),
                )
            )
        return records

    if suffix == ".csv":
        records = []
        with file_path.open("r", encoding="utf-8-sig", newline="") as fp:
            reader = csv.DictReader(fp)
            for idx, row in enumerate(reader, start=1):
                seq_raw = (row.get("번호") or row.get("sourceSeqNo") or "").strip()
                seq_no = int(seq_raw) if seq_raw.isdigit() else idx
                records.append(
                    RawStoreRecord(
                        source_seq_no=seq_no,
                        region=(row.get("지역") or row.get("시군") or row.get("sigungu") or "").strip(),
                        name=(row.get("상호명") or row.get("가맹점명") or row.get("name") or "").strip(),
                        raw_category=(row.get("업종") or row.get("rawCategory") or "").strip(),
                        address=(
                            row.get("주소")
                            or row.get("도로명주소")
                            or row.get("소재지")
                            or row.get("address")
                            or ""
                        ).strip(),
                        official_category_label=(row.get("분류") or row.get("category") or "").strip() or None,
                        phone=(row.get("전화번호") or row.get("phone") or "").strip() or None,
                    )
                )
        return records

    raise ValueError(f"지원하지 않는 입력 파일 형식입니다: {file_path.suffix}")
