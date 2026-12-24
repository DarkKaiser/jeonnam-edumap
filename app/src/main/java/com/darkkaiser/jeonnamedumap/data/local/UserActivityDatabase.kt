package com.darkkaiser.jeonnamedumap.data.local

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.util.Log
import androidx.room.Database
import androidx.room.RoomDatabase
import androidx.sqlite.db.SupportSQLiteDatabase
import com.darkkaiser.jeonnamedumap.data.local.dao.UserActivityDao
import com.darkkaiser.jeonnamedumap.data.local.entity.BookmarkEntity
import com.darkkaiser.jeonnamedumap.data.local.entity.RecentSearchEntity
import com.darkkaiser.jeonnamedumap.data.local.entity.StoreNoteEntity

/**
 * Auto Backup 및 기기 이전(Device Transfer) 대상에 포함되는 경량 사용자 활동 전용 DB.
 * 대용량 재동기화 가능 매장 DB(`jeonnam_edumap.db`)와 물리적으로 분리해
 * 즐겨찾기·개인 메모·최근 검색어가 기기 변경/재설치 시에도 유실되지 않도록 보호한다.
 */
@Database(
    entities = [
        BookmarkEntity::class,
        RecentSearchEntity::class,
        StoreNoteEntity::class,
    ],
    version = 1,
    exportSchema = true,
)
abstract class UserActivityDatabase : RoomDatabase() {
    abstract fun userActivityDao(): UserActivityDao

    companion object {
        const val DB_NAME = "user_activity.db"
        private const val LEGACY_DB_NAME = "jeonnam_edumap.db"
        private const val PREFS_NAME = "user_activity_migration_prefs"
        private const val KEY_MIGRATED_FROM_LEGACY = "migrated_from_legacy_db_v1"
        private const val TAG = "UserActivityDatabase"

        /**
         * 기존 단일 DB(`jeonnam_edumap.db`)에 저장되어 있던 사용자 활동 데이터를
         * 최초 1회 안전하게 `user_activity.db`로 복사한다.
         */
        fun migrateLegacyDataIfNeeded(
            context: Context,
            targetDb: SupportSQLiteDatabase,
        ) {
            val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            if (prefs.getBoolean(KEY_MIGRATED_FROM_LEGACY, false)) return

            val legacyFile = context.getDatabasePath(LEGACY_DB_NAME)
            if (!legacyFile.exists()) {
                prefs.edit().putBoolean(KEY_MIGRATED_FROM_LEGACY, true).apply()
                return
            }

            runCatching {
                SQLiteDatabase.openDatabase(
                    legacyFile.absolutePath,
                    null,
                    SQLiteDatabase.OPEN_READWRITE,
                ).use { legacyDb ->
                    // AppDatabase 초기화·쓰기와 동시 실행될 때 SQLITE_BUSY로 이관이 실패하지 않도록 대기 시간을 부여한다.
                    legacyDb.rawQuery("PRAGMA busy_timeout = 3000", null).use { it.moveToFirst() }
                    targetDb.beginTransaction()
                    try {
                        copyBookmarks(legacyDb, targetDb)
                        copyRecentSearches(legacyDb, targetDb)
                        copyStoreNotes(legacyDb, targetDb)
                        targetDb.setTransactionSuccessful()
                    } finally {
                        targetDb.endTransaction()
                    }
                }
                prefs.edit().putBoolean(KEY_MIGRATED_FROM_LEGACY, true).apply()
            }.onFailure { error ->
                Log.w(TAG, "기존 사용자 데이터 이관 중 오류 발생 (다음 실행 시 재시도)", error)
            }
        }

        private fun hasTable(db: SQLiteDatabase, tableName: String): Boolean {
            return db.rawQuery(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ? LIMIT 1",
                arrayOf(tableName),
            ).use { cursor ->
                cursor.moveToFirst()
            }
        }

        private fun copyBookmarks(legacyDb: SQLiteDatabase, targetDb: SupportSQLiteDatabase) {
            if (!hasTable(legacyDb, "bookmarks")) return
            legacyDb.rawQuery("SELECT storeId, createdAt FROM bookmarks", null).use { cursor ->
                val storeIdIdx = cursor.getColumnIndexOrThrow("storeId")
                val createdAtIdx = cursor.getColumnIndexOrThrow("createdAt")
                while (cursor.moveToNext()) {
                    val values = ContentValues(2).apply {
                        put("storeId", cursor.getString(storeIdIdx))
                        put("createdAt", cursor.getLong(createdAtIdx))
                    }
                    targetDb.insert("bookmarks", SQLiteDatabase.CONFLICT_IGNORE, values)
                }
            }
        }

        private fun copyRecentSearches(legacyDb: SQLiteDatabase, targetDb: SupportSQLiteDatabase) {
            if (!hasTable(legacyDb, "recent_searches")) return
            legacyDb.rawQuery("SELECT `query`, searchedAt FROM recent_searches", null).use { cursor ->
                val queryIdx = cursor.getColumnIndexOrThrow("query")
                val searchedAtIdx = cursor.getColumnIndexOrThrow("searchedAt")
                while (cursor.moveToNext()) {
                    val values = ContentValues(2).apply {
                        put("query", cursor.getString(queryIdx))
                        put("searchedAt", cursor.getLong(searchedAtIdx))
                    }
                    targetDb.insert("recent_searches", SQLiteDatabase.CONFLICT_IGNORE, values)
                }
            }
        }

        private fun copyStoreNotes(legacyDb: SQLiteDatabase, targetDb: SupportSQLiteDatabase) {
            if (!hasTable(legacyDb, "store_notes")) return
            legacyDb.rawQuery("SELECT storeId, note, updatedAt FROM store_notes", null).use { cursor ->
                val storeIdIdx = cursor.getColumnIndexOrThrow("storeId")
                val noteIdx = cursor.getColumnIndexOrThrow("note")
                val updatedAtIdx = cursor.getColumnIndexOrThrow("updatedAt")
                while (cursor.moveToNext()) {
                    val values = ContentValues(3).apply {
                        put("storeId", cursor.getString(storeIdIdx))
                        put("note", cursor.getString(noteIdx))
                        put("updatedAt", cursor.getLong(updatedAtIdx))
                    }
                    targetDb.insert("store_notes", SQLiteDatabase.CONFLICT_IGNORE, values)
                }
            }
        }
    }
}
