package com.darkkaiser.jeonnamedumap.data.local

import androidx.room.Database
import androidx.room.RoomDatabase
import com.darkkaiser.jeonnamedumap.data.local.dao.StoreDao
import com.darkkaiser.jeonnamedumap.data.local.dao.UserActivityDao
import com.darkkaiser.jeonnamedumap.data.local.entity.BookmarkEntity
import com.darkkaiser.jeonnamedumap.data.local.entity.RecentSearchEntity
import com.darkkaiser.jeonnamedumap.data.local.entity.StoreEntity

@Database(
    entities = [
        StoreEntity::class,
        BookmarkEntity::class,
        RecentSearchEntity::class,
    ],
    version = 1,
    exportSchema = true,
)
abstract class AppDatabase : RoomDatabase() {
    abstract fun storeDao(): StoreDao
    abstract fun userActivityDao(): UserActivityDao
}
