"""전남광주통합특별시교육청(jge.go.kr) 공식 사용처 목록 수집기."""

from __future__ import annotations

import logging
import math
import re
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
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (compatible; JeonnamEduMapCollector/1.0; "
    "+https://github.com/DarkKaiser/jeonnam-edumap)"
)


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

    # 2. 총 건수 / 총 페이지 추출
    full_text = soup.get_text(" ", strip=True)
    total_count: Optional[int] = None
    count_match = re.search(
        r"(?:총|전체|검색결과)\s*[:：]?\s*([0-9,]+)\s*(?:건|개)", full_text
    )
    if count_match:
        total_count = int(count_match.group(1).replace(",", ""))

    total_pages: Optional[int] = None
    page_match = re.search(r"([0-9,]+)\s*/\s*([0-9,]+)\s*(?:페이지|page)", full_text, re.I)
    if page_match:
        total_pages = int(page_match.group(2).replace(",", ""))
    elif total_count is not None and list_co > 0:
        total_pages = max(1, math.ceil(total_count / list_co))

    # 3. 5컬럼 사용처 테이블 탐색 (번호 / 지역 / 상호명 / 업종 / 주소)
    target_table = None
    for table in soup.find_all("table"):
        headers = [th.get_text(" ", strip=True) for th in table.find_all("th")]
        header_joined = " ".join(headers)
        if "상호" in header_joined and "주소" in header_joined:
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

    tbody = target_table.find("tbody") or target_table
    rows = tbody.find_all("tr")

    records: list[RawStoreRecord] = []
    empty_notice_found = False
    for row in rows:
        cells = row.find_all("td")
        if not cells:
            continue
        if len(cells) == 1:
            cell_text = cells[0].get_text(" ", strip=True)
            if any(k in cell_text for k in ("데이터가 없", "검색된 내용", "등록된 게시물", "결과가 없")):
                empty_notice_found = True
            continue
        if len(cells) < 5:
            continue

        seq_text = cells[0].get_text(" ", strip=True).replace(",", "")
        if not seq_text.isdigit():
            continue

        region = cells[1].get_text(" ", strip=True)
        name = cells[2].get_text(" ", strip=True)
        raw_category = cells[3].get_text(" ", strip=True)
        address = cells[4].get_text(" ", strip=True)

        if not name:
            continue

        records.append(
            RawStoreRecord(
                source_seq_no=int(seq_text),
                region=region,
                name=name,
                raw_category=raw_category,
                address=address,
                official_category_label=official_category_label,
            )
        )

    if not records and not empty_notice_found and not allow_empty:
        raise DomStructureError(
            "jge.go.kr 사용처 테이블에서 유효한 행을 파싱하지 못했습니다 (컬럼 구조 변경 의심)."
        )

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
    ) -> None:
        self.url = url
        self.mi = mi
        self.bbs_id = bbs_id
        self.list_co = list_co
        self.delay_seconds = max(0.0, delay_seconds)
        self.timeout_seconds = timeout_seconds
        self.max_retries = max(1, max_retries)
        self.session = session or requests.Session()
        self.session.headers.setdefault("User-Agent", DEFAULT_USER_AGENT)
        self.session.headers.setdefault(
            "Referer", f"{self.url}?mi={self.mi}&bbsId={self.bbs_id}"
        )
        self.last_source_total_count: Optional[int] = None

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
            try:
                response = self.session.post(
                    self.url,
                    data=payload,
                    timeout=self.timeout_seconds,
                )
                response.raise_for_status()
                if not response.encoding or response.encoding.lower() == "iso-8859-1":
                    response.encoding = response.apparent_encoding or "utf-8"
                return parse_jge_list_html(
                    response.text,
                    list_co=self.list_co,
                    official_category_label=official_category_label,
                    allow_empty=allow_empty,
                )
            except DomStructureError:
                raise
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
                    time.sleep(backoff)

        raise JgeFetchError(
            f"jge.go.kr 페이지 수집 실패 (page={curr_page}, cate={search_cate1 or 'ALL'}): {last_exc}"
        ) from last_exc

    def fetch_incremental(
        self,
        since_seq_no: int = 0,
        max_pages: Optional[int] = None,
        existing_keys: Optional[set[str]] = None,
        consecutive_known_stop: int = 10,
    ) -> list[RawStoreRecord]:
        """최신순(전체 목록)으로 순회하며 신규 레코드만 수집한다.

        jge.go.kr의 번호 컬럼은 화면 표시 순번이므로 existing_keys가 제공되면
        이미 수집된 매장을 연속으로 만날 때 안전하게 중단한다.
        """
        collected: list[RawStoreRecord] = []
        seen_keys: set[str] = set()
        curr_page = 1
        total_pages: Optional[int] = None
        consecutive_known = 0
        use_key_stop = bool(existing_keys)

        while True:
            if max_pages is not None and curr_page > max_pages:
                break

            parsed = self.fetch_page(
                curr_page=curr_page,
                allow_empty=(curr_page > 1),
            )
            if curr_page == 1 and parsed.total_count is not None:
                self.last_source_total_count = parsed.total_count
            if total_pages is None and parsed.total_pages:
                total_pages = parsed.total_pages

            if not parsed.records:
                break

            stop_reached = False
            for rec in parsed.records:
                if use_key_stop and existing_keys is not None:
                    key = _record_merge_key(rec)
                    if key in existing_keys:
                        consecutive_known += 1
                        if consecutive_known >= consecutive_known_stop:
                            stop_reached = True
                            break
                        continue
                    consecutive_known = 0
                    if key in seen_keys:
                        continue
                    seen_keys.add(key)
                elif since_seq_no > 0 and rec.source_seq_no <= since_seq_no:
                    stop_reached = True
                    break
                collected.append(rec)

            if stop_reached:
                if use_key_stop:
                    logger.info(
                        "증분 중단 지점 도달 (기존 매장 %d건 연속 일치, 신규=%d건, page=%d)",
                        consecutive_known,
                        len(collected),
                        curr_page,
                    )
                else:
                    logger.info(
                        "증분 중단 지점 도달 (since_seq_no=%d, 수집=%d건, page=%d)",
                        since_seq_no,
                        len(collected),
                        curr_page,
                    )
                break

            if total_pages is not None and curr_page >= total_pages:
                break
            if len(parsed.records) < self.list_co:
                break

            curr_page += 1
            if self.delay_seconds > 0:
                time.sleep(self.delay_seconds)

        return collected

    def fetch_full_with_categories(
        self,
        max_pages_per_category: Optional[int] = None,
    ) -> list[RawStoreRecord]:
        """초기 페이지에서 공식 12개 searchCate1 옵션을 추출해 충돌 없이 분류별로 정확 수집한다.

        jge.go.kr의 번호 컬럼은 각 분류 검색 결과마다 1..N으로 다시 매겨지는 화면 순번이므로
        source_seq_no가 아닌 매장 고유 키(지역+상호+주소)로 병합한다.
        """
        first_all = self.fetch_page(curr_page=1, allow_empty=False)
        self.last_source_total_count = first_all.total_count
        options = first_all.category_options

        if not options:
            logger.warning("searchCate1 옵션을 찾지 못해 전체 목록 모드로 수집합니다.")
            return self.fetch_incremental(since_seq_no=0, max_pages=max_pages_per_category)

        records_by_key: dict[str, RawStoreRecord] = {}
        for opt in options:
            logger.info("공식 카테고리 수집 시작: %s (code=%s)", opt.label, opt.value)
            curr_page = 1
            total_pages: Optional[int] = None
            cat_count = 0
            while True:
                if max_pages_per_category is not None and curr_page > max_pages_per_category:
                    break
                parsed = self.fetch_page(
                    curr_page=curr_page,
                    search_cate1=opt.value,
                    official_category_label=opt.label,
                    allow_empty=True,
                )
                if total_pages is None and parsed.total_pages:
                    total_pages = parsed.total_pages
                if not parsed.records:
                    break
                for rec in parsed.records:
                    key = _record_merge_key(rec)
                    if key not in records_by_key:
                        records_by_key[key] = rec
                        cat_count += 1
                if total_pages is not None and curr_page >= total_pages:
                    break
                if len(parsed.records) < self.list_co:
                    break
                curr_page += 1
                if self.delay_seconds > 0:
                    time.sleep(self.delay_seconds)
            logger.info("공식 카테고리 수집 완료: %s (+%d건, 누적=%d건)", opt.label, cat_count, len(records_by_key))

        # 만약 전체 수집 건수 대비 누락(미분류 등)이 있다면 전체 목록에서 누락분 보완
        if max_pages_per_category is None and first_all.total_count:
            if len(records_by_key) < first_all.total_count:
                logger.info(
                    "분류별 수집(%d건) < 전체(%d건): 전체 목록으로 미분류 누락분 보완",
                    len(records_by_key),
                    first_all.total_count,
                )
                all_records = self.fetch_incremental(since_seq_no=0)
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
