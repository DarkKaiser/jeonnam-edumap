"""전남광주통합특별시교육청(jge.go.kr) 공식 사용처 목록 수집기."""

from __future__ import annotations

import logging
import math
import re
import threading
import time
from dataclasses import dataclass
from typing import Optional

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

DEFAULT_JGE_URL = "https://www.jge.go.kr/jgeedualw/na/ntt/selectNttList.do"
DEFAULT_MI = "2401"
DEFAULT_BBS_ID = "1062"
DEFAULT_LIST_CO = 50
MAX_SAFETY_PAGES = 1000
MAX_CONSECUTIVE_EMPTY_NEW_PAGES = 3
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (compatible; JeonnamEduMapCollector/1.0; "
    "+https://github.com/DarkKaiser/jeonnam-edumap)"
)
_RETRYABLE_HTTP_STATUSES = frozenset({429, 500, 502, 503, 504})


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
_DEFAULT_COLUMN_MAP: dict[str, int] = {
    "seq": 0,
    "region": 1,
    "name": 2,
    "raw_category": 3,
    "address": 4,
}
_NAME_HEADER_KEYWORDS: tuple[str, ...] = ("상호", "가맹점", "업체", "매장")
_ADDRESS_HEADER_KEYWORDS: tuple[str, ...] = ("주소", "소재지")
_TOTAL_COUNT_RE = re.compile(r"(?:총|전체|검색결과)\s*[:：]?\s*([0-9,]+)\s*(?:건|개)")
_TOTAL_PAGES_RE = re.compile(r"([0-9,]+)\s*/\s*([0-9,]+)\s*(?:페이지|page)", re.I)
_BOARD_META_SELECTORS: tuple[str, ...] = (
    ".board_info",
    ".bbs_info",
    ".board_top",
    ".list_info",
    ".total",
    ".page_info",
    ".pagination",
    ".paging",
    ".paginate",
)


def _extract_board_meta(
    soup: BeautifulSoup,
    list_co: int,
) -> tuple[Optional[int], Optional[int], bool]:
    """게시판 메타·페이징 컨테이너를 우선 탐색해 (총 건수, 총 페이지, 명시적 페이지 표기 여부)를 추출한다."""
    total_count: Optional[int] = None
    total_pages: Optional[int] = None

    meta_texts: list[str] = []
    for selector in _BOARD_META_SELECTORS:
        for el in soup.select(selector):
            txt = el.get_text(" ", strip=True)
            if txt:
                meta_texts.append(txt)

    for txt in meta_texts:
        if total_count is None:
            m = _TOTAL_COUNT_RE.search(txt)
            if m:
                total_count = int(m.group(1).replace(",", ""))
        if total_pages is None:
            m = _TOTAL_PAGES_RE.search(txt)
            if m:
                total_pages = int(m.group(2).replace(",", ""))
        if total_count is not None and total_pages is not None:
            break

    if total_count is None or total_pages is None:
        full_text = soup.get_text(" ", strip=True)
        if total_count is None:
            m = _TOTAL_COUNT_RE.search(full_text)
            if m:
                total_count = int(m.group(1).replace(",", ""))
        if total_pages is None:
            m = _TOTAL_PAGES_RE.search(full_text)
            if m:
                total_pages = int(m.group(2).replace(",", ""))

    has_explicit_pages = total_pages is not None
    if total_pages is None and total_count is not None and list_co > 0:
        total_pages = max(1, math.ceil(total_count / list_co))

    return total_count, total_pages, has_explicit_pages


def _resolve_column_indices(table) -> dict[str, int]:
    """테이블 헤더(<th>)에서 컬럼 인덱스를 동적으로 매핑한다.

    헤더가 없는 단순 테이블은 기존 5컬럼 기본 순서를 사용하고,
    헤더가 존재하지만 필수 컬럼(상호명·주소)을 찾지 못하면 DomStructureError를 발생시킨다.
    """
    thead = table.find("thead")
    header_cells = thead.find_all("th") if thead else []
    if not header_cells:
        first_tr = table.find("tr")
        header_cells = first_tr.find_all("th") if first_tr else []
    if not header_cells:
        return dict(_DEFAULT_COLUMN_MAP)

    col_map: dict[str, int] = {}
    for idx, th in enumerate(header_cells):
        text = re.sub(r"\s+", "", th.get_text(" ", strip=True)).lower()
        if "seq" not in col_map and (text in ("번호", "순번", "no", "no.") or "번호" in text and "전화" not in text):
            col_map["seq"] = idx
        elif "region" not in col_map and any(k in text for k in ("지역", "시군", "시·군", "관할")):
            col_map["region"] = idx
        elif "name" not in col_map and any(k in text for k in _NAME_HEADER_KEYWORDS):
            col_map["name"] = idx
        elif "raw_category" not in col_map and any(k in text for k in ("업종", "분류")):
            col_map["raw_category"] = idx
        elif "address" not in col_map and any(k in text for k in _ADDRESS_HEADER_KEYWORDS):
            col_map["address"] = idx
        elif "phone" not in col_map and any(k in text for k in ("전화", "연락처")):
            col_map["phone"] = idx

    if "name" not in col_map or "address" not in col_map:
        raise DomStructureError(
            "jge.go.kr 사용처 테이블 헤더에서 필수 컬럼(상호명/주소)을 찾을 수 없습니다 (HTML DOM 구조 변경 의심)."
        )
    return col_map


class JgeFetchError(RuntimeError):
    """교육청 페이지 요청 실패."""


class DomStructureError(JgeFetchError):
    """교육청 페이지 HTML 테이블/구조 변경 감지 오류."""


@dataclass(frozen=True)
class RawStoreRecord:
    source_seq_no: int
    region: str
    name: str
    raw_category: str
    address: str
    official_category_label: Optional[str] = None
    phone: Optional[str] = None


@dataclass(frozen=True)
class CategoryOption:
    value: str
    label: str


@dataclass(frozen=True)
class ParsedPage:
    records: list[RawStoreRecord]
    total_count: Optional[int]
    total_pages: Optional[int]
    category_options: list[CategoryOption]


def parse_jge_list_html(
    html: str,
    list_co: int = DEFAULT_LIST_CO,
    official_category_label: Optional[str] = None,
    allow_empty: bool = False,
) -> ParsedPage:
    """jge.go.kr 사용처 목록 HTML에서 레코드, 총 건수/페이지, searchCate1 옵션을 파싱한다."""
    soup = BeautifulSoup(html, "html.parser")

    # 1. searchCate1 옵션 추출
    category_options: list[CategoryOption] = []
    select_el = soup.find("select", {"name": "searchCate1"}) or soup.find(
        "select", {"id": "searchCate1"}
    )
    if select_el:
        for opt in select_el.find_all("option"):
            val = (opt.get("value") or "").strip()
            label = opt.get_text(" ", strip=True)
            if (
                not val
                or val.lower() == "all"
                or "전체" in label
                or label in ("분류", "선택")
            ):
                continue
            category_options.append(CategoryOption(value=val, label=label))

    # 2. 총 건수 / 총 페이지 추출 (게시판 메타 컨테이너 우선, 없으면 전체 텍스트 폴백)
    total_count, total_pages, has_explicit_pages = _extract_board_meta(soup, list_co)

    # 3. 사용처 테이블 탐색 (_resolve_column_indices 와 동일한 키워드 집합으로 통일)
    target_table = None
    for table in soup.find_all("table"):
        headers = [th.get_text(" ", strip=True) for th in table.find_all("th")]
        header_joined = re.sub(r"\s+", "", " ".join(headers)).lower()
        if any(k in header_joined for k in _NAME_HEADER_KEYWORDS) and any(
            k in header_joined for k in _ADDRESS_HEADER_KEYWORDS
        ):
            target_table = table
            break

    if target_table is None:
        tables = soup.find_all("table")
        if len(tables) == 1:
            target_table = tables[0]
        else:
            raise DomStructureError(
                "jge.go.kr 사용처 테이블을 찾을 수 없습니다 (HTML DOM 구조 변경 의심)."
            )

    col_map = _resolve_column_indices(target_table)
    required_max_idx = max(
        idx for key, idx in col_map.items() if key != "phone"
    )
    seq_idx = col_map.get("seq")
    region_idx = col_map.get("region")
    name_idx = col_map["name"]
    raw_cat_idx = col_map.get("raw_category")
    address_idx = col_map["address"]
    phone_idx = col_map.get("phone")

    tbody = target_table.find("tbody") or target_table
    rows = tbody.find_all("tr")

    records: list[RawStoreRecord] = []
    empty_notice_found = False
    auto_seq = 0
    for row in rows:
        cells = row.find_all("td")
        if not cells:
            continue
        if len(cells) == 1:
            cell_text = cells[0].get_text(" ", strip=True)
            if any(
                k in cell_text
                for k in (
                    "데이터가 없",
                    "검색된 내용",
                    "등록된 게시물",
                    "결과가 없",
                    "조회된",
                    "내역이 없",
                    "자료가 없",
                )
            ):
                empty_notice_found = True
            continue
        if len(cells) <= required_max_idx:
            continue

        if seq_idx is not None:
            seq_text = cells[seq_idx].get_text(" ", strip=True).replace(",", "")
            if not seq_text.isdigit():
                continue
            seq_no = int(seq_text)
        else:
            auto_seq += 1
            seq_no = auto_seq

        region = cells[region_idx].get_text(" ", strip=True) if region_idx is not None else ""
        name = cells[name_idx].get_text(" ", strip=True)
        raw_category = (
            cells[raw_cat_idx].get_text(" ", strip=True) if raw_cat_idx is not None else ""
        )
        address = cells[address_idx].get_text(" ", strip=True)
        phone = (
            cells[phone_idx].get_text(" ", strip=True) or None
            if phone_idx is not None and phone_idx < len(cells)
            else None
        )

        if not name:
            continue

        records.append(
            RawStoreRecord(
                source_seq_no=seq_no,
                region=region,
                name=name,
                raw_category=raw_category,
                address=address,
                official_category_label=official_category_label,
                phone=phone,
            )
        )

    if not records and not empty_notice_found and total_count != 0 and not allow_empty:
        raise DomStructureError(
            "jge.go.kr 사용처 테이블에서 유효한 행을 파싱하지 못했습니다 (컬럼 구조 변경 의심)."
        )

    # 명시적 페이지 표기가 없고 서버가 listCo보다 적은 실제 페이지 크기로 응답한 경우 total_pages를 보정한다.
    if (
        not has_explicit_pages
        and total_count is not None
        and total_count > 0
        and records
        and len(records) < list_co
        and len(records) < total_count
    ):
        total_pages = max(1, math.ceil(total_count / len(records)))

    return ParsedPage(
        records=records,
        total_count=total_count,
        total_pages=total_pages,
        category_options=category_options,
    )


def _record_merge_key(rec: RawStoreRecord) -> str:
    """화면 표시 순번(source_seq_no) 충돌을 피하기 위한 정규화 기반 매장 고유 ID."""
    from pipeline.normalizer import compute_raw_record_id

    return compute_raw_record_id(rec)


class JgeFetcher:
    """전남광주통합특별시교육청 사용처 게시판 POST 수집기."""

    def __init__(
        self,
        url: str = DEFAULT_JGE_URL,
        mi: str = DEFAULT_MI,
        bbs_id: str = DEFAULT_BBS_ID,
        list_co: int = DEFAULT_LIST_CO,
        delay_seconds: float = 0.4,
        timeout_seconds: float = 20.0,
        max_retries: int = 3,
        session: Optional[requests.Session] = None,
        stop_event: Optional[threading.Event] = None,
    ) -> None:
        self.url = url
        self.mi = mi
        self.bbs_id = bbs_id
        self.list_co = list_co
        self.delay_seconds = max(0.0, delay_seconds)
        self.timeout_seconds = timeout_seconds
        self.max_retries = max(1, max_retries)
        self.session = session or requests.Session()
        self.stop_event = stop_event
        self.session.headers.setdefault("User-Agent", DEFAULT_USER_AGENT)
        self.session.headers.setdefault(
            "Referer", f"{self.url}?mi={self.mi}&bbsId={self.bbs_id}"
        )
        self.last_source_total_count: Optional[int] = None

    def _check_cancelled(self) -> None:
        if self.stop_event is not None and self.stop_event.is_set():
            raise InterruptedError("서버 종료 요청으로 jge.go.kr 수집이 중단되었습니다.")

    def _sleep_interruptible(self, seconds: float) -> None:
        if seconds <= 0:
            self._check_cancelled()
            return
        if self.stop_event is not None:
            if self.stop_event.wait(timeout=seconds):
                raise InterruptedError("서버 종료 요청으로 jge.go.kr 수집이 중단되었습니다.")
            return
        time.sleep(seconds)

    def close(self) -> None:
        self.session.close()

    def __enter__(self) -> "JgeFetcher":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def fetch_page(
        self,
        curr_page: int,
        search_cate1: str = "",
        official_category_label: Optional[str] = None,
        allow_empty: bool = False,
    ) -> ParsedPage:
        payload = {
            "mi": self.mi,
            "bbsId": self.bbs_id,
            "listCo": str(self.list_co),
            "currPage": str(curr_page),
            "searchCate1": search_cate1,
            "searchCate4": "",
            "searchType": "",
            "searchValue": "",
        }
        last_exc: Optional[Exception] = None
        for attempt in range(1, self.max_retries + 1):
            self._check_cancelled()
            try:
                response = self.session.post(
                    self.url,
                    data=payload,
                    timeout=self.timeout_seconds,
                )
                response.raise_for_status()
                if not response.encoding or response.encoding.lower() == "iso-8859-1":
                    content = getattr(response, "content", None)
                    if isinstance(content, (bytes, bytearray)):
                        try:
                            content.decode("utf-8")
                            response.encoding = "utf-8"
                        except UnicodeDecodeError:
                            response.encoding = response.apparent_encoding or "utf-8"
                    else:
                        response.encoding = response.apparent_encoding or "utf-8"
                return parse_jge_list_html(
                    response.text,
                    list_co=self.list_co,
                    official_category_label=official_category_label,
                    allow_empty=allow_empty,
                )
            except DomStructureError:
                raise
            except requests.HTTPError as exc:
                status_code = exc.response.status_code if exc.response is not None else 0
                if status_code and status_code not in _RETRYABLE_HTTP_STATUSES:
                    raise JgeFetchError(
                        f"jge.go.kr 영구 HTTP 오류 (status={status_code}, page={curr_page}, "
                        f"cate={search_cate1 or 'ALL'}): {exc}"
                    ) from exc
                last_exc = exc
                if attempt < self.max_retries:
                    default_backoff = min(10.0, 1.0 * (2 ** (attempt - 1)))
                    backoff = (
                        _parse_retry_after_seconds(exc.response, default_backoff)
                        if status_code == 429 and exc.response is not None
                        else default_backoff
                    )
                    logger.warning(
                        "jge.go.kr HTTP %d 응답 (시도 %d/%d, page=%d, cate=%s) — %.1f초 후 재시도",
                        status_code,
                        attempt,
                        self.max_retries,
                        curr_page,
                        search_cate1 or "ALL",
                        backoff,
                    )
                    self._sleep_interruptible(backoff)
            except requests.RequestException as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    backoff = min(10.0, 1.0 * (2 ** (attempt - 1)))
                    logger.warning(
                        "jge.go.kr 요청 실패 (시도 %d/%d, page=%d, cate=%s): %s — %.1f초 후 재시도",
                        attempt,
                        self.max_retries,
                        curr_page,
                        search_cate1 or "ALL",
                        exc,
                        backoff,
                    )
                    self._sleep_interruptible(backoff)

        raise JgeFetchError(
            f"jge.go.kr 페이지 수집 실패 (page={curr_page}, cate={search_cate1 or 'ALL'}): {last_exc}"
        ) from last_exc

    def _fetch_page_checked(
        self,
        *,
        curr_page: int,
        total_pages: Optional[int],
        search_cate1: str = "",
        official_category_label: Optional[str] = None,
    ) -> ParsedPage:
        """페이지를 수집하되, 알려진 중간 페이지(curr_page < total_pages)의 빈 응답은 재시도 후 오류로 차단한다."""
        is_known_middle_page = total_pages is not None and curr_page < total_pages
        for attempt in range(1, self.max_retries + 1):
            parsed = self.fetch_page(
                curr_page=curr_page,
                search_cate1=search_cate1,
                official_category_label=official_category_label,
                allow_empty=(curr_page > 1),
            )
            if parsed.records or not is_known_middle_page:
                return parsed
            if attempt < self.max_retries:
                backoff = min(10.0, 1.0 * (2 ** (attempt - 1)))
                logger.warning(
                    "jge.go.kr 중간 페이지 빈 응답 감지 (시도 %d/%d, page=%d/%d, cate=%s) — %.1f초 후 재시도",
                    attempt,
                    self.max_retries,
                    curr_page,
                    total_pages,
                    search_cate1 or "ALL",
                    backoff,
                )
                self._sleep_interruptible(backoff)
        raise JgeFetchError(
            f"jge.go.kr 중간 페이지에서 비정상 빈 응답이 반복되었습니다 "
            f"(page={curr_page}/{total_pages}, cate={search_cate1 or 'ALL'}). "
            f"불완전 수집을 방지하기 위해 중단합니다."
        )

    def fetch_all_pages(
        self,
        max_pages: Optional[int] = None,
    ) -> list[RawStoreRecord]:
        """전체 목록(searchCate1="")을 처음부터 끝 페이지까지 순회해 수집한다."""
        collected: list[RawStoreRecord] = []
        seen_keys: set[str] = set()
        prev_page_keys: set[str] = set()
        consecutive_no_new_pages = 0
        curr_page = 1
        total_pages: Optional[int] = None

        while True:
            self._check_cancelled()
            if max_pages is not None and curr_page > max_pages:
                break
            if curr_page > MAX_SAFETY_PAGES:
                if total_pages is not None and curr_page <= total_pages:
                    raise JgeFetchError(
                        f"jge.go.kr 전체 목록 안전 페이지 상한({MAX_SAFETY_PAGES}) 도달 "
                        f"(page={curr_page}/{total_pages}, cate=ALL). "
                        f"불완전 수집을 방지하기 위해 중단합니다."
                    )
                logger.warning(
                    "jge.go.kr 전체 목록 안전 페이지 상한(%d) 도달 — 무한 루프 방지를 위해 순회를 중단합니다.",
                    MAX_SAFETY_PAGES,
                )
                break

            parsed = self._fetch_page_checked(
                curr_page=curr_page,
                total_pages=total_pages,
            )
            if curr_page == 1 and parsed.total_count is not None:
                self.last_source_total_count = parsed.total_count
            if total_pages is None and parsed.total_pages:
                total_pages = parsed.total_pages

            if not parsed.records:
                break

            page_keys: set[str] = set()
            page_added = 0
            for rec in parsed.records:
                key = _record_merge_key(rec)
                page_keys.add(key)
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                collected.append(rec)
                page_added += 1

            if prev_page_keys and page_keys == prev_page_keys:
                if total_pages is not None and curr_page < total_pages:
                    raise JgeFetchError(
                        f"jge.go.kr 중간 페이지에서 동일 페이지 반복 응답이 감지되었습니다 "
                        f"(page={curr_page}/{total_pages}, cate=ALL). "
                        f"불완전 수집을 방지하기 위해 중단합니다."
                    )
                logger.warning(
                    "jge.go.kr 동일 페이지 반복 응답 감지 (page=%d, cate=ALL) — 무한 루프 방지를 위해 순회를 중단합니다.",
                    curr_page,
                )
                break
            prev_page_keys = page_keys

            if page_added == 0:
                consecutive_no_new_pages += 1
                if consecutive_no_new_pages >= MAX_CONSECUTIVE_EMPTY_NEW_PAGES:
                    if total_pages is not None and curr_page < total_pages:
                        raise JgeFetchError(
                            f"jge.go.kr 중간 페이지에서 연속 {consecutive_no_new_pages}페이지 신규 레코드 0건이 감지되었습니다 "
                            f"(page={curr_page}/{total_pages}, cate=ALL). "
                            f"불완전 수집을 방지하기 위해 중단합니다."
                        )
                    logger.warning(
                        "jge.go.kr 연속 %d페이지 신규 레코드 0건 (page=%d, cate=ALL) — 순회를 중단합니다.",
                        consecutive_no_new_pages,
                        curr_page,
                    )
                    break
            else:
                consecutive_no_new_pages = 0

            if total_pages is not None:
                if curr_page >= total_pages:
                    break
            elif len(parsed.records) < self.list_co:
                break

            curr_page += 1
            if self.delay_seconds > 0:
                self._sleep_interruptible(self.delay_seconds)

        return collected

    def fetch_full_with_categories(
        self,
        max_pages_per_category: Optional[int] = None,
    ) -> list[RawStoreRecord]:
        """초기 페이지에서 공식 12개 searchCate1 옵션을 추출해 충돌 없이 분류별로 정확 수집한다.

        jge.go.kr의 번호 컬럼은 각 분류 검색 결과마다 1..N으로 다시 매겨지는 화면 순번이므로
        source_seq_no가 아닌 정규화 기반 매장 고유 ID로 병합한다.
        """
        first_all = self.fetch_page(curr_page=1, allow_empty=False)
        self.last_source_total_count = first_all.total_count
        options = first_all.category_options

        if not options:
            logger.warning("searchCate1 옵션을 찾지 못해 전체 목록 모드로 수집합니다.")
            return self.fetch_all_pages(max_pages=max_pages_per_category)

        records_by_key: dict[str, RawStoreRecord] = {}
        category_raw_total = 0
        all_categories_have_total = True
        raw_collected_total = 0
        for opt in options:
            if self.delay_seconds > 0:
                self._sleep_interruptible(self.delay_seconds)
            logger.info("공식 카테고리 수집 시작: %s (code=%s)", opt.label, opt.value)
            curr_page = 1
            total_pages: Optional[int] = None
            cat_count = 0
            cat_seen_keys: set[str] = set()
            prev_page_keys: set[str] = set()
            consecutive_no_new_pages = 0
            while True:
                self._check_cancelled()
                if max_pages_per_category is not None and curr_page > max_pages_per_category:
                    break
                if curr_page > MAX_SAFETY_PAGES:
                    if total_pages is not None and curr_page <= total_pages:
                        raise JgeFetchError(
                            f"jge.go.kr 안전 페이지 상한({MAX_SAFETY_PAGES}) 도달 "
                            f"(page={curr_page}/{total_pages}, cate={opt.value}). "
                            f"불완전 수집을 방지하기 위해 중단합니다."
                        )
                    logger.warning(
                        "jge.go.kr 안전 페이지 상한(%d) 도달 (cate=%s) — 무한 루프 방지를 위해 순회를 중단합니다.",
                        MAX_SAFETY_PAGES,
                        opt.value,
                    )
                    break
                parsed = self._fetch_page_checked(
                    curr_page=curr_page,
                    total_pages=total_pages,
                    search_cate1=opt.value,
                    official_category_label=opt.label,
                )
                if curr_page == 1:
                    if parsed.total_count is not None:
                        category_raw_total += parsed.total_count
                    else:
                        all_categories_have_total = False
                if total_pages is None and parsed.total_pages:
                    total_pages = parsed.total_pages
                if not parsed.records:
                    break
                raw_collected_total += len(parsed.records)
                page_keys: set[str] = set()
                page_new_in_cat = 0
                for rec in parsed.records:
                    key = _record_merge_key(rec)
                    page_keys.add(key)
                    if key not in cat_seen_keys:
                        cat_seen_keys.add(key)
                        page_new_in_cat += 1
                    if key not in records_by_key:
                        records_by_key[key] = rec
                        cat_count += 1
                if prev_page_keys and page_keys == prev_page_keys:
                    if total_pages is not None and curr_page < total_pages:
                        raise JgeFetchError(
                            f"jge.go.kr 중간 페이지에서 동일 페이지 반복 응답이 감지되었습니다 "
                            f"(page={curr_page}/{total_pages}, cate={opt.value}). "
                            f"불완전 수집을 방지하기 위해 중단합니다."
                        )
                    logger.warning(
                        "jge.go.kr 동일 페이지 반복 응답 감지 (page=%d, cate=%s) — 무한 루프 방지를 위해 순회를 중단합니다.",
                        curr_page,
                        opt.value,
                    )
                    break
                prev_page_keys = page_keys
                if page_new_in_cat == 0:
                    consecutive_no_new_pages += 1
                    if consecutive_no_new_pages >= MAX_CONSECUTIVE_EMPTY_NEW_PAGES:
                        if total_pages is not None and curr_page < total_pages:
                            raise JgeFetchError(
                                f"jge.go.kr 중간 페이지에서 연속 {consecutive_no_new_pages}페이지 신규 레코드 0건이 감지되었습니다 "
                                f"(page={curr_page}/{total_pages}, cate={opt.value}). "
                                f"불완전 수집을 방지하기 위해 중단합니다."
                            )
                        logger.warning(
                            "jge.go.kr 연속 %d페이지 신규 레코드 0건 (page=%d, cate=%s) — 순회를 중단합니다.",
                            consecutive_no_new_pages,
                            curr_page,
                            opt.value,
                        )
                        break
                else:
                    consecutive_no_new_pages = 0
                if total_pages is not None:
                    if curr_page >= total_pages:
                        break
                elif len(parsed.records) < self.list_co:
                    break
                curr_page += 1
                if self.delay_seconds > 0:
                    self._sleep_interruptible(self.delay_seconds)
            logger.info("공식 카테고리 수집 완료: %s (+%d건, 누적=%d건)", opt.label, cat_count, len(records_by_key))

        # 만약 전체 수집 건수 대비 누락(미분류 등)이 있다면 전체 목록에서 누락분 보완
        # 단, 원본 게시판 내 중복 행이 정규화 병합되어 고유 매장 수만 줄어든 경우에는 불필요한 전체 재크롤링을 생략한다.
        if max_pages_per_category is None and first_all.total_count:
            if len(records_by_key) < first_all.total_count:
                categories_cover_total = (
                    all_categories_have_total
                    and category_raw_total >= first_all.total_count
                    and raw_collected_total >= first_all.total_count
                )
                if categories_cover_total:
                    logger.debug(
                        "분류별 고유 수집(%d건) < 전체(%d건)이지만 원본 행 합계(%d건, 카테고리합=%d건)가 전체를 충족해 중복 제거로 판단하고 보완 수집을 생략합니다.",
                        len(records_by_key),
                        first_all.total_count,
                        raw_collected_total,
                        category_raw_total,
                    )
                else:
                    logger.info(
                        "분류별 수집(%d건) < 전체(%d건): 전체 목록으로 미분류 누락분 보완",
                        len(records_by_key),
                        first_all.total_count,
                    )
                    all_records = self.fetch_all_pages()
                    added_missing = 0
                    for rec in all_records:
                        key = _record_merge_key(rec)
                        if key not in records_by_key:
                            records_by_key[key] = rec
                            added_missing += 1
                    logger.info("미분류 누락분 보완 완료 (+%d건, 최종=%d건)", added_missing, len(records_by_key))

        return sorted(
            records_by_key.values(),
            key=lambda r: (r.region, r.name, r.address),
        )
