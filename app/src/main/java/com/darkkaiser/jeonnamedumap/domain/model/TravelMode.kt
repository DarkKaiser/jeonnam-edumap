package com.darkkaiser.jeonnamedumap.domain.model

/**
 * 외부 지도 앱(네이버지도·카카오맵) 길찾기 실행 시 사용하는 이동수단.
 */
enum class TravelMode(
    val code: String,
    val label: String,
    val naverPath: String,
    val kakaoBy: String,
) {
    CAR(
        code = "CAR",
        label = "자동차",
        naverPath = "car",
        kakaoBy = "CAR",
    ),
    PUBLIC_TRANSIT(
        code = "PUBLIC_TRANSIT",
        label = "대중교통",
        naverPath = "public",
        kakaoBy = "PUBLICTRANSIT",
    ),
    WALK(
        code = "WALK",
        label = "도보",
        naverPath = "walk",
        kakaoBy = "FOOT",
    );

    companion object {
        fun fromCode(code: String?): TravelMode {
            if (code.isNullOrBlank()) return CAR
            return entries.firstOrNull { it.code.equals(code.trim(), ignoreCase = true) } ?: CAR
        }
    }
}
