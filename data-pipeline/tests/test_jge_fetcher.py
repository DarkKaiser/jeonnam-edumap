"""jge_fetcher.py 단위 테스트."""

from __future__ import annotations

import pytest

from pipeline.jge_fetcher import (
    DomStructureError,
    JgeFetcher,
    parse_jge_list_html,
)

SAMPLE_HTML_PAGE_1 = """
<!DOCTYPE html>
<html lang="ko">
<head><title>전남광주통합특별시교육청 학생교육수당-사용처 목록</title></head>
<body>
<form id="srchForm" method="post">
  <select name="searchCate1">
    <option value="all">분류(전체)</option>
    <option value="C01">교육활동</option>
    <option value="C02">진로적성 체험활동</option>
    <option value="C03">체육용품</option>
  </select>
</form>
<div class="board_info">총 125건 (1 / 3 페이지)</div>
<table>
  <thead>
    <tr><th>번호</th><th>지역</th><th>상호명</th><th>업종</th><th>주소</th></tr>
  </thead>
  <tbody>
    <tr>
      <td>11257</td><td>여수</td><td>비티알골프</td><td>스포츠용품점</td>
      <td>전남광주통합특별시 여수시 망마로61 1층 비티알골프</td>
    </tr>
    <tr>
      <td>11256</td><td>목포</td><td>하늘피아노학원</td><td>예체능계 학원</td>
      <td>전남광주통합특별시 원산로69번길 28</td>
    </tr>
  </tbody>
</table>
</body>
</html>
"""

SAMPLE_HTML_PAGE_2 = """
<html><body>
<div class="board_info">총 125건 (2 / 3 페이지)</div>
<table>
  <thead>
    <tr><th>번호</th><th>지역</th><th>상호명</th><th>업종</th><th>주소</th></tr>
  </thead>
  <tbody>
    <tr>
      <td>11255</td><td>광양</td><td>벌툰광양본점</td><td>문화/취미 기타</td>
      <td>전남광주특별통합시 광양시 광양읍 서천2길25 1층</td>
    </tr>
    <tr>
      <td>11254</td><td>전남 외</td><td>코레일</td><td>철도</td>
      <td>온라인 예매</td>
    </tr>
  </tbody>
</table>
</body></html>
"""


def test_parse_jge_list_html_extracts_records_meta_and_categories():
    parsed = parse_jge_list_html(SAMPLE_HTML_PAGE_1, list_co=50)
    assert parsed.total_count == 125
    assert parsed.total_pages == 3
    assert [(o.value, o.label) for o in parsed.category_options] == [
        ("C01", "교육활동"),
        ("C02", "진로적성 체험활동"),
        ("C03", "체육용품"),
    ]
    assert len(parsed.records) == 2
    assert parsed.records[0].source_seq_no == 11257
    assert parsed.records[0].region == "여수"
    assert parsed.records[0].name == "비티알골프"
    assert parsed.records[1].source_seq_no == 11256


def test_parse_jge_list_html_detects_dom_structure_change():
    broken_html = "<html><body><div>점검 중입니다</div></body></html>"
    with pytest.raises(DomStructureError):
        parse_jge_list_html(broken_html)


def test_fetch_all_pages_collects_and_dedups_across_pages():
    class FakeResponse:
        def __init__(self, text: str) -> None:
            self.text = text
            self.encoding = "utf-8"
            self.apparent_encoding = "utf-8"

        def raise_for_status(self) -> None:
            return None

    class FakeSession:
        def __init__(self) -> None:
            self.headers: dict[str, str] = {}
            self.calls: list[dict] = []

        def post(self, url, data=None, timeout=None):
            self.calls.append(dict(data))
            if data["currPage"] == "1":
                return FakeResponse(SAMPLE_HTML_PAGE_1)
            return FakeResponse(SAMPLE_HTML_PAGE_2)

    session = FakeSession()
    fetcher = JgeFetcher(list_co=2, delay_seconds=0.0, session=session)  # type: ignore[arg-type]
    records = fetcher.fetch_all_pages(max_pages=2)

    assert [r.name for r in records] == [
        "비티알골프",
        "하늘피아노학원",
        "벌툰광양본점",
        "코레일",
    ]
    assert fetcher.last_source_total_count == 125
    assert len(session.calls) == 2


def test_fetch_full_with_categories_does_not_collide_on_row_numbers():
    """서로 다른 카테고리가 동일한 화면 순번(1, 2)을 반환해도 덮어쓰기 충돌 없이 모두 수집한다."""
    html_cate_edu = """
    <html><body>
    <table>
      <thead><tr><th>번호</th><th>지역</th><th>상호명</th><th>업종</th><th>주소</th></tr></thead>
      <tbody>
        <tr><td>2</td><td>순천</td><td>순천서점</td><td>서점</td><td>전남광주통합특별시 순천시 중앙로 1</td></tr>
        <tr><td>1</td><td>목포</td><td>목포문구</td><td>문방구</td><td>전남광주통합특별시 목포시 원산로 2</td></tr>
      </tbody>
    </table>
    </body></html>
    """
    html_cate_sports = """
    <html><body>
    <table>
      <thead><tr><th>번호</th><th>지역</th><th>상호명</th><th>업종</th><th>주소</th></tr></thead>
      <tbody>
        <tr><td>2</td><td>여수</td><td>비티알골프</td><td>스포츠용품점</td><td>전남광주통합특별시 여수시 망마로 61</td></tr>
        <tr><td>1</td><td>광양</td><td>광양스포츠</td><td>스포츠용품점</td><td>전남광주통합특별시 광양시 중마중앙로 54</td></tr>
      </tbody>
    </table>
    </body></html>
    """

    class FakeResponse:
        def __init__(self, text: str) -> None:
            self.text = text
            self.encoding = "utf-8"
            self.apparent_encoding = "utf-8"

        def raise_for_status(self) -> None:
            return None

    class FakeSession:
        def __init__(self) -> None:
            self.headers: dict[str, str] = {}

        def post(self, url, data=None, timeout=None):
            cate = data.get("searchCate1", "")
            if not cate:
                return FakeResponse(SAMPLE_HTML_PAGE_1)
            if cate == "C01":
                return FakeResponse(html_cate_edu)
            if cate == "C03":
                return FakeResponse(html_cate_sports)
            return FakeResponse(
                "<html><body><table><thead><tr><th>번호</th><th>지역</th><th>상호명</th><th>업종</th><th>주소</th></tr></thead>"
                "<tbody><tr><td colspan='5'>검색된 내용이 없습니다.</td></tr></tbody></table></body></html>"
            )

    fetcher = JgeFetcher(list_co=50, delay_seconds=0.0, session=FakeSession())  # type: ignore[arg-type]
    records = fetcher.fetch_full_with_categories(max_pages_per_category=1)
    assert len(records) == 4
    assert fetcher.last_source_total_count == 125
    by_name = {r.name: r for r in records}
    assert by_name["순천서점"].official_category_label == "교육활동"
    assert by_name["목포문구"].official_category_label == "교육활동"
    assert by_name["비티알골프"].official_category_label == "체육용품"
    assert by_name["광양스포츠"].official_category_label == "체육용품"
    # 임의 레코드의 source_seq_no를 125로 강제 변조하지 않아야 함
    assert max(r.source_seq_no for r in records) == 2


def test_fetch_all_pages_does_not_stop_early_when_total_pages_remains():
    """1페이지에서 파싱 건수가 list_co(50)보다 적어도 total_pages가 남아 있으면 2페이지까지 수집한다."""
    page1_html = """
    <html><body>
      <div>총 60건 (1/2 페이지)</div>
      <table>
        <thead><tr><th>번호</th><th>지역</th><th>상호명</th><th>업종</th><th>주소</th></tr></thead>
        <tbody>
          <tr><td>공지</td><td>여수</td><td>안내행</td><td>기타</td><td>여수시 중앙로 0</td></tr>
          <tr><td>1</td><td>여수</td><td>여수서점1</td><td>서점</td><td>여수시 중앙로 1</td></tr>
        </tbody>
      </table>
    </body></html>
    """
    page2_html = """
    <html><body>
      <div>총 60건 (2/2 페이지)</div>
      <table>
        <thead><tr><th>번호</th><th>지역</th><th>상호명</th><th>업종</th><th>주소</th></tr></thead>
        <tbody>
          <tr><td>2</td><td>목포</td><td>목포서점2</td><td>서점</td><td>목포시 중앙로 2</td></tr>
        </tbody>
      </table>
    </body></html>
    """

    class FakeResp:
        def __init__(self, text: str) -> None:
            self.text = text
            self.status_code = 200
            self.encoding = "utf-8"

        def raise_for_status(self) -> None:
            return None

    class FakeSession:
        def __init__(self) -> None:
            self.headers: dict[str, str] = {}
            self.pages_called: list[str] = []

        def post(self, url, data=None, timeout=None):
            curr = str(data.get("currPage", "1"))
            self.pages_called.append(curr)
            return FakeResp(page1_html if curr == "1" else page2_html)

    sess = FakeSession()
    fetcher = JgeFetcher(list_co=50, delay_seconds=0.0, session=sess)  # type: ignore[arg-type]
    records = fetcher.fetch_all_pages()
    assert sess.pages_called == ["1", "2"]
    assert [r.name for r in records] == ["여수서점1", "목포서점2"]


def test_parse_jge_list_html_resolves_reordered_and_extra_columns():
    """테이블 컬럼 순서가 변경되거나 전화번호 컬럼이 추가되어도 헤더 기반으로 정확히 파싱한다."""
    reordered_html = """
    <html><body>
      <table>
        <thead>
          <tr><th>번호</th><th>상호명</th><th>전화번호</th><th>지역</th><th>주소</th><th>업종</th></tr>
        </thead>
        <tbody>
          <tr>
            <td>101</td><td>순천행복서점</td><td>061-740-1234</td><td>순천</td>
            <td>전남광주통합특별시 순천시 중앙로 10</td><td>서점</td>
          </tr>
        </tbody>
      </table>
    </body></html>
    """
    parsed = parse_jge_list_html(reordered_html)
    assert len(parsed.records) == 1
    rec = parsed.records[0]
    assert rec.source_seq_no == 101
    assert rec.name == "순천행복서점"
    assert rec.phone == "061-740-1234"
    assert rec.region == "순천"
    assert rec.address == "전남광주통합특별시 순천시 중앙로 10"
    assert rec.raw_category == "서점"


def test_fetch_full_with_categories_raises_on_broken_category_first_page():
    """카테고리 1페이지에서 정상 빈 안내 문구 없이 0건이 파싱되면 DomStructureError로 구조 변경을 감지한다."""
    broken_cat_html = """
    <html><body>
      <table>
        <thead><tr><th>번호</th><th>지역</th><th>상호명</th><th>업종</th><th>주소</th></tr></thead>
        <tbody><tr><td>구조변경</td><td>컬럼부족</td></tr></tbody>
      </table>
    </body></html>
    """

    class FakeResp:
        def __init__(self, text: str) -> None:
            self.text = text
            self.encoding = "utf-8"

        def raise_for_status(self) -> None:
            return None

    class FakeSession:
        def __init__(self) -> None:
            self.headers: dict[str, str] = {}

        def post(self, url, data=None, timeout=None):
            if not data.get("searchCate1"):
                return FakeResp(SAMPLE_HTML_PAGE_1)
            return FakeResp(broken_cat_html)

    fetcher = JgeFetcher(list_co=50, delay_seconds=0.0, session=FakeSession())  # type: ignore[arg-type]
    with pytest.raises(DomStructureError):
        fetcher.fetch_full_with_categories(max_pages_per_category=1)


def test_fetch_page_does_not_retry_permanent_4xx_and_retries_5xx(monkeypatch: pytest.MonkeyPatch):
    """HTTP 404 등 영구 4xx 오류는 재시도 없이 즉시 실패하고, 503은 재시도 후 복구한다."""
    import requests
    from pipeline.jge_fetcher import JgeFetchError

    monkeypatch.setattr("pipeline.jge_fetcher.time.sleep", lambda _sec: None)

    class FakeHttpResp:
        def __init__(self, status_code: int, text: str = "") -> None:
            self.status_code = status_code
            self.text = text
            self.encoding = "utf-8"

        def raise_for_status(self) -> None:
            if self.status_code >= 400:
                raise requests.HTTPError(f"HTTP {self.status_code}", response=self)

    # 1. 404 -> 재시도 없이 정확히 1회 호출 후 JgeFetchError
    calls_404 = []

    class Session404:
        def __init__(self) -> None:
            self.headers: dict[str, str] = {}

        def post(self, url, data=None, timeout=None):
            calls_404.append(1)
            return FakeHttpResp(404)

    fetcher_404 = JgeFetcher(max_retries=3, delay_seconds=0.0, session=Session404())  # type: ignore[arg-type]
    with pytest.raises(JgeFetchError, match="영구 HTTP 오류"):
        fetcher_404.fetch_page(curr_page=1)
    assert len(calls_404) == 1

    # 2. 503 -> 2회째에 200 정상 응답으로 복구
    calls_503 = []

    class Session503:
        def __init__(self) -> None:
            self.headers: dict[str, str] = {}

        def post(self, url, data=None, timeout=None):
            calls_503.append(1)
            if len(calls_503) == 1:
                return FakeHttpResp(503)
            return FakeHttpResp(200, SAMPLE_HTML_PAGE_1)

    fetcher_503 = JgeFetcher(max_retries=3, delay_seconds=0.0, session=Session503())  # type: ignore[arg-type]
    parsed = fetcher_503.fetch_page(curr_page=1)
    assert len(calls_503) == 2
    assert len(parsed.records) == 2


def test_fetch_page_respects_429_retry_after_and_prefers_utf8_encoding(monkeypatch: pytest.MonkeyPatch):
    """A-3: HTTP 429 Retry-After 헤더 대기 반영 및 iso-8859-1 응답 UTF-8 우선 디코딩을 검증한다."""
    import requests

    slept: list[float] = []
    monkeypatch.setattr("pipeline.jge_fetcher.time.sleep", lambda sec: slept.append(sec))

    class FakeResp:
        def __init__(self, status_code: int, text: str = "", headers: dict | None = None, encoding: str = "ISO-8859-1") -> None:
            self.status_code = status_code
            self._text = text
            self.content = text.encode("utf-8")
            self.headers = headers or {}
            self.encoding = encoding
            self.apparent_accessed = False

        @property
        def apparent_encoding(self) -> str:
            self.apparent_accessed = True
            return "utf-8"

        @property
        def text(self) -> str:
            return self.content.decode(self.encoding or "utf-8")

        def raise_for_status(self) -> None:
            if self.status_code >= 400:
                raise requests.HTTPError(f"HTTP {self.status_code}", response=self)

    ok_resp = FakeResp(200, SAMPLE_HTML_PAGE_1, encoding="ISO-8859-1")
    calls = 0

    class Session429:
        def __init__(self) -> None:
            self.headers: dict[str, str] = {}

        def post(self, url, data=None, timeout=None):
            nonlocal calls
            calls += 1
            if calls == 1:
                return FakeResp(429, headers={"Retry-After": "4"})
            return ok_resp

    fetcher = JgeFetcher(max_retries=2, delay_seconds=0.0, session=Session429())  # type: ignore[arg-type]
    parsed = fetcher.fetch_page(curr_page=1)
    assert len(parsed.records) == 2
    assert slept == [4.0]
    assert ok_resp.encoding == "utf-8"
    assert ok_resp.apparent_accessed is False


def test_c2_c3_s4_header_variants_meta_container_priority_and_stop_event():
    """C-2(가맹점/소재지 테이블 탐색 통일), C-3(메타 컨테이너 우선 총건수 파싱), S-4(stop_event 즉시 취소) 검증."""
    import threading

    html_multi_table = """
    <html><body>
      <header><nav>전체 99개 메뉴 안내 (1 / 9 페이지)</nav></header>
      <table class="layout"><tr><th>안내</th><th>내용</th></tr><tr><td>공지</td><td>테스트</td></tr></table>
      <div class="board_info">총 125건 (1 / 3 페이지)</div>
      <table class="data">
        <thead><tr><th>순번</th><th>관할</th><th>가맹점명</th><th>분류</th><th>소재지</th></tr></thead>
        <tbody>
          <tr><td>1</td><td>여수</td><td>바다문구</td><td>문구</td><td>전남광주통합특별시 여수시 중앙로 1</td></tr>
        </tbody>
      </table>
    </body></html>
    """
    parsed = parse_jge_list_html(html_multi_table, list_co=50)
    # C-3: 상단 노이즈(99개, 9페이지) 대신 .board_info(125건, 3페이지)를 우선 채택
    assert parsed.total_count == 125
    assert parsed.total_pages == 3
    # C-2: '가맹점명'/'소재지' 헤더 테이블을 2개 이상 테이블 중에서도 정확히 탐색
    assert len(parsed.records) == 1
    assert parsed.records[0].name == "바다문구"
    assert parsed.records[0].address == "전남광주통합특별시 여수시 중앙로 1"

    # S-4: stop_event가 이미 세트되어 있으면 요청 전에 InterruptedError로 즉시 중단
    stop_evt = threading.Event()
    stop_evt.set()
    fetcher = JgeFetcher(delay_seconds=0.0, stop_event=stop_evt)
    with pytest.raises(InterruptedError):
        fetcher.fetch_page(curr_page=1)


def test_l1_empty_notice_variants_and_effective_page_size_correction():
    """L-1: 확장 빈 결과 문구/총 0건 허용 및 서버 실제 페이지 크기 기반 total_pages 보정을 검증한다."""
    empty_notice_html = """
    <html><body>
      <div class="board_info">총 0건</div>
      <table>
        <thead><tr><th>번호</th><th>지역</th><th>상호명</th><th>업종</th><th>주소</th></tr></thead>
        <tbody><tr><td colspan="5">조회된 내역이 없습니다.</td></tr></tbody>
      </table>
    </body></html>
    """
    parsed_empty = parse_jge_list_html(empty_notice_html, list_co=50, allow_empty=False)
    assert parsed_empty.records == []
    assert parsed_empty.total_count == 0

    # 명시적 페이지 표기 없이 listCo=50 요청에 서버가 2건씩만 응답하고 총 10건인 경우 total_pages=5로 보정
    small_page_html = """
    <html><body>
      <div class="board_info">총 10건</div>
      <table>
        <thead><tr><th>번호</th><th>지역</th><th>상호명</th><th>업종</th><th>주소</th></tr></thead>
        <tbody>
          <tr><td>10</td><td>여수</td><td>서점A</td><td>서점</td><td>여수시 중앙로 1</td></tr>
          <tr><td>9</td><td>여수</td><td>서점B</td><td>서점</td><td>여수시 중앙로 2</td></tr>
        </tbody>
      </table>
    </body></html>
    """
    parsed_small = parse_jge_list_html(small_page_html, list_co=50)
    assert parsed_small.total_count == 10
    assert parsed_small.total_pages == 5


def test_fetch_full_with_categories_applies_delay_between_categories(monkeypatch: pytest.MonkeyPatch):
    """카테고리 전환 시에도 delay_seconds 요청 간격이 누락 없이 적용되는지 검증한다."""
    slept: list[float] = []
    monkeypatch.setattr("pipeline.jge_fetcher.time.sleep", lambda sec: slept.append(sec))

    cat_html = """
    <html><body>
      <div class="board_info">총 1건 (1 / 1 페이지)</div>
      <table>
        <thead><tr><th>번호</th><th>지역</th><th>상호명</th><th>업종</th><th>주소</th></tr></thead>
        <tbody>
          <tr><td>1</td><td>여수</td><td>여수서점</td><td>서점</td><td>여수시 중앙로 1</td></tr>
        </tbody>
      </table>
    </body></html>
    """

    class FakeResp:
        def __init__(self, text: str) -> None:
            self.text = text
            self.encoding = "utf-8"

        def raise_for_status(self) -> None:
            return None

    class FakeSession:
        def __init__(self) -> None:
            self.headers: dict[str, str] = {}

        def post(self, url, data=None, timeout=None):
            if not data.get("searchCate1"):
                return FakeResp(SAMPLE_HTML_PAGE_1)
            return FakeResp(cat_html)

    fetcher = JgeFetcher(list_co=50, delay_seconds=0.25, session=FakeSession())  # type: ignore[arg-type]
    fetcher.fetch_full_with_categories(max_pages_per_category=1)
    # 3개 카테고리 진입 전마다 각 1회씩 총 3회 대기
    assert slept == [0.25, 0.25, 0.25]


def test_middle_page_empty_response_retries_and_raises_jge_fetch_error():
    """알려진 중간 페이지(curr_page < total_pages)에서 빈 응답이 반복되면 조용히 종료하지 않고 JgeFetchError로 차단한다."""
    from pipeline.jge_fetcher import JgeFetchError

    page1_html = """
    <html><body>
      <div class="board_info">총 150건 (1 / 3 페이지)</div>
      <table>
        <thead><tr><th>번호</th><th>지역</th><th>상호명</th><th>업종</th><th>주소</th></tr></thead>
        <tbody>
          <tr><td>1</td><td>여수</td><td>여수서점1</td><td>서점</td><td>여수시 중앙로 1</td></tr>
        </tbody>
      </table>
    </body></html>
    """
    empty_html = """
    <html><body>
      <div class="board_info">총 150건 (2 / 3 페이지)</div>
      <table>
        <thead><tr><th>번호</th><th>지역</th><th>상호명</th><th>업종</th><th>주소</th></tr></thead>
        <tbody><tr><td colspan="5">검색된 내용이 없습니다.</td></tr></tbody>
      </table>
    </body></html>
    """
    page2_ok_html = """
    <html><body>
      <div class="board_info">총 150건 (2 / 3 페이지)</div>
      <table>
        <thead><tr><th>번호</th><th>지역</th><th>상호명</th><th>업종</th><th>주소</th></tr></thead>
        <tbody>
          <tr><td>2</td><td>목포</td><td>목포서점2</td><td>서점</td><td>목포시 중앙로 2</td></tr>
        </tbody>
      </table>
    </body></html>
    """
    last_page_empty_html = """
    <html><body>
      <div class="board_info">총 150건 (3 / 3 페이지)</div>
      <table>
        <thead><tr><th>번호</th><th>지역</th><th>상호명</th><th>업종</th><th>주소</th></tr></thead>
        <tbody><tr><td colspan="5">검색된 내용이 없습니다.</td></tr></tbody>
      </table>
    </body></html>
    """

    class FakeResp:
        def __init__(self, text: str) -> None:
            self.text = text
            self.encoding = "utf-8"

        def raise_for_status(self) -> None:
            return None

    # 1. 중간 페이지(2/3)가 계속 빈 응답을 반환하면 재시도 후 JgeFetchError 발생
    class AlwaysEmptyMidSession:
        def __init__(self) -> None:
            self.headers: dict[str, str] = {}
            self.p2_calls = 0

        def post(self, url, data=None, timeout=None):
            if data["currPage"] == "1":
                return FakeResp(page1_html)
            self.p2_calls += 1
            return FakeResp(empty_html)

    sess_fail = AlwaysEmptyMidSession()
    fetcher_fail = JgeFetcher(list_co=50, delay_seconds=0.0, max_retries=2, session=sess_fail)  # type: ignore[arg-type]
    with pytest.raises(JgeFetchError, match="중간 페이지"):
        fetcher_fail.fetch_all_pages()
    assert sess_fail.p2_calls == 2

    # 2. 중간 페이지(2/3) 1회 빈 응답 후 재시도에서 복구되고, 마지막 페이지(3/3) 빈 응답은 정상 종료 허용
    class FlakyMidSession:
        def __init__(self) -> None:
            self.headers: dict[str, str] = {}
            self.p2_calls = 0

        def post(self, url, data=None, timeout=None):
            if data["currPage"] == "1":
                return FakeResp(page1_html)
            if data["currPage"] == "2":
                self.p2_calls += 1
                return FakeResp(empty_html if self.p2_calls == 1 else page2_ok_html)
            return FakeResp(last_page_empty_html)

    sess_ok = FlakyMidSession()
    fetcher_ok = JgeFetcher(list_co=50, delay_seconds=0.0, max_retries=2, session=sess_ok)  # type: ignore[arg-type]
    records = fetcher_ok.fetch_all_pages()
    assert sess_ok.p2_calls == 2
    assert [r.name for r in records] == ["여수서점1", "목포서점2"]


def test_fetch_all_pages_stops_on_repeated_page_response():
    """#4: 동일 페이지 반복 응답 시 알려진 중간 페이지는 JgeFetchError로 차단하고, total_pages 미표기 시 안전 중단한다."""
    from pipeline.jge_fetcher import JgeFetchError

    repeated_mid_html = """
    <html><body>
      <div class="board_info">총 5000건 (1 / 100 페이지)</div>
      <table>
        <thead><tr><th>번호</th><th>지역</th><th>상호명</th><th>업종</th><th>주소</th></tr></thead>
        <tbody>
          <tr><td>1</td><td>여수</td><td>반복서점</td><td>서점</td><td>여수시 중앙로 1</td></tr>
        </tbody>
      </table>
    </body></html>
    """
    repeated_unknown_total_html = """
    <html><body>
      <table>
        <thead><tr><th>번호</th><th>지역</th><th>상호명</th><th>업종</th><th>주소</th></tr></thead>
        <tbody>
          <tr><td>1</td><td>여수</td><td>반복서점</td><td>서점</td><td>여수시 중앙로 1</td></tr>
        </tbody>
      </table>
    </body></html>
    """

    class FakeResp:
        def __init__(self, text: str) -> None:
            self.text = text
            self.encoding = "utf-8"

        def raise_for_status(self) -> None:
            return None

    class RepeatingSession:
        def __init__(self, html: str) -> None:
            self.headers: dict[str, str] = {}
            self.calls = 0
            self.html = html

        def post(self, url, data=None, timeout=None):
            self.calls += 1
            return FakeResp(self.html)

    sess_mid = RepeatingSession(repeated_mid_html)
    fetcher_mid = JgeFetcher(list_co=1, delay_seconds=0.0, session=sess_mid)  # type: ignore[arg-type]
    with pytest.raises(JgeFetchError, match="중간 페이지"):
        fetcher_mid.fetch_all_pages()
    assert sess_mid.calls == 2  # 2페이지에서 중간 페이지 반복 감지로 즉시 중단

    sess_unknown = RepeatingSession(repeated_unknown_total_html)
    fetcher_unknown = JgeFetcher(list_co=1, delay_seconds=0.0, session=sess_unknown)  # type: ignore[arg-type]
    records = fetcher_unknown.fetch_all_pages()
    assert sess_unknown.calls == 2
    assert len(records) == 1
    assert records[0].name == "반복서점"
