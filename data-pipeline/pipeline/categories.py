"""전남광주통합특별시교육청(jge.go.kr) 공식 12개 사용처 카테고리 및 시·군 정의."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

_ASCII_WORD_RE = re.compile(r"^[A-Za-z0-9]+$")


def _keyword_matches(keyword: str, text: str) -> bool:
    """키워드 매칭: 순수 영문/숫자 약어('IT', 'SRT' 등)는 영문자 단어 경계를 검사해 오분류('Fitness'->IT)를 방지한다."""
    if _ASCII_WORD_RE.match(keyword):
        return bool(
            re.search(
                rf"(?<![A-Za-z]){re.escape(keyword)}(?![A-Za-z])",
                text,
                flags=re.IGNORECASE,
            )
        )
    return keyword.lower() in text.lower()


@dataclass(frozen=True)
class OfficialCategory:
    code: str
    display_name: str
    keywords: tuple[str, ...]


# 홈페이지(jge.go.kr) searchCate1 공식 12개 분류와 1:1 매핑
OFFICIAL_CATEGORIES: tuple[OfficialCategory, ...] = (
    OfficialCategory(
        code="EDUCATION",
        display_name="교육활동",
        keywords=(
            "교육활동",
            "서점",
            "도서",
            "책방",
            "문구",
            "문방구",
            "독서실",
            "스터디카페",
            "교육기자재",
            "과학기자재",
            "학습자재",
            "교구",
            "출판",
        ),
    ),
    OfficialCategory(
        code="CAREER_APTITUDE",
        display_name="진로적성 체험활동",
        keywords=(
            "진로적성",
            "예체능",
            "학원",
            "피아노",
            "음악",
            "미술",
            "태권도",
            "합기도",
            "검도",
            "무용",
            "발레",
            "댄스",
            "웅변",
            "바둑",
            "로봇",
            "코딩",
            "문화센터",
            "상담센터",
            "진로",
            "공부방",
        ),
    ),
    OfficialCategory(
        code="ARTS_EXPERIENCE",
        display_name="예술 체험활동",
        keywords=(
            "예술",
            "영화관",
            "시네마",
            "공연",
            "극장",
            "박물관",
            "미술관",
            "전시",
            "사진관",
            "스튜디오",
            "화방",
            "음반",
            "도서대여",
            "문화/취미",
            "문화취미",
            "만화카페",
        ),
    ),
    OfficialCategory(
        code="OUTDOOR_EXPERIENCE",
        display_name="야외 체험활동",
        keywords=(
            "야외",
            "체험",
            "놀이공원",
            "테마파크",
            "수목원",
            "식물원",
            "동물원",
            "공방",
            "도예",
            "목공",
            "여행",
            "관광",
            "승마",
            "캠프",
            "아쿠아리움",
            "케이블카",
            "유람선",
        ),
    ),
    OfficialCategory(
        code="SPORTS_ACTIVITY",
        display_name="체육활동",
        keywords=(
            "체육활동",
            "수영장",
            "체육관",
            "볼링",
            "테니스",
            "배드민턴",
            "탁구",
            "요가",
            "필라테스",
            "헬스",
            "피트니스",
            "스포츠센터",
            "레포츠",
            "스키",
            "클라이밍",
            "골프연습",
            "스크린골프",
            "축구교실",
            "농구",
            "야구연습",
        ),
    ),
    OfficialCategory(
        code="SPORTS_GOODS",
        display_name="체육용품",
        keywords=(
            "체육용품",
            "스포츠용품",
            "운동용품",
            "골프용품",
            "등산용품",
            "자전거",
            "레저용품",
            "낚시",
            "체육기자재",
        ),
    ),
    OfficialCategory(
        code="MUSICAL_INSTRUMENT",
        display_name="악기구입",
        keywords=(
            "악기구입",
            "악기",
            "피아노판매",
            "통기타",
            "일렉기타",
            "클래식기타",
            "어쿠스틱기타",
            "음향기기",
        ),
    ),
    OfficialCategory(
        code="KIDS_APPAREL",
        display_name="아동복 외",
        keywords=(
            "아동복",
            "유아복",
            "신발",
            "운동화",
            "가방",
            "의류",
            "교복",
            "패션",
        ),
    ),
    OfficialCategory(
        code="OPTICAL",
        display_name="안경점",
        keywords=(
            "안경",
            "콘택트",
            "렌즈",
        ),
    ),
    OfficialCategory(
        code="IT_DEVICES",
        display_name="정보통신기기 외",
        keywords=(
            "정보통신",
            "컴퓨터",
            "노트북",
            "사무용기기",
            "전자기기",
            "가전",
            "휴대폰",
            "태블릿",
            "IT",
        ),
    ),
    OfficialCategory(
        code="ACCOMMODATION",
        display_name="숙박업",
        keywords=(
            "숙박",
            "호텔",
            "리조트",
            "콘도",
            "펜션",
            "캠핑",
            "글램핑",
            "휴양림",
            "민박",
            "모텔",
            "게스트하우스",
        ),
    ),
    OfficialCategory(
        code="TRANSPORTATION",
        display_name="교통수단",
        keywords=(
            "교통수단",
            "철도",
            "기차",
            "코레일",
            "SRT",
            "고속버스",
            "시외버스",
            "항공",
            "여객선",
            "선박",
            "터미널",
        ),
    ),
)

OTHER_CATEGORY = OfficialCategory(code="OTHER", display_name="기타", keywords=())

CATEGORY_BY_CODE: dict[str, OfficialCategory] = {
    c.code: c for c in OFFICIAL_CATEGORIES
}
CATEGORY_BY_CODE[OTHER_CATEGORY.code] = OTHER_CATEGORY

CATEGORY_BY_DISPLAY_NAME: dict[str, OfficialCategory] = {
    c.display_name.replace(" ", ""): c for c in OFFICIAL_CATEGORIES
}

# 전남 22개 시·군 약칭 -> 공식 시·군명 매핑 + 전남 외
JEONNAM_SIGUNGU_ALIAS: dict[str, str] = {
    "목포": "목포시",
    "목포시": "목포시",
    "여수": "여수시",
    "여수시": "여수시",
    "순천": "순천시",
    "순천시": "순천시",
    "나주": "나주시",
    "나주시": "나주시",
    "광양": "광양시",
    "광양시": "광양시",
    "담양": "담양군",
    "담양군": "담양군",
    "곡성": "곡성군",
    "곡성군": "곡성군",
    "구례": "구례군",
    "구례군": "구례군",
    "고흥": "고흥군",
    "고흥군": "고흥군",
    "보성": "보성군",
    "보성군": "보성군",
    "화순": "화순군",
    "화순군": "화순군",
    "장흥": "장흥군",
    "장흥군": "장흥군",
    "강진": "강진군",
    "강진군": "강진군",
    "해남": "해남군",
    "해남군": "해남군",
    "영암": "영암군",
    "영암군": "영암군",
    "무안": "무안군",
    "무안군": "무안군",
    "함평": "함평군",
    "함평군": "함평군",
    "영광": "영광군",
    "영광군": "영광군",
    "장성": "장성군",
    "장성군": "장성군",
    "완도": "완도군",
    "완도군": "완도군",
    "진도": "진도군",
    "진도군": "진도군",
    "신안": "신안군",
    "신안군": "신안군",
    "전남 외": "전남 외",
    "전남외": "전남 외",
    "기타": "전남 외",
    "관외": "전남 외",
}

JEONNAM_22_SIGUNGU: tuple[str, ...] = (
    "목포시",
    "여수시",
    "순천시",
    "나주시",
    "광양시",
    "담양군",
    "곡성군",
    "구례군",
    "고흥군",
    "보성군",
    "화순군",
    "장흥군",
    "강진군",
    "해남군",
    "영암군",
    "무안군",
    "함평군",
    "영광군",
    "장성군",
    "완도군",
    "진도군",
    "신안군",
)


# 체육용품/악기/안경 등 구체적 키워드를 우선 검사하기 위한 공통 우선순위
_CATEGORY_PRIORITY_ORDER: tuple[str, ...] = (
    "OPTICAL",
    "MUSICAL_INSTRUMENT",
    "SPORTS_GOODS",
    "IT_DEVICES",
    "KIDS_APPAREL",
    "ACCOMMODATION",
    "TRANSPORTATION",
    "EDUCATION",
    "SPORTS_ACTIVITY",
    "OUTDOOR_EXPERIENCE",
    "ARTS_EXPERIENCE",
    "CAREER_APTITUDE",
)


def _match_category_keywords(text: str) -> Optional[str]:
    """복합 예외('도서대여') 및 공통 우선순위로 텍스트에서 공식 카테고리 코드를 판별한다."""
    compact = text.replace(" ", "")
    # 짧은 상위 키워드('도서' 등)에 가려지지 않도록 복합 예외 키워드를 선행 검사
    if "도서대여" in compact:
        return "ARTS_EXPERIENCE"
    for code in _CATEGORY_PRIORITY_ORDER:
        category = CATEGORY_BY_CODE[code]
        if any(_keyword_matches(kw, text) for kw in category.keywords):
            return category.code
    return None


def resolve_category_code(
    official_label: Optional[str] = None,
    raw_category: Optional[str] = None,
) -> str:
    """공식 searchCate1 라벨을 1차 우선 사용하고, 없을 경우 세부 업종명으로 공식 12개 코드를 판별한다."""
    if official_label:
        cleaned = official_label.strip()
        if cleaned in CATEGORY_BY_CODE:
            return cleaned
        compact = cleaned.replace(" ", "")
        if compact in CATEGORY_BY_DISPLAY_NAME:
            return CATEGORY_BY_DISPLAY_NAME[compact].code
        matched = _match_category_keywords(cleaned)
        if matched is not None:
            return matched

    if raw_category:
        cleaned_raw = raw_category.strip()
        compact_raw = cleaned_raw.replace(" ", "")
        if compact_raw in CATEGORY_BY_DISPLAY_NAME:
            return CATEGORY_BY_DISPLAY_NAME[compact_raw].code
        matched = _match_category_keywords(cleaned_raw)
        if matched is not None:
            return matched

    return OTHER_CATEGORY.code
