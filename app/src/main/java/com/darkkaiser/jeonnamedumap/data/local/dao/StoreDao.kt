package com.darkkaiser.jeonnamedumap.data.local.dao

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Transaction
import com.darkkaiser.jeonnamedumap.data.local.entity.StoreEntity
import kotlinx.coroutines.flow.Flow

data class SigunguCountRow(
    val sigungu: String,
    val count: Int,
)

data class CategoryCountRow(
    val category: String,
    val count: Int,
)

data class StoreStatsRow(
    val totalCount: Int,
    val geocodedCount: Int,
)

@Dao
interface StoreDao {

    @Query(
        """
        SELECT s.* FROM stores s
        LEFT JOIN bookmarks b ON s.id = b.storeId
        WHERE s.latitude IS NOT NULL AND s.longitude IS NOT NULL
          AND s.latitude BETWEEN :minLat AND :maxLat
          AND s.longitude BETWEEN :minLng AND :maxLng
          AND (:normalizedQuery = '' OR s.searchIndex LIKE '%' || :normalizedQuery || '%')
          AND (:hasCategoryFilter = 0 OR s.category IN (:categories))
          AND (:sigungu IS NULL OR s.sigungu = :sigungu)
          AND (:onlyBookmarked = 0 OR b.storeId IS NOT NULL)
        ORDER BY s.name ASC
        """
    )
    fun observeStoresInBounds(
        minLat: Double,
        maxLat: Double,
        minLng: Double,
        maxLng: Double,
        normalizedQuery: String,
        hasCategoryFilter: Int,
        categories: List<String>,
        sigungu: String?,
        onlyBookmarked: Int,
    ): Flow<List<StoreEntity>>

    @Query(
        """
        SELECT s.sigungu AS sigungu, COUNT(*) AS count FROM stores s
        LEFT JOIN bookmarks b ON s.id = b.storeId
        WHERE s.latitude IS NOT NULL AND s.longitude IS NOT NULL
          AND s.latitude BETWEEN :minLat AND :maxLat
          AND s.longitude BETWEEN :minLng AND :maxLng
          AND (:normalizedQuery = '' OR s.searchIndex LIKE '%' || :normalizedQuery || '%')
          AND (:hasCategoryFilter = 0 OR s.category IN (:categories))
          AND (:sigungu IS NULL OR s.sigungu = :sigungu)
          AND (:onlyBookmarked = 0 OR b.storeId IS NOT NULL)
        GROUP BY s.sigungu
        ORDER BY count DESC
        """
    )
    fun observeSigunguCounts(
        minLat: Double,
        maxLat: Double,
        minLng: Double,
        maxLng: Double,
        normalizedQuery: String,
        hasCategoryFilter: Int,
        categories: List<String>,
        sigungu: String?,
        onlyBookmarked: Int,
    ): Flow<List<SigunguCountRow>>

    @Query(
        """
        SELECT s.* FROM stores s
        LEFT JOIN bookmarks b ON s.id = b.storeId
        WHERE (:normalizedQuery = '' OR s.searchIndex LIKE '%' || :normalizedQuery || '%')
          AND (:hasCategoryFilter = 0 OR s.category IN (:categories))
          AND (:sigungu IS NULL OR s.sigungu = :sigungu)
          AND (:onlyBookmarked = 0 OR b.storeId IS NOT NULL)
          AND (:onlyUngeocoded = 0 OR (s.latitude IS NULL OR s.longitude IS NULL))
        ORDER BY CASE WHEN s.latitude IS NOT NULL AND s.longitude IS NOT NULL THEN 0 ELSE 1 END,
                 CASE WHEN :sortByDistance = 1 AND :userLat IS NOT NULL AND :userLng IS NOT NULL AND s.latitude IS NOT NULL AND s.longitude IS NOT NULL
                      THEN ((s.latitude - :userLat) * (s.latitude - :userLat))
                         + ((s.longitude - :userLng) * (s.longitude - :userLng) * :cosLatSq)
                      ELSE 0.0
                 END ASC,
                 s.name ASC
        LIMIT :limit
        """
    )
    fun searchAllStores(
        normalizedQuery: String,
        hasCategoryFilter: Int,
        categories: List<String>,
        sigungu: String?,
        onlyBookmarked: Int,
        limit: Int = 200,
        sortByDistance: Int = 0,
        userLat: Double? = null,
        userLng: Double? = null,
        cosLatSq: Double = 0.6742,
        onlyUngeocoded: Int = 0,
    ): Flow<List<StoreEntity>>

    @Query(
        """
        SELECT COUNT(*) FROM stores s
        LEFT JOIN bookmarks b ON s.id = b.storeId
        WHERE (:normalizedQuery = '' OR s.searchIndex LIKE '%' || :normalizedQuery || '%')
          AND (:hasCategoryFilter = 0 OR s.category IN (:categories))
          AND (:sigungu IS NULL OR s.sigungu = :sigungu)
          AND (:onlyBookmarked = 0 OR b.storeId IS NOT NULL)
          AND (s.latitude IS NULL OR s.longitude IS NULL)
        """
    )
    fun observeUngeocodedCount(
        normalizedQuery: String,
        hasCategoryFilter: Int,
        categories: List<String>,
        sigungu: String?,
        onlyBookmarked: Int,
    ): Flow<Int>

    @Query(
        """
        SELECT COUNT(*) AS totalCount,
               COALESCE(SUM(CASE WHEN latitude IS NOT NULL AND longitude IS NOT NULL THEN 1 ELSE 0 END), 0) AS geocodedCount
        FROM stores
        """
    )
    fun observeStoreStats(): Flow<StoreStatsRow>

    @Query(
        """
        SELECT sigungu AS sigungu, COUNT(*) AS count
        FROM stores
        GROUP BY sigungu
        """
    )
    fun observeAllSigunguTotals(): Flow<List<SigunguCountRow>>

    @Query(
        """
        SELECT category AS category, COUNT(*) AS count
        FROM stores
        WHERE (:sigungu IS NULL OR sigungu = :sigungu)
        GROUP BY category
        """
    )
    fun observeCategoryCountsBySigungu(sigungu: String?): Flow<List<CategoryCountRow>>

    @Query(
        """
        SELECT * FROM stores
        WHERE latitude IS NOT NULL AND longitude IS NOT NULL
          AND latitude BETWEEN :minLat AND :maxLat
          AND longitude BETWEEN :minLng AND :maxLng
        ORDER BY name ASC
        """
    )
    fun observeStoresAtSameLocation(
        minLat: Double,
        maxLat: Double,
        minLng: Double,
        maxLng: Double,
    ): Flow<List<StoreEntity>>

    @Query(
        """
        SELECT s.* FROM stores s
        INNER JOIN store_notes n ON s.id = n.storeId
        ORDER BY n.updatedAt DESC
        """
    )
    fun observeNotedStores(): Flow<List<StoreEntity>>

    @Query("SELECT * FROM stores WHERE id IN (:ids)")
    fun observeStoresByIds(ids: List<String>): Flow<List<StoreEntity>>

    @Query("SELECT COUNT(*) FROM stores")
    suspend fun countAll(): Int

    @Query("DELETE FROM stores")
    suspend fun deleteAll()

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertAll(stores: List<StoreEntity>)

    @Transaction
    suspend fun replaceAllStores(stores: List<StoreEntity>) {
        deleteAll()
        stores.chunked(500).forEach { chunk ->
            insertAll(chunk)
        }
    }
}
