package com.darkkaiser.jeonnamedumap.data.sync

import com.darkkaiser.jeonnamedumap.data.local.entity.StoreEntity
import com.darkkaiser.jeonnamedumap.domain.model.StoreCategory
import kotlinx.serialization.Serializable

@Serializable
data class RemoteManifestDto(
    val schemaVersion: Int = 1,
    val version: String,
    val generatedAt: String = "",
    val maxSeqNo: Int = 0,
    val totalCount: Int = 0,
    val geocodedCount: Int = 0,
    val ungeocodedCount: Int = 0,
    val dataFile: String = "stores.json.gz",
    val sha256: String = "",
)

@Serializable
data class StoreJsonDto(
    val id: String,
    val sourceSeqNo: Int = 0,
    val name: String,
    val category: String = "OTHER",
    val rawCategory: String = "",
    val sigungu: String,
    val address: String,
    val phone: String? = null,
    val latitude: Double? = null,
    val longitude: Double? = null,
) {
    fun toEntity(): StoreEntity {
        val resolvedCategory = StoreCategory.fromCode(category)
        return StoreEntity(
            id = id,
            sourceSeqNo = sourceSeqNo,
            name = name,
            category = resolvedCategory.code,
            rawCategory = rawCategory,
            sigungu = sigungu,
            address = address,
            phone = phone?.takeIf { it.isNotBlank() },
            latitude = latitude,
            longitude = longitude,
            searchIndex = StoreEntity.buildSearchIndex(
                name = name,
                category = resolvedCategory,
                rawCategory = rawCategory,
                sigungu = sigungu,
                address = address,
            ),
        )
    }
}

data class SyncMetadata(
    val version: String = "",
    val lastSyncedAtMillis: Long = 0L,
    val dataSource: String = "SEED",
    val totalCount: Int = 0,
    val geocodedCount: Int = 0,
    val manifestEtag: String = "",
)

sealed interface SyncResult {
    data class SeedLoaded(val count: Int) : SyncResult
    data object SkippedNotConfigured : SyncResult
    data class UpToDate(val version: String) : SyncResult
    data class Updated(
        val version: String,
        val totalCount: Int,
        val geocodedCount: Int,
    ) : SyncResult

    data class Failed(val message: String) : SyncResult
}

enum class SyncStage {
    PREPARING,
    SEEDING,
    CHECKING_MANIFEST,
    DOWNLOADING,
    VERIFYING,
    SAVING,
    COMPLETED,
}

data class SyncProgress(
    val stage: SyncStage = SyncStage.PREPARING,
    val progress: Float = 0f,
    val message: String = "앱 데이터를 준비하는 중...",
    val isIndeterminate: Boolean = false,
    val downloadedBytes: Long = 0L,
    val totalBytes: Long = -1L,
)
