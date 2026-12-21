"""카카오 로컬 API(기본) 및 네이버 Geocoding 기반 3단계 폴백 지오코더."""

from __future__ import annotations

import csv
import inspect
import json
import logging
import os
import re
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable, Optional

import requests

from pipeline.normalizer import (
    OFFICIAL_METRO_PREFIX,
    NormalizedStore,
    _strip_metro_prefixes,
)

_KST = timezone(timedelta(hours=9))
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _sanitize_csv_cell(value: object) -> object:
    """Excel/스프레드시트 수식 인젝션 방지를 위해 위험 접두사 문자열 앞에 ' 를 붙인다."""
    if isinstance(value, str) and value and value[0] in _CSV_FORMULA_PREFIXES:
        return "'" + value
    return value

logger = logging.getLogger(__name__)

# 전남 유효 좌표 경계 ('전남 외' 지역 제외)
JEONNAM_LAT_MIN = 33.8
JEONNAM_LAT_MAX = 35.6
JEONNAM_LNG_MIN = 125.0
JEONNAM_LNG_MAX = 128.0

# 괄호·층/호수·상호 꼬리표 제거용 정규식 (한글 뒤 공백 없이 붙은 '상가1층', '건물301호', '상가B1층' 포함)
_PAREN_RE = re.compile(r"\([^)]*\)")
_FLOOR_UNIT_RE = re.compile(
    r"(?:(?:^|\s|(?<=[가-힣A-Za-z]))지하\s*\d+층"
    r"|(?:^|\s|(?<=[가-힣]))[Bb]\d+(?:,\d+)*층"
    r"|(?<!\d)\d+(?:,\d+)*층"
    r"|(?<![\d-])\d+(?:,\d+)*호(?:실)?(?=$|[\s,.)/])"
    r"|(?<![\d-])\d+동\s*\d+호(?:실)?(?=$|[\s,.)/])"
    r"|외\s*\d+필지|외\s*\d+-\d+).*$"
)
_ROAD_CORE_RE = re.compile(
    r"([가-힣0-9]+(?:시|군)(?:\s+[가-힣0-9]+(?:구|읍|면))?\s+[가-힣A-Za-z0-9·\s]+?(?:(?:대로|로)\s*\d+번?길|(?:대로|로|길))\s*\d+(?:-\d+)?)"
)
# 도로명 앞에 법정동/리가 혼재된 경우(예: '여수시 학동 시청로 10', '순천시 해룡면 신대리 매안로 10') 동·리명을 제거한 보조 도로명 추출
_ROAD_PREFIX_DONG_RE = re.compile(
    r"^([가-힣0-9]+(?:시|군)(?:\s+[가-힣0-9]+(?:읍|면))?)\s+[가-힣0-9]+(?:동|리)\s+([가-힣A-Za-z0-9·]+(?:\s*\d+번?길|(?:대로|로)\s*\d+번?길|(?:대로|로|길))\s*\d+(?:-\d+)?)$"
)
# 주소에서 읍·면·동·리 토큰 추출 (키워드 폴백 정밀도 향상 및 오매핑 방지)
_EUPMYEONDONG_TOKEN_RE = re.compile(r"(?:^|[\s(,])([가-힣A-Za-z0-9]{1,10}(?:읍|면|동|리))(?=$|[\s),])")
# 건물 동 표기('101동', 'A동', '관리동') 및 비행정구역 일반 단어('갤러리', '패밀리', '아동', '정면' 등) 오추출 차단
_NON_EMD_TOKEN_RE = re.compile(
    r"^(?:"
    r"(?:\d+|[A-Za-z]+|[가-하]|본|신|구|별|상가|관리|주차|오피스텔|별관|주|부속|기숙사|연구|교육|체육|문화)동"
    r"|.*(?:관리동|주차동|오피스텔동|상가동|별관동|기숙사동|부속동)"
    r"|(?:아동|운동|활동|협동|합동|공동|감동|자동|수동|행동|연동|충동|진동|변동|이동|기동|구동)"
    r"|.*(?:갤러리|패밀리|베이커리|스토리|밸리|트리|베리|주얼리|쥬얼리|메모리|팩토리|배터리|악세서리|액세서리|카테고리|디스커버리|라이브러리|아카데리|엔트리|컨트리|갤러리아)"
    r"|(?:정면|측면|후면|전면|배면|하면|라면|냉면|단면|표면|지면|수면|이면|외면|내면|화면|국면)"
    r")$",
    re.IGNORECASE,
)
_ROAD_START_SPLIT_RE = re.compile(r"\s+[가-힣A-Za-z0-9·]+(?:대로|로|길)\b")
# 단독 키워드 매칭 시 동명/일반 업종 오매핑 위험이 큰 일반명사 상호
_GENERIC_STORE_NAMES: frozenset[str] = frozenset(
    {
        "학원",
        "서점",
        "문구",
        "문방구",
        "안경",
        "안경원",
        "안경점",
        "체육관",
        "피아노",
        "피아노학원",
        "미술",
        "미술학원",
        "태권도",
        "태권도장",
        "공방",
        "독서실",
        "스터디카페",
        "사진관",
        "스튜디오",
        "영화관",
        "헬스",
        "헬스장",
        "수영장",
        "볼링장",
        "펜션",
        "호텔",
        "모텔",
    }
)
# 주소 검색 단계(상호 무관) 결과로 인정해 동일 주소 매장 간 세션 캐싱 가능한 단계
_ADDRESS_ONLY_STAGES: frozenset[str] = frozenset(
    {
        "stage1_official",
        "stage2_legacy_prefix",
        "stage3_core_road",
        "stage3_core_road_clean",
        "stage3_core_lot",
        "stage3_embedded_lot",
        "stage3_core_stripped",
    }
)
# 지번 주소 핵심 추출 (예: '순천시 덕월동 15-25', '함평군 함평읍 수호리 130-2', '광주광역시 북구 오룡동 100')
_LOT_CORE_RE = re.compile(
    r"([가-힣0-9]+(?:시|군)(?:\s+[가-힣0-9]+(?:구|읍|면))?\s+[가-힣0-9]+(?:동|리|가)\s+(?:산\s*)?\d+(?:-\d+)?)"
)
# 도로명 뒤에 병기된 동·리 지번 보조 추출 (예: '천마로 2234-4 당오리 1147-12', '시청로 249-10 여천동887-8')
_EMBEDDED_LOT_RE = re.compile(
    r"([가-힣0-9]+(?:동|리|가))\s*((?:산\s*)?\d+(?:-\d+)?)"
)
# 도로명/지번 누락 아파트·상가 건물명 키워드 추출용 정규식 (도로명 뒤 건물명 및 주요 단지·상가 포함)
_BUILDING_NAME_RE = re.compile(
    r"((?:[가-힣A-Za-z0-9]+(?:\s*\d+차)?(?:아파트|타운|빌라|프라자|빌딩|플레이스|카운티|상가|센터|타워|스퀘어|파크|팰리스))"
    r"|(?:(?:[가-힣A-Za-z0-9]+)?(?:힐스테이트|푸르지오|더샵|아이파크|롯데캐슬|호반베르디움|중흥S클래스|e편한세상)(?:\s*\d+차)?))"
)
_SIGUNGU_EUPMYEONDONG_RE = re.compile(
    r"^([가-힣0-9]+(?:시|군)(?:\s+[가-힣0-9]+(?:읍|면|동|리)){0,2})"
)
# 상호명 정제용 (법인 접두사·괄호 부가설명 제거)
_CORP_PREFIX_RE = re.compile(
    r"^(?:\(주\)|\(사\)|\(유\)|\(재\)|주식회사|유한회사|사단법인|재단법인|[가-힣A-Za-z0-9]+주식회사\s*[-·]\s*)\s*"
)
# 지오코딩 폴백 단계 전용 실측 오타 보정 (원본 주소/안정 해시 ID는 변경하지 않음)
_KNOWN_ADDRESS_TYPOS: tuple[tuple[str, str], ...] = (
    ("무안군 상향읍", "무안군 삼향읍"),
    ("강진군 성전명", "강진군 성전면"),
    ("여수시 웅천 중앙로", "여수시 웅천중앙로"),
    ("무안군 일로읍 오룡교율고", "무안군 일로읍 오룡교육로"),
    ("진도군 진동남동1길", "진도군 진도읍 남동1길"),
    ("수시아이파트", "수시아파트"),
    ("보성군 조성읍", "보성군 조성면"),
    ("여수시 여수로 대치3길", "여수시 대치3길"),
    ("장성군 삼계면 능선올", "장성군 삼계면 능성로"),
)
_TONG_BAN_RE = re.compile(r"\s+\d+/\d+\b.*$")
_URL_RE = re.compile(r"^https?://", re.I)
# H-2: '전남 외' 주소의 시·도 및 시·군·구 추출 규칙 (키워드 폴백 전국 오매핑 방지)
_OUTSIDE_SIDO_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^(?:서울특별시|서울시|서울)(?:\s+|$)"), "서울"),
    (re.compile(r"^(?:부산광역시|부산시|부산)(?:\s+|$)"), "부산"),
    (re.compile(r"^(?:대구광역시|대구시|대구)(?:\s+|$)"), "대구"),
    (re.compile(r"^(?:인천광역시|인천시|인천)(?:\s+|$)"), "인천"),
    (re.compile(r"^(?:광주광역시|광주시(?=\s+(?:동|서|남|북|광산)구)|광주)(?:\s+|$)"), "광주"),
    (re.compile(r"^(?:대전광역시|대전시|대전)(?:\s+|$)"), "대전"),
    (re.compile(r"^(?:울산광역시|울산시|울산)(?:\s+|$)"), "울산"),
    (re.compile(r"^(?:세종특별자치시|세종시|세종)(?:\s+|$)"), "세종"),
    (re.compile(r"^(?:경기도|경기)(?:\s+|$)"), "경기"),
    (re.compile(r"^(?:강원특별자치도|강원도|강원)(?:\s+|$)"), "강원"),
    (re.compile(r"^(?:충청북도|충북)(?:\s+|$)"), "충북"),
    (re.compile(r"^(?:충청남도|충남)(?:\s+|$)"), "충남"),
    (re.compile(r"^(?:전북특별자치도|전라북도|전북)(?:\s+|$)"), "전북"),
    (re.compile(r"^(?:경상북도|경북)(?:\s+|$)"), "경북"),
    (re.compile(r"^(?:경상남도|경남)(?:\s+|$)"), "경남"),
    (re.compile(r"^(?:제주특별자치도|제주도|제주)(?:\s+|$)"), "제주"),
)
_OUTSIDE_SUB_REGION_RE = re.compile(r"^([가-힣]{1,6}(?:시|군|구))(?=\s|$)")
_GWANGJU_5GU_RE = re.compile(r"^((?:동|서|남|북|광산)구)(?=\s|$)")
_SIDO_FULL_TO_SHORT: dict[str, str] = {
    "서울특별시": "서울",
    "부산광역시": "부산",
    "대구광역시": "대구",
    "인천광역시": "인천",
    "광주광역시": "광주",
    "대전광역시": "대전",
    "울산광역시": "울산",
    "세종특별자치시": "세종",
    "경기도": "경기",
    "강원특별자치도": "강원",
    "강원도": "강원",
    "충청북도": "충북",
    "충청남도": "충남",
    "전북특별자치도": "전북",
    "전라북도": "전북",
    "전라남도": "전남",
    "전남광주통합특별시": "전남",
    "경상북도": "경북",
    "경상남도": "경남",
    "제주특별자치도": "제주",
    "제주도": "제주",
}
_SQLITE_CORRUPTION_MARKERS: tuple[str, ...] = (
    "malformed",
    "not a database",
    "file is encrypted",
    "corrupt",
)


def _is_sqlite_corruption_error(exc: BaseException) -> bool:
    """일시적 잠금(database is locked)·권한 오류가 아닌 실제 SQLite 파일 손상 오류인지 판별한다."""
    if not isinstance(exc, sqlite3.DatabaseError):
        return False
    msg = str(exc).lower()
    return any(marker in msg for marker in _SQLITE_CORRUPTION_MARKERS)


def _eupmyeondong_matches_text(expected_emd: str, addr_text: str) -> bool:
    """응답 주소 문자열에서 읍·면·동·리 토큰이 부분 문자열 오매칭('남면' in '운남면') 없이 독립 토큰으로 일치하는지 검사한다."""
    if not expected_emd or not addr_text:
        return False
    return bool(
        re.search(
            rf"(?:^|[\s,(]){re.escape(expected_emd)}(?=$|[\s,)])",
            addr_text,
        )
    )


def _sigungu_matches_addr_text(
    expected_sigungu: str,
    short_name: str,
    addr_text: str,
    *,
    expected_sido: Optional[str] = None,
) -> bool:
    """주소 문자열에서 시·군·구 토큰이 부분 문자열 오매칭('북구' in '북구청로', '남구' in '강남구') 없이 독립 토큰으로 일치하는지 검사한다."""
    if not expected_sigungu or not addr_text:
        return False
    if re.search(rf"(?:^|[\s,(]){re.escape(expected_sigungu)}(?=$|[\s,)])", addr_text):
        return True
    if not short_name:
        return False
    prefixes = ["전남", "전라남도", OFFICIAL_METRO_PREFIX]
    if expected_sido and expected_sido not in prefixes:
        prefixes.append(expected_sido)
    for prefix in prefixes:
        if re.search(
            rf"(?:^|[\s,(]){re.escape(prefix)}\s+{re.escape(short_name)}(?=$|[\s,)])",
            addr_text,
        ):
            return True
    return False


_PLACE_NAME_NON_ALNUM_RE = re.compile(r"[^0-9A-Za-z가-힣]+")
_PLACE_NAME_GENERIC_WORDS: tuple[str, ...] = tuple(
    sorted(
        {
            *_GENERIC_STORE_NAMES,
            "음악학원",
            "영어학원",
            "수학학원",
            "국어학원",
            "보습학원",
            "종합학원",
            "입시학원",
            "속셈학원",
            "바둑학원",
            "컴퓨터학원",
            "무용학원",
            "발레학원",
            "댄스학원",
            "합기도장",
            "검도관",
            "교습소",
            "공부방",
            "어학원",
            "센터",
            "아카데미",
            "클리닉",
            "본점",
            "지점",
        },
        key=len,
        reverse=True,
    )
)


def _strip_generic_place_words(compact: str) -> str:
    core = compact
    for word in _PLACE_NAME_GENERIC_WORDS:
        if word in core:
            core = core.replace(word, "")
    return core


def _place_name_matches_store(expected_name: str, place_name: str) -> bool:
    """카카오 키워드 검색 결과의 place_name이 대상 매장명과 최소한의 상호 일치성을 갖는지 검증한다."""
    clean_exp = clean_store_name_for_keyword(expected_name)
    clean_place = clean_store_name_for_keyword(place_name)
    norm_exp = _PLACE_NAME_NON_ALNUM_RE.sub("", clean_exp).lower()
    norm_place = _PLACE_NAME_NON_ALNUM_RE.sub("", clean_place).lower()
    if not norm_exp or not norm_place:
        return True

    # 1. 정규화 상호 직접 포함 (최소 2글자 이상)
    if len(norm_exp) >= 2 and norm_exp in norm_place:
        return True
    if len(norm_place) >= 2 and norm_place in norm_exp:
        return True

    # 2. 공백 분리 고유 토큰(업종 일반명사 제외, 2글자 이상) 교집합 검사
    exp_tokens = {
        _PLACE_NAME_NON_ALNUM_RE.sub("", tok).lower()
        for tok in clean_exp.split()
    }
    place_tokens = {
        _PLACE_NAME_NON_ALNUM_RE.sub("", tok).lower()
        for tok in clean_place.split()
    }
    generic_set = {w.lower() for w in _PLACE_NAME_GENERIC_WORDS}
    distinct_exp = {t for t in exp_tokens if len(t) >= 2 and t not in generic_set}
    distinct_place = {t for t in place_tokens if len(t) >= 2 and t not in generic_set}
    if distinct_exp and distinct_place and (distinct_exp & distinct_place):
        return True

    # 3. 업종 일반 접미어를 제거한 핵심 상호 비교 ('하늘피아노미술학원' <-> '하늘피아노학원' 허용, '하늘피아노학원' <-> '별빛피아노학원' 차단)
    core_exp = _strip_generic_place_words(norm_exp)
    core_place = _strip_generic_place_words(norm_place)
    if len(core_exp) >= 2 and len(core_place) >= 2:
        if core_exp in core_place or core_place in core_exp:
            return True

    return False
DEFAULT_ADDRESS_TYPOS_FILENAME = "address_typos.json"
DEFAULT_GEOCODE_CACHE_DB_NAME = "geocode_cache.db"
LEGACY_GEOCODE_CACHE_JSON_NAME = "geocode_cache.json"
_SQLITE_CACHE_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS geocode_cache (
    cache_key TEXT PRIMARY KEY,
    lat REAL,
    lng REAL,
    matched_query TEXT,
    stage TEXT,
    fail_reason_code TEXT,
    fail_reason_detail TEXT,
    attempted_queries TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_geocode_cache_updated_at ON geocode_cache(updated_at);
"""


def load_extra_address_typos(path: Optional[Path]) -> tuple[tuple[str, str], ...]:
    """외부 JSON 파일(address_typos.json)에서 추가 실측 주소 오타 보정 규칙을 안전하게 로드한다.

    지원 형식:
    - {"오타 문자열": "보정 문자열", ...}
    - [["오타 문자열", "보정 문자열"], ...]
    """
    if path is None or not path.is_file():
        return ()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("외부 주소 오타 사전(%s) 로드 실패, 기본 사전만 사용합니다: %s", path, exc)
        return ()

    pairs: list[tuple[str, str]] = []
    if isinstance(raw, dict):
        for wrong, right in raw.items():
            w = str(wrong).strip()
            r = str(right).strip()
            if w and r and w != r:
                pairs.append((w, r))
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, (list, tuple)) and len(item) == 2:
                w = str(item[0]).strip()
                r = str(item[1]).strip()
                if w and r and w != r:
                    pairs.append((w, r))
    else:
        logger.warning("외부 주소 오타 사전(%s) 형식이 dict/list가 아니어 무시합니다.", path)
        return ()

    return tuple(pairs)


class GeocoderError(RuntimeError):
    """지오코딩 일반 오류."""


class GeocoderAuthError(GeocoderError):
    """지오코딩 API 키 인증 오류 (401/403)."""


class GeocoderQuotaError(GeocoderError):
    """지오코딩 API 호출 한도 초과 (429)."""


class GeocoderTransientError(GeocoderError):
    """네트워크 장애·5xx 등 일시적 지오코딩 오류 (영속 실패 캐시 저장 금지)."""


FAIL_REASON_ONLINE_URL = "ONLINE_URL"
FAIL_REASON_EMPTY_ADDRESS = "EMPTY_ADDRESS"
FAIL_REASON_NOOP_GEOCODER = "NOOP_GEOCODER"
FAIL_REASON_OUT_OF_BOUNDS = "OUT_OF_BOUNDS"
FAIL_REASON_TRANSIENT_ERROR = "TRANSIENT_ERROR"
FAIL_REASON_NO_RESULT = "NO_RESULT"

FAIL_REASON_LABELS: dict[str, str] = {
    FAIL_REASON_NO_RESULT: "주소·키워드 검색 결과 없음",
    FAIL_REASON_OUT_OF_BOUNDS: "좌표 유효 범위 이탈",
    FAIL_REASON_ONLINE_URL: "온라인 URL(비위치)",
    FAIL_REASON_EMPTY_ADDRESS: "주소 누락",
    FAIL_REASON_TRANSIENT_ERROR: "API 일시 오류",
    FAIL_REASON_NOOP_GEOCODER: "지오코더 비활성화",
}


@dataclass(frozen=True)
class GeocodeResult:
    latitude: Optional[float]
    longitude: Optional[float]
    matched_query: Optional[str] = None
    stage: Optional[str] = None
    fail_reason_code: Optional[str] = None
    fail_reason_detail: Optional[str] = None
    attempted_queries: tuple[str, ...] = ()


@dataclass(frozen=True)
class GeocodeFailureRecord:
    store_id: str
    source_seq_no: int
    sigungu: str
    name: str
    category: str
    address: str
    reason_code: str
    reason_detail: str
    attempted_queries: tuple[str, ...] = ()


@dataclass(frozen=True)
class GeocodeStats:
    total: int
    cache_hits: int
    api_calls: int
    succeeded: int
    failed: int
    failures: tuple[GeocodeFailureRecord, ...] = ()
    store_results: dict[str, GeocodeResult] = field(default_factory=dict)

    @property
    def fail_rate(self) -> float:
        return (self.failed / self.total) if self.total > 0 else 0.0


def is_valid_coordinate(latitude: float, longitude: float, sigungu: str) -> bool:
    """좌표 유효 범위 검증 ('전남 외'는 대한민국 전체 범위 허용)."""
    if sigungu == "전남 외":
        return 33.0 <= latitude <= 38.9 and 124.5 <= longitude <= 132.0
    return (
        JEONNAM_LAT_MIN <= latitude <= JEONNAM_LAT_MAX
        and JEONNAM_LNG_MIN <= longitude <= JEONNAM_LNG_MAX
    )


def _apply_known_address_typos(
    text: str,
    extra_typos: Iterable[tuple[str, str]] = (),
) -> str:
    fixed = text
    for wrong, right in _KNOWN_ADDRESS_TYPOS:
        if wrong in fixed:
            fixed = fixed.replace(wrong, right)
    for wrong, right in extra_typos:
        if wrong and wrong in fixed:
            fixed = fixed.replace(wrong, right)
    return fixed


def extract_building_keyword(
    address: str,
    sigungu: str = "",
    *,
    extra_typos: Iterable[tuple[str, str]] = (),
) -> Optional[str]:
    """도로명/지번 검색 실패 시 주소(본문 및 괄호 내부)에서 '시군 + (읍면동) + 아파트/건물명' 키워드를 추출한다."""
    cleaned = re.sub(r"\s+", " ", (address or "").strip())
    if not cleaned:
        return None
    outside_region = extract_outside_region(cleaned)
    outside_area = (
        " ".join(filter(None, outside_region)) if outside_region is not None else ""
    )

    stripped = _PAREN_RE.sub(" ", cleaned)
    if stripped.startswith(OFFICIAL_METRO_PREFIX):
        stripped = stripped[len(OFFICIAL_METRO_PREFIX) :].strip()
    stripped = _apply_known_address_typos(stripped, extra_typos=extra_typos)

    def _resolve_area(prefix_text: Optional[str]) -> str:
        # 관외 광역시·도 주소('광주광역시 북구 ...' 등)는 시·군 정규식이 광역시명만 잡는 현상을 막고 시·도+시·군·구를 보존
        if outside_area:
            if prefix_text:
                emd = extract_eupmyeondong(prefix_text, sigungu="전남 외", extra_typos=extra_typos)
                if emd and not _ROAD_START_SPLIT_RE.search(" " + prefix_text):
                    return re.sub(r"\s+", " ", f"{outside_area} {emd}".strip())
            return outside_area
        if prefix_text is not None:
            area_match = _SIGUNGU_EUPMYEONDONG_RE.match(prefix_text)
            if area_match and area_match.end() == len(prefix_text):
                return area_match.group(1)
            if area_match:
                return area_match.group(1).split(" ", 1)[0]
        else:
            area_match = _SIGUNGU_EUPMYEONDONG_RE.match(stripped)
            if area_match:
                return area_match.group(1).split(" ", 1)[0]
        if sigungu and sigungu != "전남 외":
            return sigungu
        return ""

    bldg_match = _BUILDING_NAME_RE.search(stripped)
    if bldg_match:
        bldg_name = re.sub(r"\s+", " ", bldg_match.group(1).strip())
        # 건물명 앞부분이 '시군 읍면동' 바로 뒤면 읍면동까지 포함, 도로명이 끼어 있으면 '시군'만 접두
        prefix_text = stripped[: bldg_match.start()].strip()
        area = _resolve_area(prefix_text)
        return re.sub(r"\s+", " ", f"{area} {bldg_name}".strip())

    # G-1: 본문에서 건물명을 못 찾은 경우 괄호 내부(예: '(학동, 부영3차아파트상가)')에서 보조 추출
    for paren_raw in _PAREN_RE.findall(cleaned):
        inner = _apply_known_address_typos(paren_raw[1:-1], extra_typos=extra_typos)
        inner_match = _BUILDING_NAME_RE.search(inner)
        if not inner_match:
            continue
        bldg_name = re.sub(r"\s+", " ", inner_match.group(1).strip())
        area = _resolve_area(None)
        return re.sub(r"\s+", " ", f"{area} {bldg_name}".strip())

    return None


def clean_store_name_for_keyword(name: str) -> str:
    """키워드 검색 성공률을 높이기 위해 괄호 부가설명·법인 접두사·쉼표 뒤 부가 상호를 제거한다."""
    cleaned = _PAREN_RE.sub(" ", (name or "").strip())
    cleaned = cleaned.split(",", 1)[0].strip()
    cleaned = _CORP_PREFIX_RE.sub("", cleaned).strip()
    return re.sub(r"\s+", " ", cleaned)


def _find_first_valid_emd_token(segment: str) -> Optional[str]:
    for match in _EUPMYEONDONG_TOKEN_RE.finditer(segment):
        token = match.group(1)
        if _NON_EMD_TOKEN_RE.match(token):
            continue
        # 행정구역명에는 영문자가 포함되지 않음 ('A동', 'B동' 등 차단)
        if re.search(r"[A-Za-z]", token):
            continue
        return token
    return None


def extract_eupmyeondong(
    address: str,
    sigungu: str = "",
    *,
    extra_typos: Iterable[tuple[str, str]] = (),
) -> Optional[str]:
    """주소에서 대표 읍·면·동·리 토큰을 추출한다(건물 동 표기·외래어·일반명사 오추출 차단)."""
    cleaned = re.sub(r"\s+", " ", (address or "").strip())
    if not cleaned:
        return None
    body = cleaned
    if body.startswith(OFFICIAL_METRO_PREFIX):
        body = body[len(OFFICIAL_METRO_PREFIX) :].strip()
    body = _apply_known_address_typos(body, extra_typos=extra_typos)
    if sigungu and sigungu != "전남 외" and body.startswith(sigungu):
        body = body[len(sigungu) :].strip()

    # 1순위: 시·군 직후(도로명 앞) 행정구역 위치 우선 탐색
    body_no_paren = _PAREN_RE.sub(" ", body).strip()
    road_split = _ROAD_START_SPLIT_RE.search(" " + body_no_paren)
    if road_split:
        before_road = body_no_paren[: max(0, road_split.start() - 1)].strip()
        if before_road:
            found = _find_first_valid_emd_token(before_road)
            if found:
                return found

    # 2순위: 괄호 내부 법정동/리 표기 (예: '(웅천동, 지웰3차)')
    for paren_raw in _PAREN_RE.findall(body):
        inner = paren_raw[1:-1].strip()
        if inner:
            found = _find_first_valid_emd_token(inner)
            if found:
                return found

    # 3순위: 본문 전체(도로명 표기 없는 지번 주소 등)에서 유효 토큰 탐색
    return _find_first_valid_emd_token(body_no_paren)


def extract_outside_region(address: str) -> Optional[tuple[str, Optional[str]]]:
    """'전남 외' 주소 앞부분에서 (시·도 약칭, 시·군·구)를 추출한다. 지역 정보가 없으면 None."""
    cleaned = re.sub(r"\s+", " ", (address or "").strip())
    if not cleaned:
        return None
    stripped = _strip_metro_prefixes(cleaned)
    if stripped != cleaned:
        gu_match = _GWANGJU_5GU_RE.match(stripped)
        if gu_match:
            return ("광주", gu_match.group(1))
        # '전남광주통합특별시 광주광역시 북구 ...' / '전남광주통합특별시 서울특별시 ...' 혼합 오기입 주소 지원
        cleaned = stripped
    for pattern, sido_short in _OUTSIDE_SIDO_RULES:
        m = pattern.match(cleaned)
        if m:
            rest = cleaned[m.end() :].strip()
            sub_match = _OUTSIDE_SUB_REGION_RE.match(rest)
            return (sido_short, sub_match.group(1) if sub_match else None)
    return None


def _sido_matches_text(expected_sido: str, text: str) -> bool:
    """카카오/네이버 응답의 시·도 문자열이 기대 시·도 약칭('서울', '광주' 등)과 일치하는지 확인한다."""
    if not text:
        return False
    if expected_sido in text:
        return True
    for full_name, short_name in _SIDO_FULL_TO_SHORT.items():
        if short_name == expected_sido and full_name in text:
            return True
    return False


def _is_too_generic_store_name(name: str) -> bool:
    """단독 키워드 매칭 시 동일 시·군 내 엉뚱한 매장으로 오매핑될 위험이 큰 상호인지 판별한다."""
    compact = re.sub(r"\s+", "", clean_store_name_for_keyword(name))
    if len(compact) <= 2:
        return True
    return compact in _GENERIC_STORE_NAMES


def build_fallback_address_queries(
    address: str,
    sigungu: str,
    *,
    extra_typos: Iterable[tuple[str, str]] = (),
) -> list[tuple[str, str]]:
    """3단계 폴백 주소 쿼리 목록 (stage_name, query)을 순서대로 생성한다."""
    cleaned = re.sub(r"\s+", " ", (address or "").strip())
    if not cleaned or _URL_RE.match(cleaned):
        return []

    queries: list[tuple[str, str]] = []
    seen: set[str] = set()

    def _add(stage: str, value: str) -> None:
        v = re.sub(r"\s+", " ", value.strip())
        if v and v not in seen:
            seen.add(v)
            queries.append((stage, v))

    # 1차: 정규화된 공식 주소 (전남광주통합특별시 ...)
    _add("stage1_official", cleaned)

    # 2차: 구 광역 접두사 변환 (광주 5개 구는 '광주광역시', 타 광역시·도 혼합 오기입은 접두사 제거, 전남 시·군은 '전라남도')
    is_gwangju_5gu_metro = False
    is_mixed_outside_metro = False
    after_metro = _strip_metro_prefixes(cleaned)
    if after_metro != cleaned:
        if _GWANGJU_5GU_RE.match(after_metro):
            is_gwangju_5gu_metro = True
            _add("stage2_legacy_prefix", f"광주광역시 {after_metro}")
        elif any(pattern.match(after_metro) for pattern, _ in _OUTSIDE_SIDO_RULES):
            is_mixed_outside_metro = True
            _add("stage2_legacy_prefix", after_metro)
        elif cleaned.startswith(OFFICIAL_METRO_PREFIX):
            legacy = cleaned.replace(OFFICIAL_METRO_PREFIX, "전라남도", 1)
            _add("stage2_legacy_prefix", legacy)

    # 3차: 괄호·쉼표 뒤 복수지번·통반(15/1)·층/호수 꼬리표 제거 + 실측 오타 보정된 핵심 도로명/지번 주소
    stripped = _PAREN_RE.sub(" ", cleaned)
    stripped = stripped.split(",", 1)[0]
    stripped = _TONG_BAN_RE.sub("", stripped)
    stripped = _FLOOR_UNIT_RE.sub("", stripped).strip()
    after_stripped = _strip_metro_prefixes(stripped)
    if after_stripped != stripped:
        if is_gwangju_5gu_metro or _GWANGJU_5GU_RE.match(after_stripped):
            stripped_no_metro = f"광주광역시 {after_stripped}"
        elif is_mixed_outside_metro or any(
            pattern.match(after_stripped) for pattern, _ in _OUTSIDE_SIDO_RULES
        ):
            stripped_no_metro = after_stripped
        elif stripped.startswith(OFFICIAL_METRO_PREFIX):
            stripped_no_metro = after_stripped
        else:
            stripped_no_metro = stripped
    else:
        stripped_no_metro = stripped
    stripped_no_metro = _apply_known_address_typos(stripped_no_metro, extra_typos=extra_typos)

    road_match = _ROAD_CORE_RE.search(stripped_no_metro)
    if road_match:
        road_core = road_match.group(1)
        _add("stage3_core_road", road_core)
        dong_road_match = _ROAD_PREFIX_DONG_RE.match(road_core)
        if dong_road_match:
            _add("stage3_core_road_clean", f"{dong_road_match.group(1)} {dong_road_match.group(2)}")
    lot_match = _LOT_CORE_RE.search(stripped_no_metro)
    if lot_match:
        _add("stage3_core_lot", lot_match.group(1))
    elif road_match:
        # 도로명 뒤에 병기된 동·리 지번 보조 추출 (예: '천마로 2234-4 당오리 1147-12', '시청로 249-10 여천동887-8')
        tail_after_road = stripped_no_metro[road_match.end() :]
        emb_match = _EMBEDDED_LOT_RE.search(tail_after_road)
        if emb_match:
            area_match = _SIGUNGU_EUPMYEONDONG_RE.match(stripped_no_metro)
            raw_area = area_match.group(1) if area_match else (sigungu if sigungu != "전남 외" else "")
            if raw_area:
                # G-2: area_prefix 끝의 기존 동·리·가 토큰이 병기 지번의 동·리·가와 중복/충돌하지 않도록 시·군(+읍·면)까지만 유지
                area_tokens = [
                    tok
                    for tok in raw_area.split()
                    if not tok.endswith(("동", "리", "가"))
                ]
                area_prefix = " ".join(area_tokens) if area_tokens else raw_area
                _add(
                    "stage3_embedded_lot",
                    f"{area_prefix} {emb_match.group(1)} {emb_match.group(2)}",
                )
    if not road_match and not lot_match:
        _add("stage3_core_stripped", stripped_no_metro)

    return queries


class BaseGeocoderClient:
    """지오코딩 API 클라이언트 인터페이스."""

    supports_keyword_search: bool = False

    def geocode_address(
        self,
        query: str,
        expected_sigungu: Optional[str] = None,
    ) -> Optional[tuple[float, float]]:
        raise NotImplementedError

    def geocode_keyword(
        self,
        keyword: str,
        expected_sigungu: Optional[str] = None,
    ) -> Optional[tuple[float, float]]:
        return None

    def close(self) -> None:
        """보유 중인 HTTP 세션 등 외부 리소스를 정리한다."""

    def __enter__(self) -> "BaseGeocoderClient":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


def _parse_retry_after_seconds(
    resp: object,
    default_delay: float,
    *,
    max_wait: float = 30.0,
) -> float:
    """HTTP 429 응답의 Retry-After 헤더(초)를 파싱해 안전한 대기 시간을 반환한다."""
    headers = getattr(resp, "headers", None)
    if headers and hasattr(headers, "get"):
        raw = headers.get("Retry-After")
        if raw is not None:
            try:
                parsed = float(str(raw).strip())
                if parsed >= 0:
                    return min(max_wait, parsed)
            except (TypeError, ValueError):
                pass
    return max(0.0, default_delay)


class NoOpGeocoderClient(BaseGeocoderClient):
    """오프라인 테스트/비활성용 더미 지오코더."""

    def geocode_address(
        self,
        query: str,
        expected_sigungu: Optional[str] = None,
    ) -> Optional[tuple[float, float]]:
        return None


class KakaoGeocoderClient(BaseGeocoderClient):
    """카카오 로컬 API (주소 검색 + 키워드 보조 검색)."""

    supports_keyword_search: bool = True
    ADDRESS_URL = "https://dapi.kakao.com/v2/local/search/address.json"
    KEYWORD_URL = "https://dapi.kakao.com/v2/local/search/keyword.json"

    def __init__(
        self,
        rest_api_key: str,
        timeout_seconds: float = 10.0,
        session: Optional[requests.Session] = None,
        max_retries: int = 2,
        retry_backoff_seconds: float = 0.5,
        stop_event: Optional[threading.Event] = None,
    ) -> None:
        if not rest_api_key.strip():
            raise GeocoderAuthError("KAKAO_REST_API_KEY가 설정되지 않았습니다.")
        self.rest_api_key = rest_api_key.strip()
        self.timeout_seconds = timeout_seconds
        self.session = session or requests.Session()
        self.max_retries = max(0, int(max_retries))
        self.retry_backoff_seconds = max(0.0, float(retry_backoff_seconds))
        self.stop_event = stop_event

    def close(self) -> None:
        if hasattr(self.session, "close"):
            self.session.close()

    def _check_cancelled(self) -> None:
        if self.stop_event is not None and self.stop_event.is_set():
            raise InterruptedError("서버 종료 요청으로 카카오 지오코딩이 중단되었습니다.")

    def _sleep_interruptible(self, seconds: float) -> None:
        if seconds <= 0:
            self._check_cancelled()
            return
        if self.stop_event is not None:
            if self.stop_event.wait(timeout=seconds):
                raise InterruptedError("서버 종료 요청으로 카카오 지오코딩이 중단되었습니다.")
            return
        time.sleep(seconds)

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"KakaoAK {self.rest_api_key}"}

    @staticmethod
    def _doc_matches_sigungu(
        doc: dict,
        expected_sigungu: Optional[str],
        expected_sido: Optional[str] = None,
    ) -> bool:
        has_sigungu = bool(expected_sigungu and expected_sigungu != "전남 외")
        has_sido = bool(expected_sido)
        if not has_sigungu and not has_sido:
            return True

        short_name = (
            expected_sigungu[:-1]
            if (expected_sigungu and len(expected_sigungu) >= 2)
            else (expected_sigungu or "")
        )

        # 1순위: 카카오 address.json 응답의 구조화 시·도/시·군 필드(region_1depth_name, region_2depth_name) 검증
        structured_r1: list[str] = []
        structured_r2: list[str] = []
        for nested_key in ("road_address", "address"):
            nested = doc.get(nested_key)
            if isinstance(nested, dict):
                r1 = str(nested.get("region_1depth_name") or "").strip()
                r2 = str(nested.get("region_2depth_name") or "").strip()
                if r1:
                    structured_r1.append(r1)
                if r2:
                    structured_r2.append(r2)

        if structured_r1 or structured_r2:
            if has_sido and structured_r1:
                if not any(_sido_matches_text(expected_sido or "", r1) for r1 in structured_r1):
                    return False
            if has_sigungu and structured_r2:
                return any(
                    r2 == expected_sigungu
                    or r2 == short_name
                    or (expected_sigungu or "") in r2.split()
                    for r2 in structured_r2
                )
            if has_sido and structured_r1 and not has_sigungu:
                return True

        # 2순위: 키워드 검색 등 구조화 필드가 없는 응답은 address_name/road_address_name 검증
        addr_text = " ".join(
            filter(
                None,
                [
                    str(doc.get("address_name") or ""),
                    str(doc.get("road_address_name") or ""),
                ],
            )
        )
        if not addr_text.strip():
            # 주소 메타가 없는 모의 응답 등은 기존 동작 호환을 위해 허용
            return True
        if has_sido and not _sido_matches_text(expected_sido or "", addr_text):
            return False
        if not has_sigungu:
            return True
        assert expected_sigungu is not None
        return _sigungu_matches_addr_text(
            expected_sigungu,
            short_name,
            addr_text,
            expected_sido=expected_sido if has_sido else None,
        )

    @staticmethod
    def _is_imprecise_address_doc(doc: dict) -> bool:
        """H-2: 카카오 address.json 응답이 건물/지번이 아닌 행정구역·도로명 중심점(REGION/ROAD)인지 판별한다."""
        addr_type = str(doc.get("address_type") or "").strip().upper()
        if addr_type in ("REGION", "ROAD"):
            return True
        road_addr = doc.get("road_address")
        jibun_addr = doc.get("address")
        has_no_field = False
        has_valid_no = False
        if isinstance(road_addr, dict) and "main_building_no" in road_addr:
            has_no_field = True
            if str(road_addr.get("main_building_no") or "").strip():
                has_valid_no = True
        if isinstance(jibun_addr, dict) and "main_address_no" in jibun_addr:
            has_no_field = True
            if str(jibun_addr.get("main_address_no") or "").strip():
                has_valid_no = True
        return has_no_field and not has_valid_no

    def _request(
        self,
        url: str,
        query: str,
        *,
        size: int = 1,
        expected_sigungu: Optional[str] = None,
        expected_sido: Optional[str] = None,
        preferred_eupmyeondong: Optional[str] = None,
        strict_eupmyeondong: bool = False,
        reject_region_center: bool = False,
        expected_place_name: Optional[str] = None,
    ) -> Optional[tuple[float, float]]:
        resp = None
        last_transient: Optional[str] = None
        for attempt in range(self.max_retries + 1):
            self._check_cancelled()
            try:
                resp = self.session.get(
                    url,
                    headers=self._headers(),
                    params={"query": query, "size": size},
                    timeout=self.timeout_seconds,
                )
            except requests.RequestException as exc:
                last_transient = f"카카오 API 네트워크 오류: {exc}"
                if attempt < self.max_retries:
                    if self.retry_backoff_seconds > 0:
                        self._sleep_interruptible(self.retry_backoff_seconds * (2**attempt))
                    continue
                logger.warning("카카오 지오코딩 네트워크 오류 (query=%s): %s", query, exc)
                raise GeocoderTransientError(last_transient) from exc

            if resp.status_code in (401, 403):
                raise GeocoderAuthError(
                    f"카카오 로컬 API 인증 실패 (HTTP {resp.status_code}): API 키를 확인하세요."
                )
            if resp.status_code == 429:
                if attempt < self.max_retries:
                    wait_sec = _parse_retry_after_seconds(
                        resp, self.retry_backoff_seconds * (2**attempt)
                    )
                    if wait_sec > 0:
                        self._sleep_interruptible(wait_sec)
                    continue
                raise GeocoderQuotaError("카카오 로컬 API 호출 한도를 초과했습니다 (HTTP 429).")
            if resp.status_code == 408 or resp.status_code >= 500:
                last_transient = f"카카오 API 서버 오류 (HTTP {resp.status_code})"
                if attempt < self.max_retries:
                    if self.retry_backoff_seconds > 0:
                        self._sleep_interruptible(self.retry_backoff_seconds * (2**attempt))
                    continue
                logger.warning("카카오 API 일시 서버 오류 (%d): %s", resp.status_code, query)
                raise GeocoderTransientError(last_transient)
            if resp.status_code != 200:
                logger.warning("카카오 API 비정상 응답 (%d): %s", resp.status_code, query)
                return None
            break

        assert resp is not None
        try:
            payload = resp.json()
            docs = payload.get("documents") if isinstance(payload, dict) else None
        except (ValueError, TypeError, AttributeError) as exc:
            logger.warning("카카오 API JSON 파싱 오류 (query=%s): %s", query, exc)
            raise GeocoderTransientError(f"카카오 API 비정상 JSON 응답: {exc}") from exc

        if not docs:
            return None
        fallback_coords: Optional[tuple[float, float]] = None
        for doc in docs:
            if not isinstance(doc, dict):
                continue
            if reject_region_center and self._is_imprecise_address_doc(doc):
                continue
            if (expected_sigungu or expected_sido) and not self._doc_matches_sigungu(
                doc, expected_sigungu, expected_sido=expected_sido
            ):
                continue
            if expected_place_name:
                raw_place_name = str(doc.get("place_name") or "").strip()
                if raw_place_name and not _place_name_matches_store(
                    expected_place_name, raw_place_name
                ):
                    continue
            try:
                lat = float(doc["y"])
                lng = float(doc["x"])
            except (KeyError, TypeError, ValueError):
                continue
            if preferred_eupmyeondong:
                addr_text = " ".join(
                    filter(
                        None,
                        [
                            str(doc.get("address_name") or ""),
                            str(doc.get("road_address_name") or ""),
                        ],
                    )
                )
                if _eupmyeondong_matches_text(preferred_eupmyeondong, addr_text):
                    return lat, lng
                if not strict_eupmyeondong and fallback_coords is None:
                    fallback_coords = (lat, lng)
                continue
            return lat, lng
        return fallback_coords

    def geocode_address(
        self,
        query: str,
        expected_sigungu: Optional[str] = None,
        expected_sido: Optional[str] = None,
    ) -> Optional[tuple[float, float]]:
        size = 5 if (expected_sigungu and expected_sigungu != "전남 외") or expected_sido else 1
        return self._request(
            self.ADDRESS_URL,
            query,
            size=size,
            expected_sigungu=expected_sigungu,
            expected_sido=expected_sido,
            reject_region_center=True,
        )

    def geocode_keyword(
        self,
        keyword: str,
        expected_sigungu: Optional[str] = None,
        preferred_eupmyeondong: Optional[str] = None,
        strict_eupmyeondong: bool = False,
        expected_sido: Optional[str] = None,
        expected_place_name: Optional[str] = None,
    ) -> Optional[tuple[float, float]]:
        size = (
            5
            if (expected_sigungu and expected_sigungu != "전남 외")
            or expected_sido
            or preferred_eupmyeondong
            or expected_place_name
            else 1
        )
        return self._request(
            self.KEYWORD_URL,
            keyword,
            size=size,
            expected_sigungu=expected_sigungu,
            expected_sido=expected_sido,
            preferred_eupmyeondong=preferred_eupmyeondong,
            strict_eupmyeondong=strict_eupmyeondong,
            expected_place_name=expected_place_name,
        )


class NaverGeocoderClient(BaseGeocoderClient):
    """네이버 클라우드 플랫폼 Maps Geocoding API (보조 어댑터)."""

    URL = "https://maps.apigw.ntruss.com/map-geocode/v2/geocode"

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        timeout_seconds: float = 10.0,
        session: Optional[requests.Session] = None,
        max_retries: int = 2,
        retry_backoff_seconds: float = 0.5,
        stop_event: Optional[threading.Event] = None,
    ) -> None:
        if not client_id.strip() or not client_secret.strip():
            raise GeocoderAuthError("NAVER_NCP_CLIENT_ID / SECRET이 설정되지 않았습니다.")
        self.client_id = client_id.strip()
        self.client_secret = client_secret.strip()
        self.timeout_seconds = timeout_seconds
        self.session = session or requests.Session()
        self.max_retries = max(0, int(max_retries))
        self.retry_backoff_seconds = max(0.0, float(retry_backoff_seconds))
        self.stop_event = stop_event

    def close(self) -> None:
        if hasattr(self.session, "close"):
            self.session.close()

    def _check_cancelled(self) -> None:
        if self.stop_event is not None and self.stop_event.is_set():
            raise InterruptedError("서버 종료 요청으로 네이버 지오코딩이 중단되었습니다.")

    def _sleep_interruptible(self, seconds: float) -> None:
        if seconds <= 0:
            self._check_cancelled()
            return
        if self.stop_event is not None:
            if self.stop_event.wait(timeout=seconds):
                raise InterruptedError("서버 종료 요청으로 네이버 지오코딩이 중단되었습니다.")
            return
        time.sleep(seconds)

    @staticmethod
    def _addr_matches_sigungu(
        addr: dict,
        expected_sigungu: Optional[str],
        expected_sido: Optional[str] = None,
    ) -> bool:
        has_sigungu = bool(expected_sigungu and expected_sigungu != "전남 외")
        has_sido = bool(expected_sido)
        if not has_sigungu and not has_sido:
            return True
        short_name = (
            expected_sigungu[:-1]
            if (expected_sigungu and len(expected_sigungu) >= 2)
            else (expected_sigungu or "")
        )

        # 1순위: addressElements 내 SIDO / SIGUGUN 구조화 필드 검증
        elements = addr.get("addressElements")
        if isinstance(elements, list):
            sido_names: list[str] = []
            sigungu_names: list[str] = []
            for elem in elements:
                if not isinstance(elem, dict):
                    continue
                types = elem.get("types")
                if isinstance(types, list) and "SIDO" in types:
                    for key in ("longName", "shortName"):
                        val = str(elem.get(key) or "").strip()
                        if val:
                            sido_names.append(val)
                if isinstance(types, list) and "SIGUGUN" in types:
                    for key in ("longName", "shortName"):
                        val = str(elem.get(key) or "").strip()
                        if val:
                            sigungu_names.append(val)
            if has_sido and sido_names:
                if not any(_sido_matches_text(expected_sido or "", v) for v in sido_names):
                    return False
            if has_sigungu and sigungu_names:
                return any(
                    v == expected_sigungu
                    or v == short_name
                    or (expected_sigungu or "") in v.split()
                    for v in sigungu_names
                )
            if has_sido and sido_names and not has_sigungu:
                return True

        # 2순위: roadAddress / jibunAddress 문자열 검증
        addr_text = " ".join(
            filter(
                None,
                [
                    str(addr.get("roadAddress") or ""),
                    str(addr.get("jibunAddress") or ""),
                ],
            )
        )
        if not addr_text.strip():
            return True
        if has_sido and not _sido_matches_text(expected_sido or "", addr_text):
            return False
        if not has_sigungu:
            return True
        assert expected_sigungu is not None
        return _sigungu_matches_addr_text(
            expected_sigungu,
            short_name,
            addr_text,
            expected_sido=expected_sido if has_sido else None,
        )

    @staticmethod
    def _is_imprecise_address_doc(addr: dict) -> bool:
        """네이버 Geocoding 응답이 건물/지번이 아닌 행정구역 중심점인지 판별한다."""
        elements = addr.get("addressElements")
        if not isinstance(elements, list):
            return False
        has_no_element = False
        has_valid_no = False
        for elem in elements:
            if not isinstance(elem, dict):
                continue
            types = elem.get("types")
            if not isinstance(types, list):
                continue
            if "BUILDING_NUMBER" in types or "LAND_NUMBER" in types:
                has_no_element = True
                long_val = str(elem.get("longName") or "").strip()
                short_val = str(elem.get("shortName") or "").strip()
                if long_val or short_val:
                    has_valid_no = True
        return has_no_element and not has_valid_no

    def geocode_address(
        self,
        query: str,
        expected_sigungu: Optional[str] = None,
        expected_sido: Optional[str] = None,
    ) -> Optional[tuple[float, float]]:
        resp = None
        for attempt in range(self.max_retries + 1):
            self._check_cancelled()
            try:
                resp = self.session.get(
                    self.URL,
                    headers={
                        "x-ncp-apigw-api-key-id": self.client_id,
                        "x-ncp-apigw-api-key": self.client_secret,
                    },
                    params={"query": query},
                    timeout=self.timeout_seconds,
                )
            except requests.RequestException as exc:
                if attempt < self.max_retries:
                    if self.retry_backoff_seconds > 0:
                        self._sleep_interruptible(self.retry_backoff_seconds * (2**attempt))
                    continue
                logger.warning("네이버 지오코딩 네트워크 오류 (query=%s): %s", query, exc)
                raise GeocoderTransientError(f"네이버 API 네트워크 오류: {exc}") from exc

            if resp.status_code in (401, 403):
                raise GeocoderAuthError(f"네이버 Geocoding API 인증 실패 (HTTP {resp.status_code})")
            if resp.status_code == 429:
                if attempt < self.max_retries:
                    wait_sec = _parse_retry_after_seconds(
                        resp, self.retry_backoff_seconds * (2**attempt)
                    )
                    if wait_sec > 0:
                        self._sleep_interruptible(wait_sec)
                    continue
                raise GeocoderQuotaError("네이버 Geocoding API 호출 한도 초과 (HTTP 429)")
            if resp.status_code == 408 or resp.status_code >= 500:
                if attempt < self.max_retries:
                    if self.retry_backoff_seconds > 0:
                        self._sleep_interruptible(self.retry_backoff_seconds * (2**attempt))
                    continue
                raise GeocoderTransientError(f"네이버 API 서버 오류 (HTTP {resp.status_code})")
            if resp.status_code != 200:
                return None
            break

        assert resp is not None
        try:
            payload = resp.json()
            addresses = payload.get("addresses") if isinstance(payload, dict) else None
        except (ValueError, TypeError, AttributeError) as exc:
            logger.warning("네이버 API JSON 파싱 오류 (query=%s): %s", query, exc)
            raise GeocoderTransientError(f"네이버 API 비정상 JSON 응답: {exc}") from exc

        if not addresses:
            return None
        for addr in addresses:
            if not isinstance(addr, dict):
                continue
            if self._is_imprecise_address_doc(addr):
                continue
            if (expected_sigungu or expected_sido) and not self._addr_matches_sigungu(
                addr, expected_sigungu, expected_sido=expected_sido
            ):
                continue
            try:
                return float(addr["y"]), float(addr["x"])
            except (KeyError, TypeError, ValueError):
                continue
        return None


class GeocodeCache:
    """영속 지오코딩 캐시 (SQLite WAL 증분 저장 + 기존 JSON 하위 호환·자동 무중단 마이그레이션 지원)."""

    def __init__(self, path: Path, *, gc_max_age_days: int = 180, preload: bool = True) -> None:
        self.path = path
        self.gc_max_age_days = max(0, int(gc_max_age_days))
        self.preload = bool(preload)
        self._is_sqlite = path.suffix.lower() in (".db", ".sqlite", ".sqlite3")
        self._data: dict[str, dict] = {}
        self._dirty = False
        self._pending_upserts: dict[str, dict] = {}
        self._pending_deletes: set[str] = set()
        self.load()

    def _connect_sqlite(self, *, set_wal: bool = False) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.path), timeout=10.0, isolation_level=None)
        try:
            conn.row_factory = sqlite3.Row
            if set_wal:
                conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA journal_size_limit=67108864")
            return conn
        except Exception:
            conn.close()
            raise

    def _init_sqlite_and_load(self) -> None:
        self._data = {}
        self._pending_upserts.clear()
        self._pending_deletes.clear()
        try:
            conn = self._connect_sqlite(set_wal=True)
            try:
                conn.executescript(_SQLITE_CACHE_SCHEMA_SQL)
                if self.preload:
                    rows = conn.execute("SELECT * FROM geocode_cache").fetchall()
                    for row in rows:
                        try:
                            attempted = json.loads(row["attempted_queries"] or "[]")
                        except json.JSONDecodeError:
                            attempted = []
                        entry: dict = {
                            "lat": row["lat"],
                            "lng": row["lng"],
                            "matched_query": row["matched_query"],
                            "stage": row["stage"],
                            "updated_at": row["updated_at"],
                        }
                        if row["fail_reason_code"]:
                            entry["fail_reason_code"] = row["fail_reason_code"]
                        if row["fail_reason_detail"]:
                            entry["fail_reason_detail"] = row["fail_reason_detail"]
                        if attempted:
                            entry["attempted_queries"] = attempted
                        self._data[str(row["cache_key"])] = entry
            finally:
                conn.close()
        except sqlite3.DatabaseError as exc:
            if not _is_sqlite_corruption_error(exc):
                raise
            ts = datetime.now(_KST).strftime("%Y%m%d%H%M%S")
            backup_path = self.path.with_name(f"{self.path.name}.corrupt.{ts}")
            try:
                if self.path.exists():
                    os.replace(self.path, backup_path)
                for suffix in ("-wal", "-shm"):
                    side = self.path.with_name(f"{self.path.name}{suffix}")
                    if side.exists():
                        side.unlink()
                logger.warning(
                    "SQLite 지오코딩 캐시 손상 감지 - %s 로 백업 후 새 DB로 초기화: %s",
                    backup_path.name,
                    exc,
                )
            except OSError:
                logger.warning("SQLite 지오코딩 캐시 초기화 실패(%s): %s", self.path, exc)
            conn = self._connect_sqlite(set_wal=True)
            try:
                conn.executescript(_SQLITE_CACHE_SCHEMA_SQL)
            finally:
                conn.close()
            self._data = {}

        # SQLite 테이블이 비어 있고 동일 디렉토리에 구 geocode_cache.json 이 있으면 자동 무중단 마이그레이션
        if self.preload and not self._data:
            legacy_json = self.path.with_name(LEGACY_GEOCODE_CACHE_JSON_NAME)
            if legacy_json.is_file():
                self._migrate_legacy_json(legacy_json)

    def _migrate_legacy_json(self, legacy_json: Path) -> None:
        try:
            raw = json.loads(legacy_json.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("구 JSON 지오코딩 캐시(%s) 마이그레이션 로드 실패: %s", legacy_json, exc)
            return

        now_iso = datetime.now(_KST).isoformat(timespec="seconds")
        migrated_count = 0
        for key, entry in raw.items():
            if not isinstance(entry, dict):
                continue
            normalized_entry = dict(entry)
            normalized_entry.setdefault("updated_at", now_iso)
            self._data[str(key)] = normalized_entry
            self._pending_upserts[str(key)] = normalized_entry
            migrated_count += 1

        if migrated_count > 0:
            self._dirty = True
            self.save()
        ts = datetime.now(_KST).strftime("%Y%m%d%H%M%S")
        migrated_backup = legacy_json.with_name(f"{legacy_json.name}.migrated.{ts}")
        try:
            os.replace(legacy_json, migrated_backup)
            logger.info(
                "구 JSON 지오코딩 캐시 %d건을 SQLite(%s)로 자동 마이그레이션했습니다 (원본 백업: %s).",
                migrated_count,
                self.path.name,
                migrated_backup.name,
            )
        except OSError as exc:
            logger.warning("마이그레이션된 구 JSON 캐시 백업 리네임 실패: %s", exc)

    def load(self) -> None:
        if self._is_sqlite:
            self._init_sqlite_and_load()
            return
        if not self.path.exists():
            self._data = {}
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._data = raw
            else:
                raise json.JSONDecodeError("캐시 루트가 JSON 객체가 아닙니다.", "", 0)
        except (OSError, json.JSONDecodeError) as exc:
            # 손상된 캐시는 백업 후 새 캐시로 초기화해 기존 누적분 영구 유실 방지
            ts = datetime.now(_KST).strftime("%Y%m%d%H%M%S")
            backup_path = self.path.with_name(f"{self.path.name}.corrupt.{ts}")
            try:
                os.replace(self.path, backup_path)
                logger.warning(
                    "지오코딩 캐시 손상 감지 - %s 로 백업 후 새 캐시 초기화: %s",
                    backup_path.name,
                    exc,
                )
            except OSError:
                logger.warning("지오코딩 캐시 로드 실패(%s), 새 캐시로 초기화: %s", self.path, exc)
            self._data = {}

    def get(self, key: str) -> Optional[GeocodeResult]:
        entry = self._data.get(key)
        if not isinstance(entry, dict):
            return None
        raw_attempted = entry.get("attempted_queries")
        attempted = (
            tuple(str(q) for q in raw_attempted)
            if isinstance(raw_attempted, list)
            else ()
        )
        return GeocodeResult(
            latitude=entry.get("lat"),
            longitude=entry.get("lng"),
            matched_query=entry.get("matched_query"),
            stage=entry.get("stage"),
            fail_reason_code=entry.get("fail_reason_code"),
            fail_reason_detail=entry.get("fail_reason_detail"),
            attempted_queries=attempted,
        )

    def get_updated_at(self, key: str) -> Optional[datetime]:
        entry = self._data.get(key)
        if not isinstance(entry, dict):
            return None
        raw_ts = entry.get("updated_at")
        if not raw_ts:
            return None
        try:
            dt = datetime.fromisoformat(str(raw_ts))
            return dt if dt.tzinfo is not None else dt.replace(tzinfo=_KST)
        except ValueError:
            return None

    def put(self, key: str, result: GeocodeResult) -> None:
        entry: dict = {
            "lat": result.latitude,
            "lng": result.longitude,
            "matched_query": result.matched_query,
            "stage": result.stage,
            "updated_at": datetime.now(_KST).isoformat(timespec="seconds"),
        }
        if result.fail_reason_code:
            entry["fail_reason_code"] = result.fail_reason_code
        if result.fail_reason_detail:
            entry["fail_reason_detail"] = result.fail_reason_detail
        if result.attempted_queries:
            entry["attempted_queries"] = list(result.attempted_queries)
        self._data[key] = entry
        if self._is_sqlite:
            self._pending_upserts[key] = entry
            self._pending_deletes.discard(key)
        self._dirty = True

    def delete(self, key: str) -> None:
        """단일 캐시 키를 삭제 예약한다 (preload=False SQLite 인스턴스에서도 안전하게 DELETE 반영)."""
        existed = self._data.pop(key, None) is not None
        if self._is_sqlite:
            self._pending_upserts.pop(key, None)
            self._pending_deletes.add(key)
            self._dirty = True
        elif existed:
            self._dirty = True

    def prune_stale(
        self,
        active_keys: Optional[set[str]] = None,
        *,
        max_age_days: Optional[int] = None,
        now: Optional[datetime] = None,
    ) -> int:
        """현재 활성 목록에 없으면서 max_age_days 이상 오래된 구 캐시 키를 정리한다."""
        days = self.gc_max_age_days if max_age_days is None else max(0, int(max_age_days))
        if days <= 0 or not self._data:
            return 0
        cutoff = (now or datetime.now(_KST)).astimezone(_KST) - timedelta(days=days)
        active = active_keys or set()
        stale_keys: list[str] = []
        for key in list(self._data.keys()):
            if key in active:
                continue
            updated_at = self.get_updated_at(key)
            if updated_at is None or updated_at.astimezone(_KST) < cutoff:
                stale_keys.append(key)
        for key in stale_keys:
            del self._data[key]
            if self._is_sqlite:
                self._pending_upserts.pop(key, None)
                self._pending_deletes.add(key)
        if stale_keys:
            self._dirty = True
            logger.info("지오코딩 캐시 오래된 비활성 키 %d건을 정리했습니다.", len(stale_keys))
        return len(stale_keys)

    def save(self) -> None:
        if self._is_sqlite:
            if not self._dirty and not self._pending_upserts and not self._pending_deletes and self.path.exists():
                return
            conn = self._connect_sqlite()
            try:
                conn.execute("BEGIN IMMEDIATE")
                try:
                    # 테스트 등에서 _data를 직접 대입한 경우까지 안전 반영
                    if self._dirty and not self._pending_upserts and not self._pending_deletes and self._data:
                        for k, v in self._data.items():
                            if isinstance(v, dict):
                                self._pending_upserts[k] = v

                    if self._pending_upserts:
                        now_iso = datetime.now(_KST).isoformat(timespec="seconds")
                        rows = [
                            (
                                k,
                                entry.get("lat"),
                                entry.get("lng"),
                                entry.get("matched_query"),
                                entry.get("stage"),
                                entry.get("fail_reason_code"),
                                entry.get("fail_reason_detail"),
                                json.dumps(entry.get("attempted_queries") or [], ensure_ascii=False),
                                str(entry.get("updated_at") or now_iso),
                            )
                            for k, entry in self._pending_upserts.items()
                        ]
                        conn.executemany(
                            """
                            INSERT INTO geocode_cache (
                                cache_key, lat, lng, matched_query, stage,
                                fail_reason_code, fail_reason_detail, attempted_queries, updated_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                            ON CONFLICT(cache_key) DO UPDATE SET
                                lat = excluded.lat,
                                lng = excluded.lng,
                                matched_query = excluded.matched_query,
                                stage = excluded.stage,
                                fail_reason_code = excluded.fail_reason_code,
                                fail_reason_detail = excluded.fail_reason_detail,
                                attempted_queries = excluded.attempted_queries,
                                updated_at = excluded.updated_at
                            """,
                            rows,
                        )
                    if self._pending_deletes:
                        conn.executemany(
                            "DELETE FROM geocode_cache WHERE cache_key = ?",
                            [(k,) for k in self._pending_deletes],
                        )
                    conn.execute("COMMIT")
                except Exception:
                    if conn.in_transaction:
                        conn.execute("ROLLBACK")
                    raise
            finally:
                conn.close()
            self._pending_upserts.clear()
            self._pending_deletes.clear()
            self._dirty = False
            return

        if not self._dirty and self.path.exists():
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_name(f"{self.path.name}.{os.getpid()}.tmp")
        # 컴팩트 JSON 직렬화로 SD카드 쓰기량 및 파일 크기를 절감
        payload = json.dumps(self._data, ensure_ascii=False, separators=(",", ":"))
        with tmp_path.open("w", encoding="utf-8") as fp:
            fp.write(payload)
            fp.flush()
            try:
                os.fsync(fp.fileno())
            except OSError:
                pass
        os.replace(tmp_path, self.path)
        self._dirty = False

    def checkpoint_wal(self) -> None:
        """SQLite WAL 로그를 메인 DB 파일로 정리(TRUNCATE)한다."""
        if not self._is_sqlite or not self.path.exists():
            return
        conn = self._connect_sqlite()
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.OperationalError:
            pass
        finally:
            conn.close()


class StoreGeocoder:
    """3단계 폴백 + 100건 단위 원자적 체크포인트 지오코딩 오케스트레이터."""

    def __init__(
        self,
        client: BaseGeocoderClient,
        cache: GeocodeCache,
        failed_csv_path: Optional[Path] = None,
        checkpoint_every: int = 100,
        request_delay_seconds: float = 0.05,
        retry_failed_cache: bool = False,
        failed_cache_retry_days: int = 0,
        max_consecutive_transient_errors: int = 10,
        max_total_transient_errors: int = 50,
        address_typos_path: Optional[Path] = None,
        stop_event: Optional[threading.Event] = None,
    ) -> None:
        self.client = client
        self.cache = cache
        self.failed_csv_path = failed_csv_path
        self.checkpoint_every = max(1, checkpoint_every)
        self.request_delay_seconds = max(0.0, request_delay_seconds)
        self.retry_failed_cache = retry_failed_cache
        self.failed_cache_retry_days = max(0, int(failed_cache_retry_days))
        self.max_consecutive_transient_errors = max(0, int(max_consecutive_transient_errors))
        self.max_total_transient_errors = max(0, int(max_total_transient_errors))
        self.stop_event = stop_event
        if stop_event is not None and hasattr(client, "stop_event") and getattr(client, "stop_event") is None:
            setattr(client, "stop_event", stop_event)
        resolved_typos_path = (
            address_typos_path
            if address_typos_path is not None
            else (cache.path.parent / DEFAULT_ADDRESS_TYPOS_FILENAME)
        )
        self.extra_address_typos: tuple[tuple[str, str], ...] = load_extra_address_typos(
            resolved_typos_path
        )
        self._address_typos_mtime: Optional[datetime] = None
        if self.extra_address_typos and resolved_typos_path.is_file():
            try:
                self._address_typos_mtime = datetime.fromtimestamp(
                    resolved_typos_path.stat().st_mtime,
                    tz=_KST,
                )
            except OSError:
                self._address_typos_mtime = None
        if self.extra_address_typos:
            logger.info(
                "외부 주소 오타 사전 %d건을 로드했습니다 (%s).",
                len(self.extra_address_typos),
                resolved_typos_path,
            )
        try:
            addr_sig = inspect.signature(client.geocode_address)
            self._address_accepts_sigungu = "expected_sigungu" in addr_sig.parameters
            self._address_accepts_sido = "expected_sido" in addr_sig.parameters
        except (TypeError, ValueError):
            self._address_accepts_sigungu = False
            self._address_accepts_sido = False
        try:
            sig = inspect.signature(client.geocode_keyword)
            self._keyword_accepts_sigungu = "expected_sigungu" in sig.parameters
            self._keyword_accepts_sido = "expected_sido" in sig.parameters
            self._keyword_accepts_emd = "preferred_eupmyeondong" in sig.parameters
            self._keyword_accepts_strict_emd = "strict_eupmyeondong" in sig.parameters
            self._keyword_accepts_place_name = "expected_place_name" in sig.parameters
        except (TypeError, ValueError):
            self._keyword_accepts_sigungu = False
            self._keyword_accepts_sido = False
            self._keyword_accepts_emd = False
            self._keyword_accepts_strict_emd = False
            self._keyword_accepts_place_name = False
        self._supports_keyword = bool(
            getattr(client, "supports_keyword_search", False)
        ) or (type(client).geocode_keyword is not BaseGeocoderClient.geocode_keyword)

    def _should_use_cached_entry(self, key: str, cached: GeocodeResult, sigungu: str) -> bool:
        """캐시 엔트리를 재사용할지 여부를 판별한다(성공 좌표 재검증 + 실패 캐시 쿨다운 지원)."""
        if cached.latitude is not None and cached.longitude is not None:
            return is_valid_coordinate(cached.latitude, cached.longitude, sigungu)
        if cached.stage in ("online_url", "empty_address"):
            return True
        if not self.retry_failed_cache:
            return True
        if self.failed_cache_retry_days > 0:
            updated_at = self.cache.get_updated_at(key)
            if updated_at is not None:
                updated_kst = updated_at.astimezone(_KST)
                # 외부 오타 사전(address_typos.json)이 실패 캐시 기록 이후 갱신되었으면 쿨다운을 자동 우회해 재시도
                if (
                    self._address_typos_mtime is not None
                    and self._address_typos_mtime > updated_kst
                ):
                    return False
                age = datetime.now(_KST) - updated_kst
                if age < timedelta(days=self.failed_cache_retry_days):
                    return True
        return False

    def _check_cancelled(self) -> None:
        if self.stop_event is not None and self.stop_event.is_set():
            raise InterruptedError("서버 종료 요청으로 지오코딩이 중단되었습니다.")

    def _sleep_interruptible(self, seconds: float) -> None:
        if seconds <= 0:
            self._check_cancelled()
            return
        if self.stop_event is not None:
            if self.stop_event.wait(timeout=seconds):
                raise InterruptedError("서버 종료 요청으로 지오코딩이 중단되었습니다.")
            return
        time.sleep(seconds)

    def _cache_key(self, store: NormalizedStore) -> str:
        return f"{store.sigungu}|{store.address}|{store.name}"

    def geocode_store(self, store: NormalizedStore) -> tuple[GeocodeResult, int]:
        """단일 가맹점을 3단계 폴백 체인으로 지오코딩한다. (결과, API 호출 횟수) 반환."""
        cleaned_addr = (store.address or "").strip()
        if not cleaned_addr:
            return (
                GeocodeResult(
                    latitude=None,
                    longitude=None,
                    stage="empty_address",
                    fail_reason_code=FAIL_REASON_EMPTY_ADDRESS,
                    fail_reason_detail="주소가 비어 있어 좌표 변환을 수행할 수 없습니다.",
                ),
                0,
            )
        if _URL_RE.match(cleaned_addr):
            return (
                GeocodeResult(
                    latitude=None,
                    longitude=None,
                    stage="online_url",
                    fail_reason_code=FAIL_REASON_ONLINE_URL,
                    fail_reason_detail="온라인 URL 주소로 오프라인 위치 좌표 변환 대상이 아닙니다.",
                ),
                0,
            )
        if isinstance(self.client, NoOpGeocoderClient):
            return (
                GeocodeResult(
                    latitude=None,
                    longitude=None,
                    stage="noop",
                    fail_reason_code=FAIL_REASON_NOOP_GEOCODER,
                    fail_reason_detail="지오코딩 공급자가 비활성화(none) 또는 API 키 미설정 상태입니다.",
                ),
                0,
            )

        api_calls = 0
        out_of_bounds_sample: Optional[tuple[str, str, float, float]] = None
        attempted_queries: list[str] = []
        outside_region = (
            extract_outside_region(store.address) if store.sigungu == "전남 외" else None
        )
        expected_sido: Optional[str] = (
            outside_region[0]
            if outside_region
            else ("전남" if store.sigungu != "전남 외" else None)
        )
        expected_sigungu: Optional[str] = (
            outside_region[1] if outside_region else store.sigungu
        )

        # 1~3단계 주소 검색
        for stage, query in build_fallback_address_queries(
            store.address,
            store.sigungu,
            extra_typos=self.extra_address_typos,
        ):
            self._check_cancelled()
            attempted_queries.append(f"{stage}:{query}")
            api_calls += 1
            try:
                if self._address_accepts_sigungu and self._address_accepts_sido:
                    coords = self.client.geocode_address(
                        query,
                        expected_sigungu=expected_sigungu,
                        expected_sido=expected_sido,
                    )
                elif self._address_accepts_sigungu:
                    coords = self.client.geocode_address(query, expected_sigungu=store.sigungu)
                else:
                    coords = self.client.geocode_address(query)
            except GeocoderTransientError as exc:
                # 일시 장애 시 하위 폴백 폭주 및 부정확한 키워드 좌표 영속 캐싱 방지를 위해 즉시 중단
                return (
                    GeocodeResult(
                        latitude=None,
                        longitude=None,
                        stage="transient_error",
                        fail_reason_code=FAIL_REASON_TRANSIENT_ERROR,
                        fail_reason_detail=f"지오코딩 API 일시 오류: {exc}",
                        attempted_queries=tuple(attempted_queries),
                    ),
                    api_calls,
                )
            if self.request_delay_seconds > 0:
                self._sleep_interruptible(self.request_delay_seconds)
            if coords:
                if is_valid_coordinate(coords[0], coords[1], store.sigungu):
                    return (
                        GeocodeResult(
                            latitude=round(coords[0], 6),
                            longitude=round(coords[1], 6),
                            matched_query=query,
                            stage=stage,
                            attempted_queries=tuple(attempted_queries),
                        ),
                        api_calls,
                    )
                if out_of_bounds_sample is None:
                    out_of_bounds_sample = (stage, query, coords[0], coords[1])

        # 3단계 최종 폴백: 키워드 검색을 지원하는 클라이언트(카카오 등)에서만 실행
        # H-2: '전남 외' 매장은 주소에서 시·도가 확인된 경우에만 지역 접두사와 함께 키워드 폴백을 허용해 전국 오매핑 차단
        if self._supports_keyword and (store.sigungu != "전남 외" or outside_region is not None):
            keyword_candidates: list[tuple[str, str]] = []
            seen_keywords: set[str] = set()
            expected_emd = extract_eupmyeondong(
                store.address,
                store.sigungu,
                extra_typos=self.extra_address_typos,
            )
            generic_name = _is_too_generic_store_name(store.name)
            outside_prefix = (
                " ".join(filter(None, outside_region)) if outside_region is not None else ""
            )

            def _add_kw(stage_name: str, kw: Optional[str]) -> None:
                v = re.sub(r"\s+", " ", (kw or "").strip())
                if v and v not in seen_keywords:
                    seen_keywords.add(v)
                    keyword_candidates.append((stage_name, v))

            # 일반 업종명/2글자 이하 짧은 상호는 시·군 단독 검색 시 오매핑 위험이 커 읍·면·동 동반 시에만 검색
            if expected_emd and store.sigungu != "전남 외":
                if expected_emd not in store.name:
                    _add_kw("stage3_emd_keyword", f"{store.sigungu} {expected_emd} {store.name}")
                cleaned_name_emd = clean_store_name_for_keyword(store.name)
                if cleaned_name_emd and cleaned_name_emd != store.name.strip() and expected_emd not in cleaned_name_emd:
                    _add_kw("stage3_emd_clean_keyword", f"{store.sigungu} {expected_emd} {cleaned_name_emd}")

            if not generic_name:
                region_prefix = store.sigungu if store.sigungu != "전남 외" else outside_prefix
                base_keyword = f"{region_prefix} {store.name}".strip()
                _add_kw("stage3_keyword", base_keyword)

                cleaned_name = clean_store_name_for_keyword(store.name)
                if cleaned_name and cleaned_name != store.name.strip() and not _is_too_generic_store_name(cleaned_name):
                    clean_kw = f"{region_prefix} {cleaned_name}".strip()
                    _add_kw("stage3_clean_keyword", clean_kw)

            bldg_kw = extract_building_keyword(
                store.address,
                store.sigungu if store.sigungu != "전남 외" else outside_prefix,
                extra_typos=self.extra_address_typos,
            )
            if bldg_kw and expected_emd and expected_emd not in bldg_kw:
                region_prefix = store.sigungu if store.sigungu != "전남 외" else outside_prefix
                if region_prefix and bldg_kw.startswith(f"{region_prefix} "):
                    bldg_only = bldg_kw[len(region_prefix) :].strip()
                    _add_kw(
                        "stage3_building_emd_keyword",
                        f"{region_prefix} {expected_emd} {bldg_only}",
                    )
            _add_kw("stage3_building_keyword", bldg_kw)

            for kw_stage, kw in keyword_candidates:
                self._check_cancelled()
                attempted_queries.append(f"{kw_stage}:{kw}")
                api_calls += 1
                is_building_stage = kw_stage in (
                    "stage3_building_keyword",
                    "stage3_building_emd_keyword",
                )
                strict_emd = bool(
                    expected_emd
                    and (
                        (
                            generic_name
                            and kw_stage in ("stage3_emd_keyword", "stage3_emd_clean_keyword")
                        )
                        or is_building_stage
                    )
                )
                try:
                    kw_kwargs: dict[str, object] = {}
                    if self._keyword_accepts_sigungu:
                        kw_kwargs["expected_sigungu"] = (
                            expected_sigungu if self._keyword_accepts_sido else store.sigungu
                        )
                    if self._keyword_accepts_sido:
                        kw_kwargs["expected_sido"] = expected_sido
                    if self._keyword_accepts_emd:
                        kw_kwargs["preferred_eupmyeondong"] = expected_emd
                    if self._keyword_accepts_strict_emd:
                        kw_kwargs["strict_eupmyeondong"] = strict_emd
                    if self._keyword_accepts_place_name and not is_building_stage:
                        kw_kwargs["expected_place_name"] = store.name
                    coords = self.client.geocode_keyword(kw, **kw_kwargs)  # type: ignore[arg-type]
                except GeocoderTransientError as exc:
                    return (
                        GeocodeResult(
                            latitude=None,
                            longitude=None,
                            stage="transient_error",
                            fail_reason_code=FAIL_REASON_TRANSIENT_ERROR,
                            fail_reason_detail=f"지오코딩 API 일시 오류: {exc}",
                            attempted_queries=tuple(attempted_queries),
                        ),
                        api_calls,
                    )
                if self.request_delay_seconds > 0:
                    self._sleep_interruptible(self.request_delay_seconds)
                if coords:
                    if is_valid_coordinate(coords[0], coords[1], store.sigungu):
                        return (
                            GeocodeResult(
                                latitude=round(coords[0], 6),
                                longitude=round(coords[1], 6),
                                matched_query=kw,
                                stage=kw_stage,
                                attempted_queries=tuple(attempted_queries),
                            ),
                            api_calls,
                        )
                    if out_of_bounds_sample is None:
                        out_of_bounds_sample = (kw_stage, kw, coords[0], coords[1])

        if out_of_bounds_sample is not None:
            ob_stage, ob_query, ob_lat, ob_lng = out_of_bounds_sample
            return (
                GeocodeResult(
                    latitude=None,
                    longitude=None,
                    stage="out_of_bounds",
                    fail_reason_code=FAIL_REASON_OUT_OF_BOUNDS,
                    fail_reason_detail=(
                        f"반환 좌표({ob_lat:.5f}, {ob_lng:.5f})가 '{store.sigungu}' 유효 범위를 벗어남 "
                        f"({ob_stage}: {ob_query})"
                    ),
                    attempted_queries=tuple(attempted_queries),
                ),
                api_calls,
            )

        return (
            GeocodeResult(
                latitude=None,
                longitude=None,
                stage="failed",
                fail_reason_code=FAIL_REASON_NO_RESULT,
                fail_reason_detail=(
                    f"주소·키워드 {len(attempted_queries)}단계 폴백 검색 결과가 모두 없습니다."
                ),
                attempted_queries=tuple(attempted_queries),
            ),
            api_calls,
        )

    def geocode_custom_query(
        self,
        store: NormalizedStore,
        query: str,
    ) -> tuple[GeocodeResult, int]:
        """관리자가 입력한 커스텀 주소/상호 쿼리로 단건 좌표를 조회한다. (결과, API 호출 횟수) 반환."""
        cleaned = re.sub(r"\s+", " ", (query or "").strip())
        if not cleaned:
            return (
                GeocodeResult(
                    latitude=None,
                    longitude=None,
                    stage="empty_address",
                    fail_reason_code=FAIL_REASON_EMPTY_ADDRESS,
                    fail_reason_detail="검색할 주소 또는 상호를 입력해 주세요.",
                ),
                0,
            )
        if isinstance(self.client, NoOpGeocoderClient):
            return (
                GeocodeResult(
                    latitude=None,
                    longitude=None,
                    stage="noop",
                    fail_reason_code=FAIL_REASON_NOOP_GEOCODER,
                    fail_reason_detail="지오코딩 공급자가 비활성화(none) 또는 API 키 미설정 상태입니다.",
                ),
                0,
            )

        api_calls = 0
        attempted_queries: list[str] = []
        out_of_bounds_sample: Optional[tuple[str, str, float, float]] = None
        outside_region = (
            extract_outside_region(cleaned)
            if store.sigungu == "전남 외"
            else None
        )
        expected_sido: Optional[str] = (
            outside_region[0]
            if outside_region
            else ("전남" if store.sigungu != "전남 외" else None)
        )
        expected_sigungu: Optional[str] = (
            outside_region[1] if outside_region else store.sigungu
        )

        # 1단계: 커스텀 주소 검색
        self._check_cancelled()
        attempted_queries.append(f"custom_address:{cleaned}")
        api_calls += 1
        try:
            if self._address_accepts_sigungu and self._address_accepts_sido:
                coords = self.client.geocode_address(
                    cleaned,
                    expected_sigungu=expected_sigungu,
                    expected_sido=expected_sido,
                )
            elif self._address_accepts_sigungu:
                coords = self.client.geocode_address(cleaned, expected_sigungu=store.sigungu)
            else:
                coords = self.client.geocode_address(cleaned)
        except GeocoderTransientError as exc:
            return (
                GeocodeResult(
                    latitude=None,
                    longitude=None,
                    stage="transient_error",
                    fail_reason_code=FAIL_REASON_TRANSIENT_ERROR,
                    fail_reason_detail=f"지오코딩 API 일시 오류: {exc}",
                    attempted_queries=tuple(attempted_queries),
                ),
                api_calls,
            )
        if coords:
            if is_valid_coordinate(coords[0], coords[1], store.sigungu):
                return (
                    GeocodeResult(
                        latitude=round(coords[0], 6),
                        longitude=round(coords[1], 6),
                        matched_query=cleaned,
                        stage="custom_query",
                        attempted_queries=tuple(attempted_queries),
                    ),
                    api_calls,
                )
            out_of_bounds_sample = ("custom_address", cleaned, coords[0], coords[1])

        # 2단계: 키워드 검색 지원 시 커스텀 키워드 검색
        if self._supports_keyword:
            self._check_cancelled()
            attempted_queries.append(f"custom_keyword:{cleaned}")
            api_calls += 1
            try:
                kw_kwargs: dict[str, object] = {}
                if self._keyword_accepts_sigungu:
                    kw_kwargs["expected_sigungu"] = (
                        expected_sigungu if self._keyword_accepts_sido else store.sigungu
                    )
                if self._keyword_accepts_sido:
                    kw_kwargs["expected_sido"] = expected_sido
                coords = self.client.geocode_keyword(cleaned, **kw_kwargs)  # type: ignore[arg-type]
            except GeocoderTransientError as exc:
                return (
                    GeocodeResult(
                        latitude=None,
                        longitude=None,
                        stage="transient_error",
                        fail_reason_code=FAIL_REASON_TRANSIENT_ERROR,
                        fail_reason_detail=f"지오코딩 API 일시 오류: {exc}",
                        attempted_queries=tuple(attempted_queries),
                    ),
                    api_calls,
                )
            if coords:
                if is_valid_coordinate(coords[0], coords[1], store.sigungu):
                    return (
                        GeocodeResult(
                            latitude=round(coords[0], 6),
                            longitude=round(coords[1], 6),
                            matched_query=cleaned,
                            stage="custom_query",
                            attempted_queries=tuple(attempted_queries),
                        ),
                        api_calls,
                    )
                if out_of_bounds_sample is None:
                    out_of_bounds_sample = ("custom_keyword", cleaned, coords[0], coords[1])

        if out_of_bounds_sample is not None:
            ob_stage, ob_query, ob_lat, ob_lng = out_of_bounds_sample
            return (
                GeocodeResult(
                    latitude=None,
                    longitude=None,
                    stage="out_of_bounds",
                    fail_reason_code=FAIL_REASON_OUT_OF_BOUNDS,
                    fail_reason_detail=(
                        f"반환 좌표({ob_lat:.5f}, {ob_lng:.5f})가 '{store.sigungu}' 유효 범위를 벗어남 "
                        f"({ob_stage}: {ob_query})"
                    ),
                    attempted_queries=tuple(attempted_queries),
                ),
                api_calls,
            )

        return (
            GeocodeResult(
                latitude=None,
                longitude=None,
                stage="failed",
                fail_reason_code=FAIL_REASON_NO_RESULT,
                fail_reason_detail=f"커스텀 쿼리('{cleaned}') 검색 결과가 없습니다.",
                attempted_queries=tuple(attempted_queries),
            ),
            api_calls,
        )

    @staticmethod
    def _build_failure_record(
        store: NormalizedStore,
        result: GeocodeResult,
    ) -> GeocodeFailureRecord:
        reason_code = result.fail_reason_code
        reason_detail = result.fail_reason_detail
        if not reason_code:
            if result.stage == "online_url":
                reason_code = FAIL_REASON_ONLINE_URL
                reason_detail = reason_detail or "온라인 URL 주소로 오프라인 위치 좌표 변환 대상이 아닙니다."
            elif result.stage == "empty_address":
                reason_code = FAIL_REASON_EMPTY_ADDRESS
                reason_detail = reason_detail or "주소가 비어 있어 좌표 변환을 수행할 수 없습니다."
            elif result.stage == "transient_error":
                reason_code = FAIL_REASON_TRANSIENT_ERROR
                reason_detail = reason_detail or "지오코딩 API 일시 오류가 발생했습니다."
            elif result.stage == "out_of_bounds":
                reason_code = FAIL_REASON_OUT_OF_BOUNDS
                reason_detail = reason_detail or "반환된 좌표가 유효 경계를 벗어났습니다."
            elif result.stage == "noop":
                reason_code = FAIL_REASON_NOOP_GEOCODER
                reason_detail = reason_detail or "지오코딩 공급자가 비활성화 상태입니다."
            else:
                reason_code = FAIL_REASON_NO_RESULT
                reason_detail = reason_detail or "주소·키워드 폴백 검색 결과가 없습니다."
        return GeocodeFailureRecord(
            store_id=store.id,
            source_seq_no=store.source_seq_no,
            sigungu=store.sigungu,
            name=store.name,
            category=store.category,
            address=store.address,
            reason_code=reason_code,
            reason_detail=reason_detail or FAIL_REASON_LABELS.get(reason_code, reason_code),
            attempted_queries=result.attempted_queries,
        )

    def geocode_all(
        self,
        stores: list[NormalizedStore],
        *,
        progress_callback: Optional[Callable[[int, int], None]] = None,
        prune_stale: bool = True,
        manual_coordinates: Optional[dict[str, tuple[float, float]]] = None,
    ) -> GeocodeStats:
        """전체 가맹점 목록을 지오코딩하고 100건마다 캐시를 원자적으로 저장한다."""
        cache_hits = 0
        total_api_calls = 0
        succeeded = 0
        failed_records: list[GeocodeFailureRecord] = []
        store_results: dict[str, GeocodeResult] = {}
        processed_since_checkpoint = 0
        consecutive_transient_errors = 0
        total_transient_errors = 0
        completed_all = False
        total_stores = len(stores)
        processed_count = 0
        manual_map = manual_coordinates or {}
        if progress_callback is not None:
            progress_callback(0, total_stores)
        # 동일 주소(같은 건물·상가) 다수 매장의 중복 주소 API 호출을 줄이기 위한 세션 내 주소 캐시
        # M-3: 상호명 가나다순 정렬 순서에 무관하게 기존 유효 주소 좌표를 재활용할 수 있도록 1패스 사전 워밍업
        address_stage_cache: dict[tuple[str, str], GeocodeResult] = {}
        for store in stores:
            addr_key = (store.sigungu, (store.address or "").strip())
            if not addr_key[1] or addr_key in address_stage_cache:
                continue
            key = self._cache_key(store)
            cached = self.cache.get(key)
            if (
                cached is not None
                and cached.latitude is not None
                and cached.longitude is not None
                and cached.stage in _ADDRESS_ONLY_STAGES
                and is_valid_coordinate(cached.latitude, cached.longitude, store.sigungu)
            ):
                address_stage_cache[addr_key] = cached
            elif (
                store.latitude is not None
                and store.longitude is not None
                and is_valid_coordinate(store.latitude, store.longitude, store.sigungu)
                and cached is not None
                and cached.stage in _ADDRESS_ONLY_STAGES
            ):
                address_stage_cache[addr_key] = GeocodeResult(
                    latitude=store.latitude,
                    longitude=store.longitude,
                    matched_query=cached.matched_query,
                    stage=cached.stage,
                )

        try:
            for store in stores:
                self._check_cancelled()
                key = self._cache_key(store)
                addr_key = (store.sigungu, (store.address or "").strip())

                # 0. 관리자가 영구 지정한 수동 좌표는 캐시·기존 번들·API보다 최우선 적용(자동 수집 덮어쓰기 방지)
                manual_pair = manual_map.get(store.id)
                if manual_pair is not None:
                    m_lat = round(float(manual_pair[0]), 6)
                    m_lng = round(float(manual_pair[1]), 6)
                    store.latitude = m_lat
                    store.longitude = m_lng
                    cache_hits += 1
                    succeeded += 1
                    store_results[store.id] = GeocodeResult(
                        latitude=m_lat,
                        longitude=m_lng,
                        matched_query="수동 지정",
                        stage="manual",
                    )
                    processed_count += 1
                    if progress_callback is not None and (processed_count % 50 == 0 or processed_count == total_stores):
                        progress_callback(processed_count, total_stores)
                    continue

                # 이미 유효한 좌표를 가진 레코드는 유지 (예: 전체 재동기화 시 기존 유효 좌표 재활용)
                if (
                    store.latitude is not None
                    and store.longitude is not None
                    and is_valid_coordinate(store.latitude, store.longitude, store.sigungu)
                ):
                    cache_hits += 1
                    succeeded += 1
                    cached_meta = self.cache.get(key)
                    # M-2: 캐시 엔트리가 실제 유효 좌표를 보유할 때만 stage/matched_query를 계승해 실패 메타 오매핑 차단
                    has_valid_cached_meta = (
                        cached_meta is not None
                        and cached_meta.latitude is not None
                        and cached_meta.longitude is not None
                    )
                    reused_res = GeocodeResult(
                        latitude=store.latitude,
                        longitude=store.longitude,
                        matched_query=cached_meta.matched_query if has_valid_cached_meta else None,
                        stage=(
                            cached_meta.stage
                            if has_valid_cached_meta and cached_meta.stage
                            else "reused"
                        ),
                    )
                    store_results[store.id] = reused_res
                    if addr_key[1] and reused_res.stage in _ADDRESS_ONLY_STAGES:
                        address_stage_cache.setdefault(addr_key, reused_res)
                    processed_count += 1
                    if progress_callback is not None and (processed_count % 50 == 0 or processed_count == total_stores):
                        progress_callback(processed_count, total_stores)
                    continue

                cached = self.cache.get(key)
                # 1. 유효 좌표 성공 캐시 또는 비위치 고정(online_url/empty_address) 캐시는 최우선 재활용
                if (
                    cached is not None
                    and (
                        (
                            cached.latitude is not None
                            and cached.longitude is not None
                            and is_valid_coordinate(cached.latitude, cached.longitude, store.sigungu)
                        )
                        or cached.stage in ("online_url", "empty_address")
                    )
                ):
                    cache_hits += 1
                    store.latitude = cached.latitude
                    store.longitude = cached.longitude
                    if cached.latitude is not None and cached.longitude is not None:
                        succeeded += 1
                        store_results[store.id] = cached
                        if addr_key[1] and cached.stage in _ADDRESS_ONLY_STAGES:
                            address_stage_cache.setdefault(addr_key, cached)
                    else:
                        fail_rec = self._build_failure_record(store, cached)
                        failed_records.append(fail_rec)
                        store_results[store.id] = GeocodeResult(
                            latitude=None,
                            longitude=None,
                            matched_query=cached.matched_query,
                            stage=cached.stage,
                            fail_reason_code=fail_rec.reason_code,
                            fail_reason_detail=fail_rec.reason_detail,
                            attempted_queries=fail_rec.attempted_queries,
                        )
                    processed_count += 1
                    if progress_callback is not None and (processed_count % 50 == 0 or processed_count == total_stores):
                        progress_callback(processed_count, total_stores)
                    continue

                # 2. 같은 배치 내 동일 주소의 주소 검색 성공 결과가 있으면 실패 캐시 쿨다운보다 우선 재활용해 즉시 복구
                addr_cached = address_stage_cache.get(addr_key) if addr_key[1] else None
                if addr_cached is not None and addr_cached.latitude is not None and addr_cached.longitude is not None:
                    cache_hits += 1
                    succeeded += 1
                    store.latitude = addr_cached.latitude
                    store.longitude = addr_cached.longitude
                    store_results[store.id] = addr_cached
                    self.cache.put(key, addr_cached)
                    processed_since_checkpoint += 1
                    if processed_since_checkpoint >= self.checkpoint_every:
                        self.cache.save()
                        processed_since_checkpoint = 0
                    processed_count += 1
                    if progress_callback is not None and (processed_count % 50 == 0 or processed_count == total_stores):
                        progress_callback(processed_count, total_stores)
                    continue

                # 3. 동일 건물 주소 캐시에도 없으면 실패 캐시 쿨다운 정책에 따라 실패 재사용 여부 결정
                if cached is not None and self._should_use_cached_entry(key, cached, store.sigungu):
                    cache_hits += 1
                    store.latitude = None
                    store.longitude = None
                    fail_rec = self._build_failure_record(store, cached)
                    failed_records.append(fail_rec)
                    store_results[store.id] = GeocodeResult(
                        latitude=None,
                        longitude=None,
                        matched_query=cached.matched_query,
                        stage=cached.stage,
                        fail_reason_code=fail_rec.reason_code,
                        fail_reason_detail=fail_rec.reason_detail,
                        attempted_queries=fail_rec.attempted_queries,
                    )
                    processed_count += 1
                    if progress_callback is not None and (processed_count % 50 == 0 or processed_count == total_stores):
                        progress_callback(processed_count, total_stores)
                    continue

                result, calls = self.geocode_store(store)
                total_api_calls += calls
                store.latitude = result.latitude
                store.longitude = result.longitude
                store_results[store.id] = result
                cache_written = False
                if result.stage not in ("transient_error", "noop"):
                    self.cache.put(key, result)
                    cache_written = True
                if (
                    addr_key[1]
                    and result.latitude is not None
                    and result.longitude is not None
                    and result.stage in _ADDRESS_ONLY_STAGES
                ):
                    address_stage_cache[addr_key] = result

                if result.stage == "transient_error":
                    consecutive_transient_errors += 1
                    total_transient_errors += 1
                    failed_records.append(self._build_failure_record(store, result))
                    if (
                        self.max_consecutive_transient_errors > 0
                        and consecutive_transient_errors >= self.max_consecutive_transient_errors
                    ):
                        logger.error(
                            "지오코딩 API 연속 일시 오류 %d회 도달로 회로 차단기(Circuit Breaker)를 작동합니다.",
                            consecutive_transient_errors,
                        )
                        raise GeocoderTransientError(
                            f"지오코딩 API 연속 일시 오류({consecutive_transient_errors}회)로 "
                            f"수집을 조기 중단합니다: {result.fail_reason_detail}"
                        )
                    if (
                        self.max_total_transient_errors > 0
                        and total_transient_errors >= self.max_total_transient_errors
                    ):
                        logger.error(
                            "지오코딩 API 누적 일시 오류 %d회 도달로 회로 차단기(Circuit Breaker)를 작동합니다.",
                            total_transient_errors,
                        )
                        raise GeocoderTransientError(
                            f"지오코딩 API 누적 일시 오류({total_transient_errors}회)로 "
                            f"수집을 조기 중단합니다: {result.fail_reason_detail}"
                        )
                else:
                    consecutive_transient_errors = 0
                    if result.latitude is not None and result.longitude is not None:
                        succeeded += 1
                    else:
                        failed_records.append(self._build_failure_record(store, result))

                if cache_written:
                    processed_since_checkpoint += 1
                    if processed_since_checkpoint >= self.checkpoint_every:
                        self.cache.save()
                        processed_since_checkpoint = 0
                        logger.info(
                            "지오코딩 체크포인트 저장 완료 (성공=%d, 실패=%d, API호출=%d)",
                            succeeded,
                            len(failed_records),
                            total_api_calls,
                        )
                processed_count += 1
                if progress_callback is not None and (processed_count % 50 == 0 or processed_count == total_stores):
                    progress_callback(processed_count, total_stores)
            completed_all = True
        finally:
            if completed_all and prune_stale:
                active_keys = {self._cache_key(s) for s in stores}
                self.cache.prune_stale(active_keys)
            # 중간에 인증/할당량/회로차단기 예외가 발생하더라도 지금까지 성공한 캐시는 반드시 저장
            self.cache.save()
            if hasattr(self.cache, "checkpoint_wal"):
                self.cache.checkpoint_wal()

        if self.failed_csv_path is not None:
            self._write_failed_csv(failed_records)

        return GeocodeStats(
            total=len(stores),
            cache_hits=cache_hits,
            api_calls=total_api_calls,
            succeeded=succeeded,
            failed=len(failed_records),
            failures=tuple(failed_records),
            store_results=store_results,
        )

    def _write_failed_csv(self, failed_records: list[GeocodeFailureRecord]) -> None:
        assert self.failed_csv_path is not None
        self.failed_csv_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.failed_csv_path.with_name(f"{self.failed_csv_path.name}.{os.getpid()}.tmp")
        with tmp_path.open("w", encoding="utf-8-sig", newline="") as fp:
            writer = csv.writer(fp)
            writer.writerow(
                [
                    "id",
                    "sourceSeqNo",
                    "sigungu",
                    "name",
                    "category",
                    "address",
                    "reasonCode",
                    "reasonDetail",
                    "attemptedQueries",
                ]
            )
            for rec in failed_records:
                writer.writerow(
                    [
                        _sanitize_csv_cell(rec.store_id),
                        rec.source_seq_no,
                        _sanitize_csv_cell(rec.sigungu),
                        _sanitize_csv_cell(rec.name),
                        _sanitize_csv_cell(rec.category),
                        _sanitize_csv_cell(rec.address),
                        _sanitize_csv_cell(rec.reason_code),
                        _sanitize_csv_cell(rec.reason_detail),
                        _sanitize_csv_cell(" | ".join(rec.attempted_queries)),
                    ]
                )
            fp.flush()
            try:
                os.fsync(fp.fileno())
            except OSError:
                pass
        os.replace(tmp_path, self.failed_csv_path)
