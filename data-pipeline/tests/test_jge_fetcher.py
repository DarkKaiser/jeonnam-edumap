"""jge_fetcher.py 단위 테스트."""

from __future__ import annotations

import pytest

from pipeline.jge_fetcher import (
    DomStructureError,
    JgeFetcher,
    parse_jge_list_html,
)
from pipeline.normalizer import generate_stable_id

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


def test_fetch_incremental_stops_at_since_seq_no():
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
    records = fetcher.fetch_incremental(since_seq_no=11255)

    assert [r.source_seq_no for r in records] == [11257, 11256]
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


def test_fetch_incremental_stops_by_normalized_existing_keys_even_when_seq_unchanged():
    """총 건수(화면 순번)가 같아도 정규화 안정 ID 기준으로 신규 매장만 수집하고 중단한다."""
    html_page = """
    <html><body>
    <div class="board_info">총 2건 (1 / 1 페이지)</div>
    <table>
      <thead><tr><th>번호</th><th>지역</th><th>상호명</th><th>업종</th><th>주소</th></tr></thead>
      <tbody>
        <tr><td>2</td><td>여수</td><td>신규서점</td><td>서점</td><td>전라남도 여수시 중앙로 99</td></tr>
        <tr><td>1</td><td>여수</td><td>비티알골프</td><td>스포츠용품점</td><td>전라남도 여수시 망마로61</td></tr>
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
            return FakeResponse(html_page)

    existing_id = generate_stable_id("여수시", "비티알골프", "전남광주통합특별시 여수시 망마로61")
    fetcher = JgeFetcher(list_co=50, delay_seconds=0.0, session=FakeSession())  # type: ignore[arg-type]
    # since_seq_no=2 이지만 existing_keys 기반으로 신규 1건을 놓치지 않고 수집해야 함
    records = fetcher.fetch_incremental(
        since_seq_no=2,
        existing_keys={existing_id},
        consecutive_known_stop=1,
    )
    assert [r.name for r in records] == ["신규서점"]
    assert fetcher.last_source_total_count == 2
