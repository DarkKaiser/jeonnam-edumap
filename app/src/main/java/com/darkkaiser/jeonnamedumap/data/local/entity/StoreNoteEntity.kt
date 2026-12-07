package com.darkkaiser.jeonnamedumap.data.local.entity

import androidx.room.Entity
import androidx.room.PrimaryKey

@Entity(tableName = "store_notes")
data class StoreNoteEntity(
    @PrimaryKey val storeId: String,
    val note: String,
    val updatedAt: Long = System.currentTimeMillis(),
)
