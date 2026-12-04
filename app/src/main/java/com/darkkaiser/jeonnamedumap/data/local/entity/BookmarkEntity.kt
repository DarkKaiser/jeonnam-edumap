package com.darkkaiser.jeonnamedumap.data.local.entity

import androidx.room.Entity
import androidx.room.PrimaryKey

@Entity(tableName = "bookmarks")
data class BookmarkEntity(
    @PrimaryKey val storeId: String,
    val createdAt: Long = System.currentTimeMillis(),
)
