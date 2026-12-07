"""normalizer.py 단위 테스트."""

from __future__ import annotations

from pathlib import Path

from pipeline.jge_fetcher import RawStoreRecord
from pipeline.normalizer import (
    generate_stable_id,
    load_records_from_file,
    normalize_address,
    normalize_records,
    normalize_sigungu,
)


def test_normalize_sigungu_maps_aliases_and_outside():
    assert normalize_sigungu("여수") == "여수시"
    assert normalize_sigungu("목포시") == "목포시"
    assert normalize_sigungu("고흥") == "고흥군"
    assert normalize_sigungu("전남 외") == "전남 외"
    assert normalize_sigungu("", "전남광주통합특별시 순천시 중앙로 10") == "순천시"


def test_normalize_address_handles_typos_and_missing_sigungu():
    # 오타 접두사 정규화
    assert (
        normalize_address("광주통합특별시 여수시 망마로61", "여수시")
        == "전남광주통합특별시 여수시 망마로61"
    )
    assert (
        normalize_address("전남광주특별통합시 광양시 중마중앙로54 3층", "광양시")
        == "전남광주통합특별시 광양시 중마중앙로54 3층"
    )
    assert (
        normalize_address("전남 광주 통합 특별시 나주시 교육길 13", "나주시")
        == "전남광주통합특별시 나주시 교육길 13"
    )
    assert (
        normalize_address("전라남도 순천시 팔마로 100", "순천시")
        == "전남광주통합특별시 순천시 팔마로 100"
    )
    # 시·군명 누락 자동 보완
    assert (
        normalize_address("전남광주통합특별시 원산로69번길 28", "목포시")
        == "전남광주통합특별시 목포시 원산로69번길 28"
    )
    # 광역·시군 둘 다 누락된 읍면 주소 보완
    assert (
        normalize_address("광양읍 서천2길25 1층", "광양시")
        == "전남광주통합특별시 광양시 광양읍 서천2길25 1층"
    )
    # 전남 외 주소는 원문 유지 (단, 구 지번 '의' 표기는 '-' 보정)
    assert normalize_address("서울특별시 중구 세종대로 110", "전남 외") == "서울특별시 중구 세종대로 110"
    assert (
        normalize_address("서울 종로구 서린동 우정사업본부 111의1 인주빌딩", "전남 외")
        == "서울 종로구 서린동 우정사업본부 111-1 인주빌딩"
    )
    # 실측 failed_geocodes.csv 패턴: 광역/시군 오타·공백 누락·군.읍·구 지번 '의'
    assert (
        normalize_address("광주통합 여수시 관문 1길 14 상가동 106호", "여수시")
        == "전남광주통합특별시 여수시 관문 1길 14 상가동 106호"
    )
    assert (
        normalize_address("잔라남도 장성군 삼서면 드림빌길 45-1", "장성군")
        == "전남광주통합특별시 장성군 삼서면 드림빌길 45-1"
    )
    assert (
        normalize_address("전감광주통합특별시 목포 산정동 1732", "목포시")
        == "전남광주통합특별시 목포시 산정동 1732"
    )
    assert (
        normalize_address("순천시옥천길 가동1층", "순천시")
        == "전남광주통합특별시 순천시 옥천길 가동1층"
    )
    assert (
        normalize_address("완도군.읍 개포로 135번길 34번지", "완도군")
        == "전남광주통합특별시 완도군 완도읍 개포로 135번길 34번지"
    )
    assert (
        normalize_address("영광군, 읍 중앙로 177-5", "영광군")
        == "전남광주통합특별시 영광군 영광읍 중앙로 177-5"
    )
    assert (
        normalize_address("여수시 공화동 1050의 1번지", "여수시")
        == "전남광주통합특별시 여수시 공화동 1050-1번지"
    )
    # 도로명에 시·군명('광양시청로') 또는 '전남'('전남도청로', '전남대로')이 포함된 경우 훼손되지 않아야 함
    assert (
        normalize_address("광양시청로 1", "광양시")
        == "전남광주통합특별시 광양시 광양시청로 1"
    )
    assert (
        normalize_address("나주시청길 10", "나주시")
        == "전남광주통합특별시 나주시 나주시청길 10"
    )
    assert (
        normalize_address("전남도청로 1", "무안군")
        == "전남광주통합특별시 무안군 전남도청로 1"
    )
    assert (
        normalize_address("전남대로 100", "여수시")
        == "전남광주통합특별시 여수시 전남대로 100"
    )


def test_normalize_records_official_categories_and_deduplication():
    records = [
        RawStoreRecord(
            source_seq_no=100,
            region="여수",
            name="비티알골프",
            raw_category="기타",
            address="광주통합특별시 여수시 망마로61",
            official_category_label=None,
        ),
        RawStoreRecord(
            source_seq_no=101,
            region="여수",
            name="비티알골프",
            raw_category="스포츠용품점",
            address="전남광주통합특별시 여수시 망마로61",
            official_category_label="체육용품",
        ),
        RawStoreRecord(
            source_seq_no=102,
            region="순천",
            name="밝은안경원",
            raw_category="안경점",
            address="순천시 연향번영길 10",
            official_category_label=None,
        ),
        RawStoreRecord(
            source_seq_no=103,
            region="전남 외",
            name="예스24 티켓",
            raw_category="공연예매",
            address="온라인 예매처",
            official_category_label="예술 체험활동",
        ),
    ]
    normalized = normalize_records(records)
    assert len(normalized) == 3

    by_name = {s.name: s for s in normalized}
    assert by_name["비티알골프"].category == "SPORTS_GOODS"
    assert by_name["비티알골프"].source_seq_no == 101
    assert by_name["밝은안경원"].category == "OPTICAL"
    assert by_name["예스24 티켓"].category == "ARTS_EXPERIENCE"
    assert by_name["예스24 티켓"].sigungu == "전남 외"


def test_generate_stable_id_ignores_spacing():
    id1 = generate_stable_id("여수시", "비티알 골프", "전남광주통합특별시 여수시 망마로 61")
    id2 = generate_stable_id("여수시", "비티알골프", "전남광주통합특별시 여수시 망마로61")
    assert id1 == id2
    assert len(id1) == 12


def test_load_records_from_csv(tmp_path: Path):
    csv_file = tmp_path / "stores.csv"
    csv_file.write_text(
        "번호,지역,상호명,업종,주소\n"
        "500,목포,알파문구,문방구,전남광주통합특별시 원산로 10\n",
        encoding="utf-8",
    )
    loaded = load_records_from_file(csv_file)
    assert len(loaded) == 1
    assert loaded[0].source_seq_no == 500
    assert loaded[0].name == "알파문구"


def test_resolve_category_code_word_boundary_and_book_rental():
    from pipeline.categories import resolve_category_code

    # 'IT' 부분문자열이 포함된 영문 업종명이 IT_DEVICES로 오분류되지 않아야 함
    assert resolve_category_code(raw_category="Fitness Studio") == "OTHER"
    assert resolve_category_code(raw_category="Guitar Shop") == "OTHER"
    assert resolve_category_code(raw_category="IT 기기 판매") == "IT_DEVICES"
    assert resolve_category_code(raw_category="IT기기") == "IT_DEVICES"
    # '도서대여'는 '도서'(EDUCATION)가 아닌 ARTS_EXPERIENCE로 분류되어야 함
    assert resolve_category_code(raw_category="도서대여점") == "ARTS_EXPERIENCE"
    assert resolve_category_code(raw_category="도서 판매") == "EDUCATION"
    # C-05: official_label에도 영문 약어 단어 경계 매칭이 일관 적용되어야 함
    assert resolve_category_code(official_label="Fitness Club") == "OTHER"
    assert resolve_category_code(official_label="it 기기") == "IT_DEVICES"


def test_c02_sigungu_syncs_with_detected_address_and_c05_avoids_mid_address_false_positive():
    from pipeline.normalizer import compute_raw_record_id

    # C-02: 원본 지역 컬럼('여수')과 주소 앞부분 시·군('순천시')이 불일치하면 주소 시·군으로 일관 동기화
    rec = RawStoreRecord(
        source_seq_no=777,
        region="여수",
        name="순천중앙서점",
        raw_category="서점",
        address="전남광주통합특별시 순천시 중앙로 10",
        official_category_label="교육활동",
    )
    normalized = normalize_records([rec])
    assert len(normalized) == 1
    assert normalized[0].sigungu == "순천시"
    assert normalized[0].address == "전남광주통합특별시 순천시 중앙로 10"
    assert normalized[0].id == compute_raw_record_id(rec)

    # C-05: 관외 주소 뒷부분에 전남 시·군명이 포함되어도 오탐하지 않고 '전남 외' 유지
    assert normalize_sigungu("", "서울특별시 강남구 여수시청방면길 1") == "전남 외"
    assert normalize_sigungu("", "광주광역시 광산구 나주시방면 10") == "전남 외"
    assert normalize_sigungu("", "순천시옥천길 12") == "순천시"

    # A-02: 시·군명이 생략된 '전남 <읍면동/도로명>' 접두사 제거 (도로명 '전남대로' 등은 보호)
    assert (
        normalize_address("전남 삼향읍 남악로 10", "무안군")
        == "전남광주통합특별시 무안군 삼향읍 남악로 10"
    )
    assert (
        normalize_address("전남 웅천로 55", "여수시")
        == "전남광주통합특별시 여수시 웅천로 55"
    )
    assert (
        normalize_address("전남대로 100", "여수시")
        == "전남광주통합특별시 여수시 전남대로 100"
    )


def test_outside_metro_and_ambiguous_region_correction_cp949_csv_and_category_priority(
    tmp_path: Path,
):
    import pytest
    from pipeline.categories import resolve_category_code
    from pipeline.normalizer import normalize_address_with_sigungu

    # 원본 지역이 전남 시·군('화순')으로 오기입돼도 타 광역시 주소면 '전남 외'로 보호
    assert normalize_sigungu("화순", "광주광역시 북구 첨단과기로 235") == "전남 외"
    addr_out, sg_out = normalize_address_with_sigungu("광주광역시 북구 첨단과기로 235", "화순군")
    assert sg_out == "전남 외"
    assert addr_out == "광주광역시 북구 첨단과기로 235"

    # 원본 지역이 '전남 외'/'기타'라도 주소 선두가 명확한 전남 시·군이면 자동 교정
    assert normalize_sigungu("전남 외", "전남광주통합특별시 여수시 망마로 61") == "여수시"
    assert normalize_sigungu("기타", "순천시 연향번영길 10") == "순천시"

    # official_label 키워드 폴백에도 '도서대여' 복합 예외 및 공통 우선순위 일관 적용
    assert resolve_category_code(official_label="도서대여점") == "ARTS_EXPERIENCE"
    assert resolve_category_code(official_label="피아노판매 전문") == "MUSICAL_INSTRUMENT"

    # CP949 인코딩 CSV 폴백 로드 및 잘못된 JSON 루트 검증
    cp949_csv = tmp_path / "cp949.csv"
    cp949_csv.write_bytes(
        "번호,지역,상호명,업종,주소\n10,여수,바다서점,서점,전남광주통합특별시 여수시 중앙로 10\n".encode("cp949")
    )
    loaded_cp949 = load_records_from_file(cp949_csv)
    assert len(loaded_cp949) == 1
    assert loaded_cp949[0].name == "바다서점"

    bad_json = tmp_path / "bad.json"
    bad_json.write_text('{"invalid": true}', encoding="utf-8")
    with pytest.raises(ValueError, match="stores"):
        load_records_from_file(bad_json)


def test_c4_c5_guitar_category_disambiguation_and_outside_metro_abbreviations():
    """C-4('기타판매' 오분류 방지) 및 C-5(관외 시·도 약칭·광주 5개 구 보호) 검증."""
    from pipeline.categories import resolve_category_code
    from pipeline.normalizer import normalize_address_with_sigungu

    # C-4: '기타(Etc) 판매업'이 악기구입으로 오분류되지 않고, '통기타'/'일렉기타'는 정상 분류
    assert resolve_category_code(raw_category="기타판매업") == "OTHER"
    assert resolve_category_code(raw_category="통기타 전문점") == "MUSICAL_INSTRUMENT"
    assert resolve_category_code(raw_category="일렉기타 판매") == "MUSICAL_INSTRUMENT"

    # C-5: 타 시·도 약칭 및 광주광역시 5개 구 약칭이 원본 region 오기입에도 '전남 외'로 보호
    outside_cases = [
        ("담양", "광주 북구 첨단과기로 235"),
        ("나주", "광주 광산구 상무대로 100"),
        ("여수", "경기 용인시 기흥구 중부대로 10"),
        ("순천", "충남 천안시 서북구 번영로 10"),
        ("목포", "부산 해운대구 해운대로 10"),
        ("광양", "전북 전주시 완산구 기린대로 10"),
    ]
    for wrong_region, raw_addr in outside_cases:
        assert normalize_sigungu(wrong_region, raw_addr) == "전남 외"
        norm_addr, norm_sg = normalize_address_with_sigungu(raw_addr, "여수시")
        assert norm_sg == "전남 외"
        assert norm_addr == raw_addr

    # 전남 시·군 앞 오타 접두사 '광주 여수시 ...'는 기존대로 전남으로 정상 정규화
    assert (
        normalize_address("광주 여수시 망마로 61", "여수시")
        == "전남광주통합특별시 여수시 망마로 61"
    )


def test_m1_l1_sigungu_facility_prefix_protection_and_duplicate_field_merge():
    """M-1(시외/시민/시립/시청 공백 주소 보호) 및 L-1(중복 병합 시 빈 phone/raw_category 보완) 검증."""
    # M-1: 행정·공공시설명 앞 시·군명이 절단되지 않아야 함
    assert (
        normalize_address("여수시외버스터미널 1층", "여수시")
        == "전남광주통합특별시 여수시 여수시외버스터미널 1층"
    )
    assert (
        normalize_address("광양시청 광장 1", "광양시")
        == "전남광주통합특별시 광양시 광양시청 광장 1"
    )
    assert (
        normalize_address("순천시민로 10", "순천시")
        == "전남광주통합특별시 순천시 순천시민로 10"
    )
    assert (
        normalize_address("목포시립도서관", "목포시")
        == "전남광주통합특별시 목포시 목포시립도서관"
    )
    assert (
        normalize_address("목포시장로 5", "목포시")
        == "전남광주통합특별시 목포시 목포시장로 5"
    )
    # 반면 공백이 빠진 행정동/면('순천시외서면')은 정상 분리
    assert (
        normalize_address("순천시외서면 중앙길 1", "순천시")
        == "전남광주통합특별시 순천시 외서면 중앙길 1"
    )

    # L-1: 동일 ID 중복 레코드 병합 시 승자에게 비어 있는 phone/raw_category를 패자에서 보완
    rec_winner = RawStoreRecord(
        source_seq_no=1,
        region="여수",
        name="바다서점",
        raw_category="",
        address="전남광주통합특별시 여수시 중앙로 10",
        official_category_label="교육활동",
        phone=None,
    )
    rec_loser = RawStoreRecord(
        source_seq_no=2,
        region="여수",
        name="바다서점",
        raw_category="서점/문구",
        address="여수시 중앙로 10",
        official_category_label=None,
        phone="061-650-0000",
    )
    merged = normalize_records([rec_winner, rec_loser])
    assert len(merged) == 1
    assert merged[0].category == "EDUCATION"
    assert merged[0].phone == "061-650-0000"
    assert merged[0].raw_category == "서점/문구"


def test_short_sigungu_building_prefix_protection_and_metro_outside_combo():
    """주소 첫 토큰 시·군 약칭 오감지 방어 및 광역접두사+광주5구/타시도 조합 보호를 검증한다."""
    from pipeline.normalizer import normalize_address_with_sigungu

    # 1. 유효한 시·군('순천시')에서 건물명이 타 시·군 약칭('보성', '영광', '장성')과 일치해도 덮어쓰지 않고 주소 보존
    addr1, sg1 = normalize_address_with_sigungu("보성 상가 2층", "순천시")
    assert sg1 == "순천시"
    assert addr1 == "전남광주통합특별시 순천시 보성 상가 2층"

    addr2, sg2 = normalize_address_with_sigungu("영광 아파트 101호", "목포시")
    assert sg2 == "목포시"
    assert addr2 == "전남광주통합특별시 목포시 영광 아파트 101호"

    # 같은 시·군이라도 뒤에 '아파트'/'상가' 등 건물명 접미사가 바로 오면 건물명 훼손 금지
    addr3, sg3 = normalize_address_with_sigungu("보성 아파트 101호", "보성군")
    assert sg3 == "보성군"
    assert addr3 == "전남광주통합특별시 보성군 보성 아파트 101호"

    # 반면 실제 약칭 + 행정구역('목포 산정동 1732')은 정상 보정
    addr4, sg4 = normalize_address_with_sigungu("전감광주통합특별시 목포 산정동 1732", "목포시")
    assert sg4 == "목포시"
    assert addr4 == "전남광주통합특별시 목포시 산정동 1732"

    # 2. 광역 접두사 + 광주 5개 구 / 타 시·도 조합 주소가 전남 시·군 오기입에도 '전남 외'로 보호
    combo_cases = [
        ("담양", "전남광주통합특별시 북구 첨단과기로 235"),
        ("화순", "전남광주통합특별시 동구 문화전당로 38"),
        ("담양", "전남광주통합특별시 광주광역시 북구 첨단과기로 235"),
        ("여수", "전남광주통합특별시 서울특별시 강남구 테헤란로 1"),
    ]
    for wrong_region, raw_addr in combo_cases:
        assert normalize_sigungu(wrong_region, raw_addr) == "전남 외"
        out_addr, out_sg = normalize_address_with_sigungu(raw_addr, "담양군")
        assert out_sg == "전남 외"
        assert out_addr == raw_addr

    # 3. 시·군 약칭 뒤 가운뎃점 도로명('3·1길', '5·18로') 정상 시·군 감지 및 정규화
    assert normalize_sigungu("", "순천 3·1길 10") == "순천시"
    assert (
        normalize_address("순천 3·1길 10", "순천시")
        == "전남광주통합특별시 순천시 3·1길 10"
    )
    assert normalize_sigungu("전남 외", "목포 5·18로 22") == "목포시"

    # 4. '광주시 + 광주 5개 구'는 관외('전남 외')로 보호하되 경기도 광주시('광주시 경충대로')와는 충돌하지 않음
    assert normalize_sigungu("담양", "광주시 북구 용봉로 10") == "전남 외"
    out_gj_addr, out_gj_sg = normalize_address_with_sigungu("광주시 북구 용봉로 10", "담양군")
    assert out_gj_sg == "전남 외"
    assert out_gj_addr == "광주시 북구 용봉로 10"
    assert normalize_sigungu("전남 외", "광주시 경충대로 10") == "전남 외"
