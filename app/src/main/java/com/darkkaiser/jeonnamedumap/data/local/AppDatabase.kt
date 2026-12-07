package com.darkkaiser.jeonnamedumap.data.local

import androidx.room.Database
import androidx.room.RoomDatabase
import androidx.room.migration.Migration
import androidx.sqlite.db.SupportSQLiteDatabase
import com.darkkaiser.jeonnamedumap.data.local.dao.StoreDao
import com.darkkaiser.jeonnamedumap.data.local.dao.UserActivityDao
import com.darkkaiser.jeonnamedumap.data.local.entity.BookmarkEntity
import com.darkkaiser.jeonnamedumap.data.local.entity.RecentSearchEntity
import com.darkkaiser.jeonnamedumap.data.local.entity.StoreEntity
import com.darkkaiser.jeonnamedumap.data.local.entity.StoreNoteEntity

@Database(
    entities = [
        StoreEntity::class,
        BookmarkEntity::class,
        RecentSearchEntity::class,
        StoreNoteEntity::class,
    ],
    version = 2,
    exportSchema = true,
)
abstract class AppDatabase : RoomDatabase() {
    abstract fun storeDao(): StoreDao
    abstract fun userActivityDao(): UserActivityDao

    companion object {
        val MIGRATION_1_2 = object : Migration(1, 2) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL(
                    """
                    CREATE TABLE IF NOT EXISTS `store_notes` (
                        `storeId` TEXT NOT NULL,
                        `note` TEXT NOT NULL,
                        `updatedAt` INTEGER NOT NULL,
                        PRIMARY KEY(`storeId`)
                    )
                    """.trimIndent(),
                )
            }
        }
    }
}
