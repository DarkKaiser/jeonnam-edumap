package com.darkkaiser.jeonnamedumap.domain.repository

import com.darkkaiser.jeonnamedumap.domain.model.DatasetStats
import com.darkkaiser.jeonnamedumap.domain.model.GeoBounds
import com.darkkaiser.jeonnamedumap.domain.model.SigunguAggregate
import com.darkkaiser.jeonnamedumap.domain.model.Store
import com.darkkaiser.jeonnamedumap.domain.model.StoreCategory
import kotlinx.coroutines.flow.Flow

interface StoreRepository {
    fun observeStoresInBounds(
        bounds: GeoBounds,
        query: String,
        categories: Set<StoreCategory>,
        sigungu: String?,
        onlyBookmarked: Boolean,
    ): Flow<List<Store>>

    fun observeSigunguCounts(
        bounds: GeoBounds,
        query: String,
        categories: Set<StoreCategory>,
        sigungu: String?,
        onlyBookmarked: Boolean,
    ): Flow<List<SigunguAggregate>>

    fun searchAllStores(
        query: String,
        categories: Set<StoreCategory>,
        sigungu: String?,
        onlyBookmarked: Boolean,
        limit: Int = 200,
        sortByDistance: Boolean = false,
        userLat: Double? = null,
        userLng: Double? = null,
        onlyUngeocoded: Boolean = false,
    ): Flow<List<Store>>

    fun observeUngeocodedCount(
        query: String,
        categories: Set<StoreCategory>,
        sigungu: String?,
        onlyBookmarked: Boolean,
    ): Flow<Int>

    fun observeDatasetStats(): Flow<DatasetStats>

    fun observeAllSigunguCounts(): Flow<Map<String, Int>>

    fun observeCategoryCounts(sigungu: String?): Flow<Map<StoreCategory, Int>>

    fun observeSameBuildingStores(latitude: Double, longitude: Double): Flow<List<Store>>

    fun observeBookmarkedIds(): Flow<Set<String>>

    suspend fun toggleBookmark(storeId: String)

    fun observeStoreNote(storeId: String): Flow<String>

    fun observeAllStoreNotes(): Flow<Map<String, String>>

    fun observeNotedStores(): Flow<List<Store>>

    fun observeStoresByIds(ids: List<String>): Flow<List<Store>>

    suspend fun saveStoreNote(storeId: String, note: String)

    fun observeRecentSearches(): Flow<List<String>>

    suspend fun saveRecentSearch(query: String)

    suspend fun deleteRecentSearch(query: String)

    suspend fun clearRecentSearches()
}
