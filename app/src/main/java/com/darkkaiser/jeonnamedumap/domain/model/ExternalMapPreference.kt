package com.darkkaiser.jeonnamedumap.domain.model

/**
 * 사용처 상세 화면에서 외부 지도(길찾기·매장 정보 검색) 버튼 노출 방식을 결정하는 사용자 설정.
 */
enum class ExternalMapPreference(
    val code: String,
    val label: String,
    val shortLabel: String,
    val description: String,
) {
    BOTH(
        code = "BOTH",
        label = "네이버지도 + 카카오맵 모두 표시",
        shortLabel = "모두 표시",
        description = "길찾기와 매장 검색에 네이버·카카오 버튼을 모두 표시합니다.",
    ),
    NAVER(
        code = "NAVER",
        label = "네이버지도만 사용",
        shortLabel = "네이버지도",
        description = "네이버지도 길찾기와 네이버 검색 버튼만 표시합니다.",
    ),
    KAKAO(
        code = "KAKAO",
        label = "카카오맵만 사용",
        shortLabel = "카카오맵",
        description = "카카오맵 길찾기와 카카오 검색 버튼만 표시합니다.",
    );

    val showNaver: Boolean
        get() = this == BOTH || this == NAVER

    val showKakao: Boolean
        get() = this == BOTH || this == KAKAO

    companion object {
        fun fromCode(code: String?): ExternalMapPreference {
            if (code.isNullOrBlank()) return BOTH
            return entries.firstOrNull { it.code.equals(code.trim(), ignoreCase = true) } ?: BOTH
        }
    }
}
