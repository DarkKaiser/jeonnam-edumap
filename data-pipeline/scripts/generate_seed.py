"""안드로이드 앱 초기 오프라인 실행용 대표 시드 데이터(assets/seed_stores.json) 생성기."""

from __future__ import annotations

import json
import math
from pathlib import Path

from pipeline.categories import OFFICIAL_CATEGORIES
from pipeline.normalizer import OFFICIAL_METRO_PREFIX, NormalizedStore, generate_stable_id

# 전남 22개 시·군 중심 좌표 및 대표 도로명
SIGUNGU_SEEDS: list[tuple[str, float, float, str, int]] = [
    ("목포시", 34.8118, 126.3922, "원산로", 16),
    ("여수시", 34.7604, 127.6622, "망마로", 16),
    ("순천시", 34.9506, 127.4872, "연향번영길", 16),
    ("나주시", 35.0158, 126.7108, "교육길", 14),
    ("광양시", 34.9407, 127.6959, "중마중앙로", 14),
    ("무안군", 34.8161, 126.4629, "남악로", 14),
    ("담양군", 35.3211, 126.9882, "추성로", 9),
    ("곡성군", 35.2820, 127.2919, "곡성로", 8),
    ("구례군", 35.2025, 127.4626, "봉성로", 8),
    ("고흥군", 34.6047, 127.2755, "고흥로", 9),
    ("보성군", 34.7714, 127.0802, "중앙로", 8),
    ("화순군", 35.0645, 126.9866, "광덕로", 10),
    ("장흥군", 34.6816, 126.9069, "중앙로", 8),
    ("강진군", 34.6421, 126.7672, "영랑로", 8),
    ("해남군", 34.5735, 126.5989, "해남읍 중앙1로", 10),
    ("영암군", 34.8002, 126.6968, "영암로", 9),
    ("함평군", 35.0659, 126.5166, "중앙길", 8),
    ("영광군", 35.2772, 126.5120, "옥당로", 9),
    ("장성군", 35.3019, 126.7849, "영천로", 8),
    ("완도군", 34.3110, 126.7550, "해변공원로", 9),
    ("진도군", 34.4868, 126.2634, "남동1길", 8),
    ("신안군", 34.8336, 126.3513, "압해로", 8),
]

CATEGORY_TEMPLATES: list[tuple[str, str, str]] = [
    ("EDUCATION", "서점/문방구", "{short}꿈나무서점"),
    ("CAREER_APTITUDE", "예체능계 학원", "{short}하늘피아노미술학원"),
    ("ARTS_EXPERIENCE", "문화/취미 기타", "{short}청소년문화영화관"),
    ("OUTDOOR_EXPERIENCE", "체험/공방", "{short}도예목공체험공방"),
    ("SPORTS_ACTIVITY", "체육시설", "{short}공생수영스포츠센터"),
    ("SPORTS_GOODS", "스포츠용품점", "{short}드림스포츠용품"),
    ("MUSICAL_INSTRUMENT", "악기판매점", "{short}하모니악기백화점"),
    ("KIDS_APPAREL", "아동복 및 유아복", "{short}아이사랑아동복"),
    ("OPTICAL", "안경점", "{short}밝은눈안경원"),
    ("IT_DEVICES", "정보통신기기", "{short}스마트학습기기센터"),
    ("ACCOMMODATION", "숙박업소", "{short}자연휴양펜션"),
    ("TRANSPORTATION", "대중교통/터미널", "{short}종합버스터미널"),
]

# 동일 건물(동일 좌표) 묶음 핀 테스트용 학원가 상가 레코드
SAME_BUILDING_SAMPLES: list[tuple[str, str, str, str, str, float, float]] = [
    ("무안군", "남악에듀프라자 서점", "EDUCATION", "서점", "전남광주통합특별시 무안군 삼향읍 남악3로 82 1층", 34.81650, 126.46340),
    ("무안군", "남악에듀프라자 피아노학원", "CAREER_APTITUDE", "예체능계 학원", "전남광주통합특별시 무안군 삼향읍 남악3로 82 3층", 34.81650, 126.46340),
    ("무안군", "남악에듀프라자 미술공방", "ARTS_EXPERIENCE", "화방/미술", "전남광주통합특별시 무안군 삼향읍 남악3로 82 4층", 34.81650, 126.46340),
    ("여수시", "학동드림타워 스포츠용품", "SPORTS_GOODS", "스포츠용품점", "전남광주통합특별시 여수시 망마로 61 1층", 34.75681, 127.66124),
    ("여수시", "학동드림타워 태권도장", "CAREER_APTITUDE", "예체능계 학원", "전남광주통합특별시 여수시 망마로 61 2층", 34.75681, 127.66124),
    ("여수시", "학동드림타워 안경원", "OPTICAL", "안경점", "전남광주통합특별시 여수시 망마로 61 1층 102호", 34.75681, 127.66124),
    ("순천시", "연향캠퍼스빌딩 독서실", "EDUCATION", "독서실", "전남광주통합특별시 순천시 연향번영길 45 3층", 34.94820, 127.51510),
    ("순천시", "연향캠퍼스빌딩 악기점", "MUSICAL_INSTRUMENT", "악기판매점", "전남광주통합특별시 순천시 연향번영길 45 1층", 34.94820, 127.51510),
    ("목포시", "하당교육타워 문구백화점", "EDUCATION", "문방구", "전남광주통합특별시 목포시 원산로 69번길 28 1층", 34.80540, 126.42180),
    ("목포시", "하당교육타워 바이올린학원", "CAREER_APTITUDE", "예체능계 학원", "전남광주통합특별시 목포시 원산로 69번길 28 4층", 34.80540, 126.42180),
]

# '전남 외' 및 위치 미확인(온라인 예매처 등) 테스트용 레코드
OUTSIDE_AND_UNGEOCODED: list[tuple[str, str, str, str, str, float | None, float | None]] = [
    ("전남 외", "예스24 티켓(공연·전시)", "ARTS_EXPERIENCE", "온라인 예매처", "온라인 지정 예매처 (공연·전시 한정)", None, None),
    ("전남 외", "티켓링크(스포츠 관람)", "SPORTS_ACTIVITY", "온라인 예매처", "온라인 지정 예매처 (스포츠 관람 한정)", None, None),
    ("전남 외", "코레일(한국철도공사)", "TRANSPORTATION", "철도", "전국 철도역 및 온라인 승차권 예매", None, None),
    ("전남 외", "국립광주과학관", "OUTDOOR_EXPERIENCE", "과학관/체험", "전남광주통합특별시 북구 첨단과기로 235", 35.22912, 126.84395),
    ("전남 외", "국립아시아문화전당", "ARTS_EXPERIENCE", "문화/전시", "전남광주통합특별시 동구 문화전당로 38", 35.14681, 126.92034),
]


def generate_seed_stores() -> list[NormalizedStore]:
    assert len(OFFICIAL_CATEGORIES) == 12
    stores: list[NormalizedStore] = []
    seq_no = 11257

    # 1. 동일 건물 묶음 샘플
    for sigungu, name, cat_code, raw_cat, address, lat, lng in SAME_BUILDING_SAMPLES:
        stores.append(
            NormalizedStore(
                id=generate_stable_id(sigungu, name, address),
                source_seq_no=seq_no,
                name=name,
                category=cat_code,
                raw_category=raw_cat,
                sigungu=sigungu,
                address=address,
                phone=None,
                latitude=lat,
                longitude=lng,
            )
        )
        seq_no -= 1

    # 2. 전남 외 및 좌표 미정 샘플
    for sigungu, name, cat_code, raw_cat, address, lat, lng in OUTSIDE_AND_UNGEOCODED:
        stores.append(
            NormalizedStore(
                id=generate_stable_id(sigungu, name, address),
                source_seq_no=seq_no,
                name=name,
                category=cat_code,
                raw_category=raw_cat,
                sigungu=sigungu,
                address=address,
                phone=None,
                latitude=lat,
                longitude=lng,
            )
        )
        seq_no -= 1

    # 3. 전남 22개 시·군 전역 분포 시드 (공식 12개 카테고리 골고루 포함)
    for region_idx, (sigungu, base_lat, base_lng, road, count) in enumerate(SIGUNGU_SEEDS):
        short = sigungu[:-1]
        for i in range(count):
            cat_code, raw_cat, name_tpl = CATEGORY_TEMPLATES[(region_idx + i) % len(CATEGORY_TEMPLATES)]
            angle = (i * 2.399963) + region_idx * 0.4
            radius = 0.004 + (i % 6) * 0.0045
            lat = round(base_lat + math.sin(angle) * radius, 5)
            lng = round(base_lng + math.cos(angle) * radius * 1.15, 5)
            bldg_no = 10 + i * 7
            suffix = "" if i < len(CATEGORY_TEMPLATES) else f" {i - len(CATEGORY_TEMPLATES) + 2}호점"
            name = f"{name_tpl.format(short=short)}{suffix}"
            address = f"{OFFICIAL_METRO_PREFIX} {sigungu} {road} {bldg_no} 1층"
            stores.append(
                NormalizedStore(
                    id=generate_stable_id(sigungu, name, address),
                    source_seq_no=seq_no,
                    name=name,
                    category=cat_code,
                    raw_category=raw_cat,
                    sigungu=sigungu,
                    address=address,
                    phone=None,
                    latitude=lat,
                    longitude=lng,
                )
            )
            seq_no -= 1

    return stores


def main() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    target = repo_root / "app" / "src" / "main" / "assets" / "seed_stores.json"
    stores = generate_seed_stores()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps([s.to_dict() for s in stores], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Generated {len(stores)} seed stores -> {target}")


if __name__ == "__main__":
    main()
