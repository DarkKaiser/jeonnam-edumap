package com.darkkaiser.jeonnamedumap.domain.model

data class SigunguRegion(
    val name: String,
    val centerLat: Double?,
    val centerLng: Double?,
    val defaultZoom: Double = 12.5,
)

object JeonnamSigungu {
    const val OUTSIDE_JEONNAM = "전남 외"

    // 기본 시작 좌표: 전남 무안군 남악(구 전남교육청 중심)
    const val DEFAULT_LAT = 34.8161
    const val DEFAULT_LNG = 126.4629
    const val DEFAULT_ZOOM = 13.0

    val regions: List<SigunguRegion> = listOf(
        SigunguRegion("목포시", 34.8118, 126.3922, 13.0),
        SigunguRegion("여수시", 34.7604, 127.6622, 12.5),
        SigunguRegion("순천시", 34.9506, 127.4872, 12.5),
        SigunguRegion("나주시", 35.0158, 126.7108, 12.5),
        SigunguRegion("광양시", 34.9407, 127.6959, 12.5),
        SigunguRegion("담양군", 35.3211, 126.9882, 12.0),
        SigunguRegion("곡성군", 35.2820, 127.2919, 12.0),
        SigunguRegion("구례군", 35.2025, 127.4626, 12.0),
        SigunguRegion("고흥군", 34.6047, 127.2755, 11.8),
        SigunguRegion("보성군", 34.7714, 127.0802, 12.0),
        SigunguRegion("화순군", 35.0645, 126.9866, 12.0),
        SigunguRegion("장흥군", 34.6816, 126.9069, 12.0),
        SigunguRegion("강진군", 34.6421, 126.7672, 12.0),
        SigunguRegion("해남군", 34.5735, 126.5989, 11.8),
        SigunguRegion("영암군", 34.8002, 126.6968, 12.0),
        SigunguRegion("무안군", 34.9904, 126.4817, 12.2),
        SigunguRegion("함평군", 35.0659, 126.5166, 12.0),
        SigunguRegion("영광군", 35.2772, 126.5120, 12.0),
        SigunguRegion("장성군", 35.3019, 126.7849, 12.0),
        SigunguRegion("완도군", 34.3110, 126.7550, 11.8),
        SigunguRegion("진도군", 34.4868, 126.2634, 11.8),
        SigunguRegion("신안군", 34.8336, 126.3513, 11.5),
        SigunguRegion(OUTSIDE_JEONNAM, null, null, 9.0),
    )

    private val byName: Map<String, SigunguRegion> = regions.associateBy { it.name }

    fun findByName(name: String): SigunguRegion? = byName[name]
}
