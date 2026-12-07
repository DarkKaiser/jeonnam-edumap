package com.darkkaiser.jeonnamedumap.domain.model

/**
 * 전남광주통합특별시교육청(jge.go.kr) searchCate1 12개 분류와 1:1 일치하는 카테고리.
 */
enum class StoreCategory(
    val code: String,
    val displayName: String,
    val shortLabel: String,
    val colorArgb: Long,
    val darkColorArgb: Long,
) {
    EDUCATION(
        code = "EDUCATION",
        displayName = "교육활동",
        shortLabel = "교육활동",
        colorArgb = 0xFF1D4ED8,
        darkColorArgb = 0xFF93C5FD,
    ),
    CAREER_APTITUDE(
        code = "CAREER_APTITUDE",
        displayName = "진로적성 체험활동",
        shortLabel = "진로적성",
        colorArgb = 0xFF4338CA,
        darkColorArgb = 0xFFA5B4FC,
    ),
    ARTS_EXPERIENCE(
        code = "ARTS_EXPERIENCE",
        displayName = "예술 체험활동",
        shortLabel = "예술체험",
        colorArgb = 0xFF7E22CE,
        darkColorArgb = 0xFFD8B4FE,
    ),
    OUTDOOR_EXPERIENCE(
        code = "OUTDOOR_EXPERIENCE",
        displayName = "야외 체험활동",
        shortLabel = "야외체험",
        colorArgb = 0xFF047857,
        darkColorArgb = 0xFF6EE7B7,
    ),
    SPORTS_ACTIVITY(
        code = "SPORTS_ACTIVITY",
        displayName = "체육활동",
        shortLabel = "체육활동",
        colorArgb = 0xFF0F766E,
        darkColorArgb = 0xFF5EEAD4,
    ),
    SPORTS_GOODS(
        code = "SPORTS_GOODS",
        displayName = "체육용품",
        shortLabel = "체육용품",
        colorArgb = 0xFF0369A1,
        darkColorArgb = 0xFF7DD3FC,
    ),
    MUSICAL_INSTRUMENT(
        code = "MUSICAL_INSTRUMENT",
        displayName = "악기구입",
        shortLabel = "악기구입",
        colorArgb = 0xFF6D28D9,
        darkColorArgb = 0xFFC4B5FD,
    ),
    KIDS_APPAREL(
        code = "KIDS_APPAREL",
        displayName = "아동복 외",
        shortLabel = "아동복 외",
        colorArgb = 0xFFC2410C,
        darkColorArgb = 0xFFFDBA74,
    ),
    OPTICAL(
        code = "OPTICAL",
        displayName = "안경점",
        shortLabel = "안경점",
        colorArgb = 0xFFB45309,
        darkColorArgb = 0xFFFCD34D,
    ),
    IT_DEVICES(
        code = "IT_DEVICES",
        displayName = "정보통신기기 외",
        shortLabel = "정보통신기기",
        colorArgb = 0xFF334155,
        darkColorArgb = 0xFFCBD5E1,
    ),
    ACCOMMODATION(
        code = "ACCOMMODATION",
        displayName = "숙박업",
        shortLabel = "숙박업",
        colorArgb = 0xFF92400E,
        darkColorArgb = 0xFFFDE68A,
    ),
    TRANSPORTATION(
        code = "TRANSPORTATION",
        displayName = "교통수단",
        shortLabel = "교통수단",
        colorArgb = 0xFFBE123C,
        darkColorArgb = 0xFFFDA4AF,
    ),
    OTHER(
        code = "OTHER",
        displayName = "기타",
        shortLabel = "기타",
        colorArgb = 0xFF475569,
        darkColorArgb = 0xFFCBD5E1,
    );

    companion object {
        val officialCategories: List<StoreCategory> = entries.filter { it != OTHER }

        fun fromCode(code: String?): StoreCategory {
            if (code.isNullOrBlank()) return OTHER
            return entries.firstOrNull { it.code.equals(code.trim(), ignoreCase = true) } ?: OTHER
        }
    }
}

data class Store(
    val id: String,
    val sourceSeqNo: Int,
    val name: String,
    val category: StoreCategory,
    val rawCategory: String,
    val sigungu: String,
    val address: String,
    val phone: String?,
    val latitude: Double?,
    val longitude: Double?,
    val isBookmarked: Boolean = false,
    val distanceMeters: Double? = null,
) {
    val hasLocation: Boolean
        get() = latitude != null && longitude != null
}

data class SigunguAggregate(
    val sigungu: String,
    val count: Int,
    val centerLat: Double,
    val centerLng: Double,
)

data class GeoBounds(
    val minLat: Double,
    val maxLat: Double,
    val minLng: Double,
    val maxLng: Double,
) {
    companion object {
        val JEONNAM_DEFAULT = GeoBounds(
            minLat = 33.8,
            maxLat = 35.6,
            minLng = 125.0,
            maxLng = 128.0,
        )
    }
}

enum class SortOption(val label: String) {
    DISTANCE("가까운 순"),
    NAME("이름 순"),
}

enum class MapDisplayMode(val badgeLabel: String) {
    SIGUNGU_BADGE("시·군별 보기"),
    CLUSTER("클러스터 보기"),
    INDIVIDUAL_PIN("상세 핀 보기"),
}

enum class MapVisualStyle(
    val code: String,
    val label: String,
) {
    NORMAL("NORMAL", "지도뷰"),
    SKYVIEW("SKYVIEW", "스카이뷰");

    companion object {
        fun fromCode(code: String?): MapVisualStyle {
            if (code.isNullOrBlank()) return NORMAL
            return entries.firstOrNull { it.code.equals(code.trim(), ignoreCase = true) } ?: NORMAL
        }
    }
}

data class SameLocationGroup(
    val key: String,
    val latitude: Double,
    val longitude: Double,
    val stores: List<Store>,
) {
    val isMultiStore: Boolean
        get() = stores.size > 1

    val primaryStore: Store
        get() = stores.first()
}

data class DatasetStats(
    val totalCount: Int = 0,
    val geocodedCount: Int = 0,
    val ungeocodedCount: Int = 0,
)

data class LatLngPoint(
    val latitude: Double,
    val longitude: Double,
)
