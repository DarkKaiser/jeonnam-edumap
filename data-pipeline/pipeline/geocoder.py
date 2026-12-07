"""카카오 로컬 API(기본) 및 네이버 Geocoding 기반 3단계 폴백 지오코더."""

from __future__ import annotations

import csv
import inspect
import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import requests

from pipeline.normalizer import OFFICIAL_METRO_PREFIX, NormalizedStore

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
    r"|(?<!\d)\d+(?:,\d+)*호(?:실)?(?=$|[\s,.)/])"
    r"|(?<!\d)\d+동\s*\d+호(?:실)?(?=$|[\s,.)/])"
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
_EUPMYEONDONG_TOKEN_RE = re.compile(r"(?:^|[\s(])([가-힣0-9]{1,8}(?:읍|면|동|리))(?=$|[\s),])")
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
# 지번 주소 핵심 추출 (예: '순천시 덕월동 15-25', '함평군 함평읍 수호리 130-2')
_LOT_CORE_RE = re.compile(
    r"([가-힣0-9]+(?:시|군)(?:\s+[가-힣0-9]+(?:읍|면))?\s+[가-힣0-9]+(?:동|리|가)\s+(?:산\s*)?\d+(?:-\d+)?)"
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


def _apply_known_address_typos(text: str) -> str:
    fixed = text
    for wrong, right in _KNOWN_ADDRESS_TYPOS:
        if wrong in fixed:
            fixed = fixed.replace(wrong, right)
    return fixed


def extract_building_keyword(address: str, sigungu: str = "") -> Optional[str]:
    """도로명/지번 검색 실패 시 주소에서 '시군 + (읍면동) + 아파트/건물명' 키워드를 추출한다."""
    cleaned = re.sub(r"\s+", " ", (address or "").strip())
    if not cleaned:
        return None
    stripped = _PAREN_RE.sub(" ", cleaned)
    if stripped.startswith(OFFICIAL_METRO_PREFIX):
        stripped = stripped[len(OFFICIAL_METRO_PREFIX) :].strip()
    stripped = _apply_known_address_typos(stripped)

    bldg_match = _BUILDING_NAME_RE.search(stripped)
    if not bldg_match:
        return None
    bldg_name = re.sub(r"\s+", " ", bldg_match.group(1).strip())

    # 건물명 앞부분이 '시군 읍면동' 바로 뒤면 읍면동까지 포함, 도로명이 끼어 있으면 '시군'만 접두
    prefix_text = stripped[: bldg_match.start()].strip()
    area_match = _SIGUNGU_EUPMYEONDONG_RE.match(prefix_text)
    if area_match and area_match.end() == len(prefix_text):
        area = area_match.group(1)
    elif area_match:
        area = area_match.group(1).split(" ", 1)[0]
    elif sigungu and sigungu != "전남 외":
        area = sigungu
    else:
        area = ""
    return re.sub(r"\s+", " ", f"{area} {bldg_name}".strip())


def clean_store_name_for_keyword(name: str) -> str:
    """키워드 검색 성공률을 높이기 위해 괄호 부가설명·법인 접두사·쉼표 뒤 부가 상호를 제거한다."""
    cleaned = _PAREN_RE.sub(" ", (name or "").strip())
    cleaned = cleaned.split(",", 1)[0].strip()
    cleaned = _CORP_PREFIX_RE.sub("", cleaned).strip()
    return re.sub(r"\s+", " ", cleaned)


def extract_eupmyeondong(address: str, sigungu: str = "") -> Optional[str]:
    """주소에서 대표 읍·면·동·리 토큰을 추출한다(숫자 아파트 동 '101동' 등은 제외)."""
    cleaned = re.sub(r"\s+", " ", (address or "").strip())
    if not cleaned:
        return None
    body = cleaned
    if body.startswith(OFFICIAL_METRO_PREFIX):
        body = body[len(OFFICIAL_METRO_PREFIX) :].strip()
    body = _apply_known_address_typos(body)
    if sigungu and sigungu != "전남 외" and body.startswith(sigungu):
        body = body[len(sigungu) :].strip()
    for match in _EUPMYEONDONG_TOKEN_RE.finditer(body):
        token = match.group(1)
        # '101동', '가동', '나동', '본동' 같은 아파트/건물 동 표기는 제외
        if re.match(r"^(?:\d+|[가-하]|본|신|구|별|상가)동$", token):
            continue
        return token
    return None


def _is_too_generic_store_name(name: str) -> bool:
    """단독 키워드 매칭 시 동일 시·군 내 엉뚱한 매장으로 오매핑될 위험이 큰 상호인지 판별한다."""
    compact = re.sub(r"\s+", "", clean_store_name_for_keyword(name))
    if len(compact) <= 2:
        return True
    return compact in _GENERIC_STORE_NAMES


def build_fallback_address_queries(address: str, sigungu: str) -> list[tuple[str, str]]:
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

    # 2차: 구 '전라남도' 접두사 변환 (지오코딩 API 통합특별시 반영 과도기 대응)
    if cleaned.startswith(OFFICIAL_METRO_PREFIX):
        legacy = cleaned.replace(OFFICIAL_METRO_PREFIX, "전라남도", 1)
        _add("stage2_legacy_prefix", legacy)

    # 3차: 괄호·쉼표 뒤 복수지번·통반(15/1)·층/호수 꼬리표 제거 + 실측 오타 보정된 핵심 도로명/지번 주소
    stripped = _PAREN_RE.sub(" ", cleaned)
    stripped = stripped.split(",", 1)[0]
    stripped = _TONG_BAN_RE.sub("", stripped)
    stripped = _FLOOR_UNIT_RE.sub("", stripped).strip()
    if stripped.startswith(OFFICIAL_METRO_PREFIX):
        stripped_no_metro = stripped[len(OFFICIAL_METRO_PREFIX) :].strip()
    else:
        stripped_no_metro = stripped
    stripped_no_metro = _apply_known_address_typos(stripped_no_metro)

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
            area_prefix = area_match.group(1) if area_match else (sigungu if sigungu != "전남 외" else "")
            if area_prefix:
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
    ) -> None:
        if not rest_api_key.strip():
            raise GeocoderAuthError("KAKAO_REST_API_KEY가 설정되지 않았습니다.")
        self.rest_api_key = rest_api_key.strip()
        self.timeout_seconds = timeout_seconds
        self.session = session or requests.Session()
        self.max_retries = max(0, int(max_retries))
        self.retry_backoff_seconds = max(0.0, float(retry_backoff_seconds))

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"KakaoAK {self.rest_api_key}"}

    @staticmethod
    def _doc_matches_sigungu(doc: dict, expected_sigungu: Optional[str]) -> bool:
        if not expected_sigungu or expected_sigungu == "전남 외":
            return True
        short_name = expected_sigungu[:-1] if len(expected_sigungu) >= 2 else expected_sigungu

        # 1순위: 카카오 address.json 응답의 구조화 시·군 필드(region_2depth_name) 검증
        structured_regions: list[str] = []
        for nested_key in ("road_address", "address"):
            nested = doc.get(nested_key)
            if isinstance(nested, dict):
                r2 = str(nested.get("region_2depth_name") or "").strip()
                if r2:
                    structured_regions.append(r2)
        if structured_regions:
            return any(
                r2 == expected_sigungu
                or r2 == short_name
                or expected_sigungu in r2.split()
                for r2 in structured_regions
            )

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
        return expected_sigungu in addr_text or (
            f"전남 {short_name}" in addr_text
            or f"전라남도 {short_name}" in addr_text
            or f"{OFFICIAL_METRO_PREFIX} {short_name}" in addr_text
        )

    def _request(
        self,
        url: str,
        query: str,
        *,
        size: int = 1,
        expected_sigungu: Optional[str] = None,
        preferred_eupmyeondong: Optional[str] = None,
        strict_eupmyeondong: bool = False,
    ) -> Optional[tuple[float, float]]:
        resp = None
        last_transient: Optional[str] = None
        for attempt in range(self.max_retries + 1):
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
                        time.sleep(self.retry_backoff_seconds * (2**attempt))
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
                        time.sleep(wait_sec)
                    continue
                raise GeocoderQuotaError("카카오 로컬 API 호출 한도를 초과했습니다 (HTTP 429).")
            if resp.status_code >= 500:
                last_transient = f"카카오 API 서버 오류 (HTTP {resp.status_code})"
                if attempt < self.max_retries:
                    if self.retry_backoff_seconds > 0:
                        time.sleep(self.retry_backoff_seconds * (2**attempt))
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
            if expected_sigungu and not self._doc_matches_sigungu(doc, expected_sigungu):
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
                if preferred_eupmyeondong in addr_text:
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
    ) -> Optional[tuple[float, float]]:
        size = 5 if expected_sigungu and expected_sigungu != "전남 외" else 1
        return self._request(
            self.ADDRESS_URL,
            query,
            size=size,
            expected_sigungu=expected_sigungu,
        )

    def geocode_keyword(
        self,
        keyword: str,
        expected_sigungu: Optional[str] = None,
        preferred_eupmyeondong: Optional[str] = None,
        strict_eupmyeondong: bool = False,
    ) -> Optional[tuple[float, float]]:
        size = 5 if (expected_sigungu and expected_sigungu != "전남 외") or preferred_eupmyeondong else 1
        return self._request(
            self.KEYWORD_URL,
            keyword,
            size=size,
            expected_sigungu=expected_sigungu,
            preferred_eupmyeondong=preferred_eupmyeondong,
            strict_eupmyeondong=strict_eupmyeondong,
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
    ) -> None:
        if not client_id.strip() or not client_secret.strip():
            raise GeocoderAuthError("NAVER_NCP_CLIENT_ID / SECRET이 설정되지 않았습니다.")
        self.client_id = client_id.strip()
        self.client_secret = client_secret.strip()
        self.timeout_seconds = timeout_seconds
        self.session = session or requests.Session()
        self.max_retries = max(0, int(max_retries))
        self.retry_backoff_seconds = max(0.0, float(retry_backoff_seconds))

    @staticmethod
    def _addr_matches_sigungu(addr: dict, expected_sigungu: Optional[str]) -> bool:
        if not expected_sigungu or expected_sigungu == "전남 외":
            return True
        short_name = expected_sigungu[:-1] if len(expected_sigungu) >= 2 else expected_sigungu

        # 1순위: addressElements 내 SIGUGUN 구조화 필드 검증
        elements = addr.get("addressElements")
        if isinstance(elements, list):
            sigungu_names: list[str] = []
            for elem in elements:
                if not isinstance(elem, dict):
                    continue
                types = elem.get("types")
                if isinstance(types, list) and "SIGUGUN" in types:
                    for key in ("longName", "shortName"):
                        val = str(elem.get(key) or "").strip()
                        if val:
                            sigungu_names.append(val)
            if sigungu_names:
                return any(
                    v == expected_sigungu or v == short_name or expected_sigungu in v.split()
                    for v in sigungu_names
                )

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
        return expected_sigungu in addr_text or (
            f"전남 {short_name}" in addr_text
            or f"전라남도 {short_name}" in addr_text
            or f"{OFFICIAL_METRO_PREFIX} {short_name}" in addr_text
        )

    def geocode_address(
        self,
        query: str,
        expected_sigungu: Optional[str] = None,
    ) -> Optional[tuple[float, float]]:
        resp = None
        for attempt in range(self.max_retries + 1):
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
                        time.sleep(self.retry_backoff_seconds * (2**attempt))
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
                        time.sleep(wait_sec)
                    continue
                raise GeocoderQuotaError("네이버 Geocoding API 호출 한도 초과 (HTTP 429)")
            if resp.status_code >= 500:
                if attempt < self.max_retries:
                    if self.retry_backoff_seconds > 0:
                        time.sleep(self.retry_backoff_seconds * (2**attempt))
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
            if expected_sigungu and not self._addr_matches_sigungu(addr, expected_sigungu):
                continue
            try:
                return float(addr["y"]), float(addr["x"])
            except (KeyError, TypeError, ValueError):
                continue
        return None


class GeocodeCache:
    """영속 지오코딩 캐시 (컴팩트 JSON 저장, 원자적 체크포인트, 장기 미사용 키 GC 지원)."""

    def __init__(self, path: Path, *, gc_max_age_days: int = 180) -> None:
        self.path = path
        self.gc_max_age_days = max(0, int(gc_max_age_days))
        self._data: dict[str, dict] = {}
        self._dirty = False
        self.load()

    def load(self) -> None:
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
        if stale_keys:
            self._dirty = True
            logger.info("지오코딩 캐시 오래된 비활성 키 %d건을 정리했습니다.", len(stale_keys))
        return len(stale_keys)

    def save(self) -> None:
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
    ) -> None:
        self.client = client
        self.cache = cache
        self.failed_csv_path = failed_csv_path
        self.checkpoint_every = max(1, checkpoint_every)
        self.request_delay_seconds = max(0.0, request_delay_seconds)
        self.retry_failed_cache = retry_failed_cache
        self.failed_cache_retry_days = max(0, int(failed_cache_retry_days))
        self.max_consecutive_transient_errors = max(0, int(max_consecutive_transient_errors))
        try:
            addr_sig = inspect.signature(client.geocode_address)
            self._address_accepts_sigungu = "expected_sigungu" in addr_sig.parameters
        except (TypeError, ValueError):
            self._address_accepts_sigungu = False
        try:
            sig = inspect.signature(client.geocode_keyword)
            self._keyword_accepts_sigungu = "expected_sigungu" in sig.parameters
            self._keyword_accepts_emd = "preferred_eupmyeondong" in sig.parameters
            self._keyword_accepts_strict_emd = "strict_eupmyeondong" in sig.parameters
        except (TypeError, ValueError):
            self._keyword_accepts_sigungu = False
            self._keyword_accepts_emd = False
            self._keyword_accepts_strict_emd = False
        self._supports_keyword = bool(
            getattr(client, "supports_keyword_search", False)
        ) or (type(client).geocode_keyword is not BaseGeocoderClient.geocode_keyword)

    def _should_use_cached_entry(self, key: str, cached: GeocodeResult, sigungu: str) -> bool:
        """캐시 엔트리를 재사용할지 여부를 판별한다(성공 좌표 재검증 + 실패 캐시 쿨다운 지원)."""
        if cached.latitude is not None and cached.longitude is not None:
            return is_valid_coordinate(cached.latitude, cached.longitude, sigungu)
        if cached.stage == "online_url":
            return True
        if not self.retry_failed_cache:
            return True
        if self.failed_cache_retry_days > 0:
            updated_at = self.cache.get_updated_at(key)
            if updated_at is not None:
                age = datetime.now(_KST) - updated_at.astimezone(_KST)
                if age < timedelta(days=self.failed_cache_retry_days):
                    return True
        return False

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

        # 1~3단계 주소 검색
        for stage, query in build_fallback_address_queries(store.address, store.sigungu):
            attempted_queries.append(f"{stage}:{query}")
            api_calls += 1
            try:
                if self._address_accepts_sigungu:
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
                time.sleep(self.request_delay_seconds)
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
        if self._supports_keyword:
            keyword_candidates: list[tuple[str, str]] = []
            seen_keywords: set[str] = set()
            expected_emd = extract_eupmyeondong(store.address, store.sigungu)
            generic_name = _is_too_generic_store_name(store.name)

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
                base_keyword = (
                    f"{store.sigungu} {store.name}"
                    if store.sigungu != "전남 외"
                    else store.name
                )
                _add_kw("stage3_keyword", base_keyword)

                cleaned_name = clean_store_name_for_keyword(store.name)
                if cleaned_name and cleaned_name != store.name.strip() and not _is_too_generic_store_name(cleaned_name):
                    clean_kw = (
                        f"{store.sigungu} {cleaned_name}"
                        if store.sigungu != "전남 외"
                        else cleaned_name
                    )
                    _add_kw("stage3_clean_keyword", clean_kw)

            _add_kw(
                "stage3_building_keyword",
                extract_building_keyword(store.address, store.sigungu),
            )

            for kw_stage, kw in keyword_candidates:
                attempted_queries.append(f"{kw_stage}:{kw}")
                api_calls += 1
                strict_emd = bool(
                    generic_name
                    and expected_emd
                    and kw_stage in ("stage3_emd_keyword", "stage3_emd_clean_keyword")
                )
                try:
                    if (
                        self._keyword_accepts_sigungu
                        and self._keyword_accepts_emd
                        and self._keyword_accepts_strict_emd
                    ):
                        coords = self.client.geocode_keyword(
                            kw,
                            expected_sigungu=store.sigungu,
                            preferred_eupmyeondong=expected_emd,
                            strict_eupmyeondong=strict_emd,
                        )
                    elif self._keyword_accepts_sigungu and self._keyword_accepts_emd:
                        coords = self.client.geocode_keyword(
                            kw,
                            expected_sigungu=store.sigungu,
                            preferred_eupmyeondong=expected_emd,
                        )
                    elif self._keyword_accepts_sigungu:
                        coords = self.client.geocode_keyword(kw, expected_sigungu=store.sigungu)
                    else:
                        coords = self.client.geocode_keyword(kw)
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
                    time.sleep(self.request_delay_seconds)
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

    def geocode_all(self, stores: list[NormalizedStore]) -> GeocodeStats:
        """전체 가맹점 목록을 지오코딩하고 100건마다 캐시를 원자적으로 저장한다."""
        cache_hits = 0
        total_api_calls = 0
        succeeded = 0
        failed_records: list[GeocodeFailureRecord] = []
        store_results: dict[str, GeocodeResult] = {}
        processed_since_checkpoint = 0
        consecutive_transient_errors = 0
        completed_all = False
        # 동일 주소(같은 건물·상가) 다수 매장의 중복 주소 API 호출을 줄이기 위한 세션 내 주소 캐시
        address_stage_cache: dict[tuple[str, str], GeocodeResult] = {}

        try:
            for store in stores:
                key = self._cache_key(store)
                addr_key = (store.sigungu, (store.address or "").strip())
                # 이미 유효한 좌표를 가진 레코드는 유지 (예: 전체 재동기화 시 기존 유효 좌표 재활용)
                if (
                    store.latitude is not None
                    and store.longitude is not None
                    and is_valid_coordinate(store.latitude, store.longitude, store.sigungu)
                ):
                    cache_hits += 1
                    succeeded += 1
                    cached_meta = self.cache.get(key)
                    reused_res = GeocodeResult(
                        latitude=store.latitude,
                        longitude=store.longitude,
                        matched_query=cached_meta.matched_query if cached_meta else None,
                        stage=(
                            cached_meta.stage
                            if cached_meta and cached_meta.stage
                            else "reused"
                        ),
                    )
                    store_results[store.id] = reused_res
                    if addr_key[1] and reused_res.stage in _ADDRESS_ONLY_STAGES:
                        address_stage_cache.setdefault(addr_key, reused_res)
                    continue

                cached = self.cache.get(key)
                if cached is not None and self._should_use_cached_entry(key, cached, store.sigungu):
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
                    continue

                # 같은 배치 내 동일 주소의 주소 검색 성공 결과가 있으면 API 재호출 없이 즉시 재활용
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
            completed_all = True
        finally:
            if completed_all:
                active_keys = {self._cache_key(s) for s in stores}
                self.cache.prune_stale(active_keys)
            # 중간에 인증/할당량/회로차단기 예외가 발생하더라도 지금까지 성공한 캐시는 반드시 저장
            self.cache.save()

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
