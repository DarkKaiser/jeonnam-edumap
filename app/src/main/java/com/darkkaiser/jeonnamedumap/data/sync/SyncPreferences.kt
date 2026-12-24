package com.darkkaiser.jeonnamedumap.data.sync

import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.emptyPreferences
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.longPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.catch
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import java.io.IOException
import javax.inject.Inject
import javax.inject.Singleton

interface SyncMetadataStore {
    val metadataFlow: Flow<SyncMetadata>
    suspend fun readMetadata(): SyncMetadata
    suspend fun updateMetadata(metadata: SyncMetadata)
}

@Singleton
class DataStoreSyncMetadataStore @Inject constructor(
    private val dataStore: DataStore<Preferences>,
) : SyncMetadataStore {

    private val safeData: Flow<Preferences> = dataStore.data.catch { e ->
        if (e is IOException) emit(emptyPreferences()) else throw e
    }

    override val metadataFlow: Flow<SyncMetadata> = safeData.map { prefs ->
        SyncMetadata(
            version = prefs[KEY_VERSION].orEmpty(),
            lastSyncedAtMillis = prefs[KEY_LAST_SYNCED_AT] ?: 0L,
            dataSource = prefs[KEY_DATA_SOURCE] ?: "SEED",
            totalCount = prefs[KEY_TOTAL_COUNT] ?: 0,
            geocodedCount = prefs[KEY_GEOCODED_COUNT] ?: 0,
            manifestEtag = prefs[KEY_MANIFEST_ETAG].orEmpty(),
        )
    }

    override suspend fun readMetadata(): SyncMetadata = metadataFlow.first()

    override suspend fun updateMetadata(metadata: SyncMetadata) {
        dataStore.edit { prefs ->
            prefs[KEY_VERSION] = metadata.version
            prefs[KEY_LAST_SYNCED_AT] = metadata.lastSyncedAtMillis
            prefs[KEY_DATA_SOURCE] = metadata.dataSource
            prefs[KEY_TOTAL_COUNT] = metadata.totalCount
            prefs[KEY_GEOCODED_COUNT] = metadata.geocodedCount
            prefs[KEY_MANIFEST_ETAG] = metadata.manifestEtag
        }
    }

    companion object {
        private val KEY_VERSION = stringPreferencesKey("sync_version")
        private val KEY_LAST_SYNCED_AT = longPreferencesKey("sync_last_synced_at")
        private val KEY_DATA_SOURCE = stringPreferencesKey("sync_data_source")
        private val KEY_TOTAL_COUNT = intPreferencesKey("sync_total_count")
        private val KEY_GEOCODED_COUNT = intPreferencesKey("sync_geocoded_count")
        private val KEY_MANIFEST_ETAG = stringPreferencesKey("sync_manifest_etag")
    }
}
