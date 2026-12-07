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
    r"전남(?=\s+)|"
    r"광주시(?=\s*(?:목포|여수|순천|나주|광양|담양|곡성|구례|고흥|보성|화순|장흥|강진|해남|영암|무안|함평|영광|장성|완도|진도|신안))|"
    r"광주(?=\s+(?:목포|여수|순천|나주|광양|담양|곡성|구례|고흥|보성|화순|장흥|강진|해남|영암|무안|함평|영광|장성|완도|진도|신안))"
    r")(?:\s+|(?=[가-힣]))"
)

_WHITESPACE_RE = re.compile(r"\s+")
_SIGUNGU_SHORT_TO_FULL = {s[:-1]: s for s in JEONNAM_22_SIGUNGU}
# 시·군 약칭과 우연히 일치하는 건물·상가 첫 토큰 오분리 방지용 접미 단어
_NON_REGION_BUILDING_PREFIX_RE = re.compile(
    r"^(?:아파트|상가|빌딩|주택|맨션|타운|빌라|프라자|타워|센터|오피스텔|스퀘어|파크|팰리스|몰|마트|식당|학원|서점|문구|상회|병원|약국|교회|성당|호텔|모텔|펜션|리조트|주차장|공원|광장|백화점|아울렛)(?:$|[\s\d가-힣])"
)
# 타 시·군 약칭 오탐 방지를 위한 행정구역/도로명 시작 토큰 판별 (가운뎃점 '5·18로', '3·1길' 포함)
_ADMIN_OR_ROAD_TOKEN_RE = re.compile(r"^[가-힣0-9·]+(?:읍|면|동|리|가|대로|로|길)$")
# 광역 접두사('전남광주통합특별시' 등) 제거 후 남는 광주 5개 구 보호 패턴
_GWANGJU_5GU_PREFIX_RE = re.compile(r"^(?:동|서|남|북|광산)구(?:\s+|(?=[가-힣]))")
# '완도군.읍', '영광군, 읍' -> '완도읍', '영광읍' 보정 패턴
_SIGUNGU_DOT_EUP_RE = re.compile(r"^([가-힣]{2,3})(?:군|시)\s*[.,]\s*읍(?=\s|$)")
# 구 지번 '1050의 1번지', '1372의16' -> '1050-1번지', '1372-16'
_OLD_LOT_UI_RE = re.compile(r"(\d+)\s*의\s*(\d+)")
# 타 광역시·도 접두사 감지 (원본 지역 컬럼에 전남 시·군이 오기입된 관외 주소 보호 — 정식명·약칭·광주 5개 구 포함)
_OUTSIDE_METRO_PREFIX_RE = re.compile(
    r"^(?:"
    r"서울특별시|서울시|서울(?=\s+[가-힣]+구)|"
    r"부산광역시|부산시|부산(?=\s+[가-힣]+(?:구|군))|"
    r"대구광역시|대구시|대구(?=\s+[가-힣]+(?:구|군))|"
    r"인천광역시|인천시|인천(?=\s+[가-힣]+(?:구|군))|"
    r"광주광역시|광주시(?=\s+(?:동|서|남|북|광산)구)|광주(?=\s+(?:동|서|남|북|광산)구)|"
    r"대전광역시|대전시|대전(?=\s+[가-힣]+구)|"
    r"울산광역시|울산시|울산(?=\s+[가-힣]+(?:구|군))|"
    r"세종특별자치시|세종시|세종(?=\s+[가-힣]+(?:읍|면|동|로|길))|"
    r"경기도|경기(?=\s+[가-힣]+(?:시|군))|"
    r"강원특별자치도|강원도|강원(?=\s+[가-힣]+(?:시|군))|"
    r"충청북도|충북(?=\s+[가-힣]+(?:시|군))|"
    r"충청남도|충남(?=\s+[가-힣]+(?:시|군))|"
    r"전북특별자치도|전라북도|전북(?=\s+[가-힣]+(?:시|군))|"
    r"경상북도|경북(?=\s+[가-힣]+(?:시|군))|"
    r"경상남도|경남(?=\s+[가-힣]+(?:시|군))|"
    r"제주특별자치도|제주도|제주(?=\s+(?:제주시|서귀포시))"
    r")(?:\s+|(?=[가-힣]))"
)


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


def _strip_metro_prefixes(text: str) -> str:
    """주소 앞부분의 광역 접두사를 최대 2회 제거한다."""
    body = text
    for _ in range(2):
        stripped = _PREFIX_PATTERN.sub("", body).strip()
        if stripped == body:
            break
        body = stripped
    return body


def _is_outside_metro_address(addr: str) -> bool:
    """주소 원문 또는 광역 접두사 제거 후 본문이 타 광역시·도 또는 광주 5개 구에 해당하는지 판별한다."""
    if not addr:
        return False
    if _OUTSIDE_METRO_PREFIX_RE.match(addr):
        return True
    body = _strip_metro_prefixes(addr)
    if body != addr and (
        _OUTSIDE_METRO_PREFIX_RE.match(body) or _GWANGJU_5GU_PREFIX_RE.match(body)
    ):
        return True
    return False


def _detect_leading_sigungu(
    body: str,
    *,
    hint_sigungu: Optional[str] = None,
) -> tuple[Optional[str], str]:
    """광역 접두사가 제거된 주소 앞부분에서 전남 22개 시·군을 추출하고 (시·군명, 나머지 본문)을 반환한다."""
    if not body:
        return None, body

    # '완도군.읍 ...' / '영광군, 읍 ...' -> '완도읍 ...' 보정
    dot_eup_match = _SIGUNGU_DOT_EUP_RE.match(body)
    if dot_eup_match:
        short_name = dot_eup_match.group(1)
        if short_name in _SIGUNGU_SHORT_TO_FULL:
            return (
                _SIGUNGU_SHORT_TO_FULL[short_name],
                f"{short_name}읍{body[dot_eup_match.end():]}".strip(),
            )

    # 본문 앞부분 표준 시·군명 ('순천시옥천길' 공백 누락 분리, '광양시청로'·'광양시청 광장'·'여수시외버스터미널'·'순천시민로'·'목포시립도서관'·'목포시장로' 보호)
    for full_name in JEONNAM_22_SIGUNGU:
        if body.startswith(full_name):
            rest = body[len(full_name) :]
            if not rest or rest[0].isspace():
                return full_name, rest.strip()
            if re.match(r"^[가-힣0-9]", rest) and not re.match(
                r"^(?:청(?:\s|로|길|앞|별관|광장|서|사|\d|$)|외(?:버스|터미널|곽|국|부)|민(?:로|길|회관|광장|공원|문화|운동장|체육|복지)|립|장(?:\s|로|길))",
                rest,
            ):
                return full_name, rest.strip()

    # '목포 산정동...' 같이 시/군 접미사 없는 약칭으로 시작하는 경우 보정
    # 단, '보성 상가 2층', '영광 아파트 101호'처럼 건물명 첫 토큰과 우연히 일치할 때의 오교정·주소 훼손을 방지한다.
    parts = body.split(" ", 1)
    first_token = parts[0]
    if first_token in _SIGUNGU_SHORT_TO_FULL:
        mapped_sigungu = _SIGUNGU_SHORT_TO_FULL[first_token]
        rest = parts[1].strip() if len(parts) > 1 else ""
        if rest and _NON_REGION_BUILDING_PREFIX_RE.match(rest):
            return None, body
        if hint_sigungu and hint_sigungu != "전남 외":
            # 이미 유효한 전남 시·군이 확정된 경우, 자기 자신의 약칭일 때만 분리해 타 시·군 오덮어쓰기를 차단
            if mapped_sigungu == hint_sigungu:
                return mapped_sigungu, rest
            return None, body
        # 시·군 힌트가 없거나 '전남 외'인 경우에는 뒤따르는 토큰이 행정구역/도로명일 때만 약칭 시·군으로 인정
        if not rest:
            return mapped_sigungu, rest
        next_token = rest.split(" ", 1)[0]
        if _ADMIN_OR_ROAD_TOKEN_RE.match(next_token):
            return mapped_sigungu, rest

    return None, body


def normalize_sigungu(region: Optional[str], address: str = "") -> str:
    """원본 지역 컬럼과 주소 앞부분에서 표준 시·군명(22개 시·군 또는 '전남 외')을 추출한다."""
    addr = _WHITESPACE_RE.sub(" ", (address or "").strip())
    if addr and _is_outside_metro_address(addr):
        return "전남 외"

    mapped_region: Optional[str] = None
    if region:
        cleaned = _WHITESPACE_RE.sub(" ", region.strip())
        if cleaned in JEONNAM_SIGUNGU_ALIAS:
            mapped_region = JEONNAM_SIGUNGU_ALIAS[cleaned]
        else:
            compact = cleaned.replace(" ", "")
            if compact in JEONNAM_SIGUNGU_ALIAS:
                mapped_region = JEONNAM_SIGUNGU_ALIAS[compact]

    if mapped_region and mapped_region != "전남 외":
        return mapped_region

    # 지역 컬럼이 비어 있거나 '전남 외'/'기타'로 모호해도 주소 앞부분에서 전남 22개 시·군이 명확히 감지되면 교정
    if addr:
        body = _strip_metro_prefixes(addr)
        detected, _ = _detect_leading_sigungu(body, hint_sigungu=mapped_region)
        if detected is not None:
            return detected

    return "전남 외"


def normalize_address_with_sigungu(raw_address: str, sigungu: str) -> tuple[str, str]:
    """주소를 공식 표기('전남광주통합특별시 {시·군} {상세주소}')로 정규화하고 최종 시·군명도 함께 반환한다."""
    addr = _WHITESPACE_RE.sub(" ", (raw_address or "").strip())
    if not addr:
        return "", sigungu

    # 명확한 타 광역시·도 또는 광주 5개 구 주소이거나 '전남 외' 지역은 원문 주소를 보존하되 구 지번 '111의1' 표기만 정리
    if _is_outside_metro_address(addr):
        return _OLD_LOT_UI_RE.sub(r"\1-\2", addr), "전남 외"
    if sigungu == "전남 외":
        return _OLD_LOT_UI_RE.sub(r"\1-\2", addr), sigungu

    body = _strip_metro_prefixes(addr)
    detected_sigungu, body = _detect_leading_sigungu(body, hint_sigungu=sigungu)

    # 구 지번 '1050의 1' -> '1050-1' 정규화
    body = _OLD_LOT_UI_RE.sub(r"\1-\2", body)

    final_sigungu = detected_sigungu or sigungu
    if body:
        return f"{OFFICIAL_METRO_PREFIX} {final_sigungu} {body}", final_sigungu
    return f"{OFFICIAL_METRO_PREFIX} {final_sigungu}", final_sigungu


def normalize_address(raw_address: str, sigungu: str) -> str:
    """주소를 공식 표기('전남광주통합특별시 {시·군} {상세주소}')로 정규화한다."""
    normalized_addr, _ = normalize_address_with_sigungu(raw_address, sigungu)
    return normalized_addr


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
    address, sigungu = normalize_address_with_sigungu(rec.address, sigungu)
    return generate_stable_id(sigungu, name, address)


def normalize_records(records: Iterable[RawStoreRecord]) -> list[NormalizedStore]:
    """원본 레코드들을 정규화·분류하고 중복을 제거한다."""
    by_id: dict[str, tuple[NormalizedStore, bool]] = {}
    for rec in records:
        name = _WHITESPACE_RE.sub(" ", (rec.name or "").strip())
        if not name:
            continue
        sigungu = normalize_sigungu(rec.region, rec.address)
        address, sigungu = normalize_address_with_sigungu(rec.address, sigungu)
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
                winner, loser, winner_has_official = candidate, existing, has_official_label
            else:
                winner, loser, winner_has_official = existing, candidate, existing_has_official
            if not winner.phone and loser.phone:
                winner.phone = loser.phone
            if not winner.raw_category and loser.raw_category:
                winner.raw_category = loser.raw_category
            by_id[store_id] = (winner, winner_has_official)

    return sorted(
        (store for store, _ in by_id.values()),
        key=lambda s: (s.sigungu, s.name, s.address, s.id),
    )


def _parse_seq_no(raw_value: object, fallback: int) -> int:
    if raw_value is None:
        return fallback
    text = str(raw_value).strip().replace(",", "")
    return int(text) if text.isdigit() else fallback


def _read_csv_records(file_path: Path, encoding: str) -> list[RawStoreRecord]:
    records: list[RawStoreRecord] = []
    with file_path.open("r", encoding=encoding, newline="") as fp:
        reader = csv.DictReader(fp)
        for idx, row in enumerate(reader, start=1):
            seq_no = _parse_seq_no(row.get("번호") or row.get("sourceSeqNo"), idx)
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


def load_records_from_file(file_path: Path) -> list[RawStoreRecord]:
    """CSV 또는 JSON 보조 입력 파일에서 RawStoreRecord 목록을 로드한다."""
    suffix = file_path.suffix.lower()
    if suffix == ".json":
        data = json.loads(file_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            if "stores" not in data:
                raise ValueError("JSON 입력 파일 객체에 'stores' 키가 없습니다.")
            data = data["stores"]
        if not isinstance(data, list):
            raise ValueError("JSON 입력 파일은 레코드 배열(list) 형식이어야 합니다.")
        records: list[RawStoreRecord] = []
        for idx, item in enumerate(data, start=1):
            if not isinstance(item, dict):
                raise ValueError(f"JSON 입력 파일의 {idx}번째 항목이 객체(dict)가 아닙니다.")
            records.append(
                RawStoreRecord(
                    source_seq_no=_parse_seq_no(
                        item.get("sourceSeqNo") if item.get("sourceSeqNo") is not None else item.get("번호"),
                        idx,
                    ),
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
        try:
            return _read_csv_records(file_path, encoding="utf-8-sig")
        except UnicodeDecodeError:
            return _read_csv_records(file_path, encoding="cp949")

    raise ValueError(f"지원하지 않는 입력 파일 형식입니다: {file_path.suffix}")
