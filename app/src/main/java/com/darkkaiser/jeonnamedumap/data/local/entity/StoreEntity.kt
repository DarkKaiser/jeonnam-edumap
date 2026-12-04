package com.darkkaiser.jeonnamedumap.data.local.entity

import androidx.room.Entity
import androidx.room.Index
import androidx.room.PrimaryKey
import com.darkkaiser.jeonnamedumap.domain.model.Store
import com.darkkaiser.jeonnamedumap.domain.model.StoreCategory

@Entity(
    tableName = "stores",
    indices = [
        Index(value = ["latitude", "longitude"]),
        Index(value = ["sigungu", "category"]),
        Index(value = ["sourceSeqNo"]),
    ],
)
data class StoreEntity(
    @PrimaryKey val id: String,
    val sourceSeqNo: Int,
    val name: String,
    val category: String,
    val rawCategory: String,
    val sigungu: String,
    val address: String,
    val phone: String?,
    val latitude: Double?,
    val longitude: Double?,
    val searchIndex: String,
) {
    fun toDomain(isBookmarked: Boolean = false): Store = Store(
        id = id,
        sourceSeqNo = sourceSeqNo,
        name = name,
        category = StoreCategory.fromCode(category),
        rawCategory = rawCategory,
        sigungu = sigungu,
        address = address,
        phone = phone,
        latitude = latitude,
        longitude = longitude,
        isBookmarked = isBookmarked,
    )

    companion object {
        private val NON_ALNUM_KR = Regex("[^0-9a-zA-Z가-힣]")

        fun normalizeSearchText(raw: String): String {
            return NON_ALNUM_KR.replace(raw.trim(), "").lowercase()
        }

        fun buildSearchIndex(
            name: String,
            category: StoreCategory,
            rawCategory: String,
            sigungu: String,
            address: String,
        ): String {
            return normalizeSearchText("$name ${category.displayName} $rawCategory $sigungu $address")
        }
    }
}
