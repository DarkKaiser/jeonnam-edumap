package com.darkkaiser.jeonnamedumap.data.local.dao

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import androidx.room.Transaction
import com.darkkaiser.jeonnamedumap.data.local.entity.BookmarkEntity
import com.darkkaiser.jeonnamedumap.data.local.entity.RecentSearchEntity
import com.darkkaiser.jeonnamedumap.data.local.entity.StoreNoteEntity
import kotlinx.coroutines.flow.Flow

@Dao
interface UserActivityDao {

    @Query("SELECT storeId FROM bookmarks ORDER BY createdAt DESC")
    fun observeBookmarkedIds(): Flow<List<String>>

    @Query("SELECT EXISTS(SELECT 1 FROM bookmarks WHERE storeId = :storeId)")
    suspend fun isBookmarked(storeId: String): Boolean

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertBookmark(bookmark: BookmarkEntity)

    @Query("DELETE FROM bookmarks WHERE storeId = :storeId")
    suspend fun deleteBookmark(storeId: String)

    @Transaction
    suspend fun toggleBookmark(storeId: String) {
        if (isBookmarked(storeId)) {
            deleteBookmark(storeId)
        } else {
            insertBookmark(BookmarkEntity(storeId = storeId))
        }
    }

    @Query("SELECT `query` FROM recent_searches ORDER BY searchedAt DESC LIMIT 15")
    fun observeRecentSearches(): Flow<List<String>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertRecentSearch(entity: RecentSearchEntity)

    @Query(
        """
        DELETE FROM recent_searches
        WHERE `query` NOT IN (
            SELECT `query` FROM recent_searches ORDER BY searchedAt DESC LIMIT 15
        )
        """
    )
    suspend fun trimRecentSearches()

    @Transaction
    suspend fun saveRecentSearch(query: String) {
        val trimmed = query.trim()
        if (trimmed.isEmpty()) return
        upsertRecentSearch(RecentSearchEntity(query = trimmed))
        trimRecentSearches()
    }

    @Query("DELETE FROM recent_searches WHERE `query` = :query")
    suspend fun deleteRecentSearch(query: String)

    @Query("DELETE FROM recent_searches")
    suspend fun clearRecentSearches()

    @Query("SELECT note FROM store_notes WHERE storeId = :storeId LIMIT 1")
    fun observeStoreNote(storeId: String): Flow<String?>

    @Query("SELECT * FROM store_notes ORDER BY updatedAt DESC")
    fun observeAllStoreNotes(): Flow<List<StoreNoteEntity>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertStoreNote(entity: StoreNoteEntity)

    @Query("DELETE FROM store_notes WHERE storeId = :storeId")
    suspend fun deleteStoreNote(storeId: String)
}
