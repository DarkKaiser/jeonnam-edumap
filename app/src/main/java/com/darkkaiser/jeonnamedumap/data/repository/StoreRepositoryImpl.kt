package com.darkkaiser.jeonnamedumap.data.repository

import com.darkkaiser.jeonnamedumap.data.local.dao.StoreDao
import com.darkkaiser.jeonnamedumap.data.local.dao.UserActivityDao
import com.darkkaiser.jeonnamedumap.data.local.entity.StoreEntity
import com.darkkaiser.jeonnamedumap.data.local.entity.StoreNoteEntity
import com.darkkaiser.jeonnamedumap.domain.model.DatasetStats
import com.darkkaiser.jeonnamedumap.domain.model.GeoBounds
import com.darkkaiser.jeonnamedumap.domain.model.JeonnamSigungu
import com.darkkaiser.jeonnamedumap.domain.model.SigunguAggregate
import com.darkkaiser.jeonnamedumap.domain.model.Store
import com.darkkaiser.jeonnamedumap.domain.model.StoreCategory
import com.darkkaiser.jeonnamedumap.domain.repository.StoreRepository
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.flow.map
import kotlin.math.cos
import javax.inject.Inject
import javax.inject.Singleton

@OptIn(ExperimentalCoroutinesApi::class)
@Singleton
class StoreRepositoryImpl @Inject constructor(
    private val storeDao: StoreDao,
    private val userActivityDao: UserActivityDao,
) : StoreRepository {

    private fun bookmarkIdsParam(ids: Set<String>): List<String> =
        if (ids.isEmpty()) EMPTY_ID_PLACEHOLDER else ids.take(MAX_SQL_IN_PARAMS)

    override fun observeStoresInBounds(
        bounds: GeoBounds,
        query: String,
        categories: Set<StoreCategory>,
        sigungu: String?,
        onlyBookmarked: Boolean,
    ): Flow<List<Store>> {
        val normalizedQuery = StoreEntity.normalizeSearchText(query)
        val hasCategoryFilter = if (categories.isNotEmpty()) 1 else 0
        val categoryCodes = if (categories.isNotEmpty()) categories.map { it.code } else EMPTY_CATEGORY_PLACEHOLDER
        val bookmarkedIdsFlow = observeBookmarkedIds()
        val storesFlow = if (onlyBookmarked) {
            bookmarkedIdsFlow.flatMapLatest { ids ->
                if (ids.isEmpty()) {
                    flowOf(emptyList())
                } else {
                    storeDao.observeStoresInBounds(
                        minLat = bounds.minLat,
                        maxLat = bounds.maxLat,
                        minLng = bounds.minLng,
                        maxLng = bounds.maxLng,
                        normalizedQuery = normalizedQuery,
                        hasCategoryFilter = hasCategoryFilter,
                        categories = categoryCodes,
                        sigungu = sigungu,
                        onlyBookmarked = 1,
                        bookmarkedIds = bookmarkIdsParam(ids),
                    )
                }
            }
        } else {
            storeDao.observeStoresInBounds(
                minLat = bounds.minLat,
                maxLat = bounds.maxLat,
                minLng = bounds.minLng,
                maxLng = bounds.maxLng,
                normalizedQuery = normalizedQuery,
                hasCategoryFilter = hasCategoryFilter,
                categories = categoryCodes,
                sigungu = sigungu,
                onlyBookmarked = 0,
                bookmarkedIds = EMPTY_ID_PLACEHOLDER,
            )
        }
        return combine(storesFlow, bookmarkedIdsFlow) { entities, bookmarkedIds ->
            entities.map { entity -> entity.toDomain(isBookmarked = entity.id in bookmarkedIds) }
        }
    }

    override fun observeSigunguCounts(
        bounds: GeoBounds,
        query: String,
        categories: Set<StoreCategory>,
        sigungu: String?,
        onlyBookmarked: Boolean,
    ): Flow<List<SigunguAggregate>> {
        val normalizedQuery = StoreEntity.normalizeSearchText(query)
        val hasCategoryFilter = if (categories.isNotEmpty()) 1 else 0
        val categoryCodes = if (categories.isNotEmpty()) categories.map { it.code } else EMPTY_CATEGORY_PLACEHOLDER
        val rowsFlow = if (onlyBookmarked) {
            observeBookmarkedIds().flatMapLatest { ids ->
                if (ids.isEmpty()) {
                    flowOf(emptyList())
                } else {
                    storeDao.observeSigunguCounts(
                        minLat = bounds.minLat,
                        maxLat = bounds.maxLat,
                        minLng = bounds.minLng,
                        maxLng = bounds.maxLng,
                        normalizedQuery = normalizedQuery,
                        hasCategoryFilter = hasCategoryFilter,
                        categories = categoryCodes,
                        sigungu = sigungu,
                        onlyBookmarked = 1,
                        bookmarkedIds = bookmarkIdsParam(ids),
                    )
                }
            }
        } else {
            storeDao.observeSigunguCounts(
                minLat = bounds.minLat,
                maxLat = bounds.maxLat,
                minLng = bounds.minLng,
                maxLng = bounds.maxLng,
                normalizedQuery = normalizedQuery,
                hasCategoryFilter = hasCategoryFilter,
                categories = categoryCodes,
                sigungu = sigungu,
                onlyBookmarked = 0,
                bookmarkedIds = EMPTY_ID_PLACEHOLDER,
            )
        }
        return rowsFlow.map { rows ->
            rows.mapNotNull { row ->
                val region = JeonnamSigungu.findByName(row.sigungu)
                val lat = region?.centerLat ?: return@mapNotNull null
                val lng = region.centerLng ?: return@mapNotNull null
                SigunguAggregate(
                    sigungu = row.sigungu,
                    count = row.count,
                    centerLat = lat,
                    centerLng = lng,
                )
            }
        }
    }

    override fun searchAllStores(
        query: String,
        categories: Set<StoreCategory>,
        sigungu: String?,
        onlyBookmarked: Boolean,
        limit: Int,
        sortByDistance: Boolean,
        userLat: Double?,
        userLng: Double?,
        onlyUngeocoded: Boolean,
    ): Flow<List<Store>> {
        val normalizedQuery = StoreEntity.normalizeSearchText(query)
        val hasCategoryFilter = if (categories.isNotEmpty()) 1 else 0
        val categoryCodes = if (categories.isNotEmpty()) categories.map { it.code } else EMPTY_CATEGORY_PLACEHOLDER
        val useDistanceSort = sortByDistance && userLat != null && userLng != null
        val cosLatSq = if (useDistanceSort) {
            val c = cos(Math.toRadians(userLat!!))
            c * c
        } else {
            0.6742
        }
        val bookmarkedIdsFlow = observeBookmarkedIds()
        val storesFlow = if (onlyBookmarked) {
            bookmarkedIdsFlow.flatMapLatest { ids ->
                if (ids.isEmpty()) {
                    flowOf(emptyList())
                } else {
                    storeDao.searchAllStores(
                        normalizedQuery = normalizedQuery,
                        hasCategoryFilter = hasCategoryFilter,
                        categories = categoryCodes,
                        sigungu = sigungu,
                        onlyBookmarked = 1,
                        bookmarkedIds = bookmarkIdsParam(ids),
                        limit = limit,
                        sortByDistance = if (useDistanceSort) 1 else 0,
                        userLat = if (useDistanceSort) userLat else null,
                        userLng = if (useDistanceSort) userLng else null,
                        cosLatSq = cosLatSq,
                        onlyUngeocoded = if (onlyUngeocoded) 1 else 0,
                    )
                }
            }
        } else {
            storeDao.searchAllStores(
                normalizedQuery = normalizedQuery,
                hasCategoryFilter = hasCategoryFilter,
                categories = categoryCodes,
                sigungu = sigungu,
                onlyBookmarked = 0,
                bookmarkedIds = EMPTY_ID_PLACEHOLDER,
                limit = limit,
                sortByDistance = if (useDistanceSort) 1 else 0,
                userLat = if (useDistanceSort) userLat else null,
                userLng = if (useDistanceSort) userLng else null,
                cosLatSq = cosLatSq,
                onlyUngeocoded = if (onlyUngeocoded) 1 else 0,
            )
        }
        return combine(storesFlow, bookmarkedIdsFlow) { entities, bookmarkedIds ->
            entities.map { entity -> entity.toDomain(isBookmarked = entity.id in bookmarkedIds) }
        }
    }

    override fun observeUngeocodedCount(
        query: String,
        categories: Set<StoreCategory>,
        sigungu: String?,
        onlyBookmarked: Boolean,
    ): Flow<Int> {
        val normalizedQuery = StoreEntity.normalizeSearchText(query)
        val hasCategoryFilter = if (categories.isNotEmpty()) 1 else 0
        val categoryCodes = if (categories.isNotEmpty()) categories.map { it.code } else EMPTY_CATEGORY_PLACEHOLDER
        return if (onlyBookmarked) {
            observeBookmarkedIds().flatMapLatest { ids ->
                if (ids.isEmpty()) {
                    flowOf(0)
                } else {
                    storeDao.observeUngeocodedCount(
                        normalizedQuery = normalizedQuery,
                        hasCategoryFilter = hasCategoryFilter,
                        categories = categoryCodes,
                        sigungu = sigungu,
                        onlyBookmarked = 1,
                        bookmarkedIds = bookmarkIdsParam(ids),
                    )
                }
            }
        } else {
            storeDao.observeUngeocodedCount(
                normalizedQuery = normalizedQuery,
                hasCategoryFilter = hasCategoryFilter,
                categories = categoryCodes,
                sigungu = sigungu,
                onlyBookmarked = 0,
                bookmarkedIds = EMPTY_ID_PLACEHOLDER,
            )
        }
    }

    companion object {
        private val EMPTY_CATEGORY_PLACEHOLDER = listOf("")
        private val EMPTY_ID_PLACEHOLDER = listOf("")
        private const val MAX_SQL_IN_PARAMS = 900
        private const val SAME_BUILDING_COORD_DELTA = 0.00001
    }

    override fun observeDatasetStats(): Flow<DatasetStats> {
        return storeDao.observeStoreStats().map { row ->
            DatasetStats(
                totalCount = row.totalCount,
                geocodedCount = row.geocodedCount,
                ungeocodedCount = (row.totalCount - row.geocodedCount).coerceAtLeast(0),
            )
        }
    }

    override fun observeAllSigunguCounts(): Flow<Map<String, Int>> {
        return storeDao.observeAllSigunguTotals().map { rows ->
            rows.associate { it.sigungu to it.count }
        }
    }

    override fun observeCategoryCounts(sigungu: String?): Flow<Map<StoreCategory, Int>> {
        return storeDao.observeCategoryCountsBySigungu(sigungu).map { rows ->
            buildMap {
                rows.forEach { row ->
                    val category = StoreCategory.fromCode(row.category)
                    put(category, (get(category) ?: 0) + row.count)
                }
            }
        }
    }

    override fun observeSameBuildingStores(latitude: Double, longitude: Double): Flow<List<Store>> {
        val delta = SAME_BUILDING_COORD_DELTA
        return combine(
            storeDao.observeStoresAtSameLocation(
                minLat = latitude - delta,
                maxLat = latitude + delta,
                minLng = longitude - delta,
                maxLng = longitude + delta,
            ),
            observeBookmarkedIds(),
        ) { entities, bookmarkedIds ->
            entities.map { entity -> entity.toDomain(isBookmarked = entity.id in bookmarkedIds) }
        }
    }

    override fun observeBookmarkedIds(): Flow<Set<String>> {
        return userActivityDao.observeBookmarkedIds().map { it.toSet() }
    }

    override suspend fun toggleBookmark(storeId: String) {
        userActivityDao.toggleBookmark(storeId)
    }

    override fun observeStoreNote(storeId: String): Flow<String> {
        return userActivityDao.observeStoreNote(storeId).map { it.orEmpty() }
    }

    override fun observeAllStoreNotes(): Flow<Map<String, String>> {
        return userActivityDao.observeAllStoreNotes().map { list ->
            list.associate { it.storeId to it.note }
        }
    }

    override fun observeNotedStores(): Flow<List<Store>> {
        return userActivityDao.observeAllStoreNotes().flatMapLatest { notes ->
            val orderedIds = notes.map { it.storeId }
            if (orderedIds.isEmpty()) {
                flowOf(emptyList())
            } else {
                combine(
                    storeDao.observeStoresByIds(orderedIds.take(MAX_SQL_IN_PARAMS)),
                    observeBookmarkedIds(),
                ) { entities, bookmarkedIds ->
                    val byId = entities.associateBy { it.id }
                    orderedIds.mapNotNull { id ->
                        byId[id]?.toDomain(isBookmarked = id in bookmarkedIds)
                    }
                }
            }
        }
    }

    override fun observeStoresByIds(ids: List<String>): Flow<List<Store>> {
        if (ids.isEmpty()) return kotlinx.coroutines.flow.flowOf(emptyList())
        return combine(
            storeDao.observeStoresByIds(ids),
            observeBookmarkedIds(),
        ) { entities, bookmarkedIds ->
            val byId = entities.associateBy { it.id }
            ids.mapNotNull { id ->
                byId[id]?.toDomain(isBookmarked = id in bookmarkedIds)
            }
        }
    }

    override suspend fun saveStoreNote(storeId: String, note: String) {
        val trimmed = note.trim()
        if (trimmed.isEmpty()) {
            userActivityDao.deleteStoreNote(storeId)
        } else {
            userActivityDao.upsertStoreNote(StoreNoteEntity(storeId = storeId, note = trimmed))
        }
    }

    override fun observeRecentSearches(): Flow<List<String>> {
        return userActivityDao.observeRecentSearches()
    }

    override suspend fun saveRecentSearch(query: String) {
        userActivityDao.saveRecentSearch(query)
    }

    override suspend fun deleteRecentSearch(query: String) {
        userActivityDao.deleteRecentSearch(query)
    }

    override suspend fun clearRecentSearches() {
        userActivityDao.clearRecentSearches()
    }
}
