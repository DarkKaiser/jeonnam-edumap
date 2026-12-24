package com.darkkaiser.jeonnamedumap.data.preferences

import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.emptyPreferences
import androidx.datastore.preferences.core.stringPreferencesKey
import com.darkkaiser.jeonnamedumap.domain.model.AppThemeMode
import com.darkkaiser.jeonnamedumap.domain.model.ExternalMapPreference
import com.darkkaiser.jeonnamedumap.domain.model.MapVisualStyle
import com.darkkaiser.jeonnamedumap.domain.model.TravelMode
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.catch
import kotlinx.coroutines.flow.map
import java.io.IOException
import javax.inject.Inject
import javax.inject.Singleton

interface AppPreferencesStore {
    val externalMapPreferenceFlow: Flow<ExternalMapPreference>
    val appThemeModeFlow: Flow<AppThemeMode>
    val mapVisualStyleFlow: Flow<MapVisualStyle>
    val travelModeFlow: Flow<TravelMode>
    val recentViewedStoreIdsFlow: Flow<List<String>>
    val defaultSigunguFlow: Flow<String?>
    suspend fun setExternalMapPreference(preference: ExternalMapPreference)
    suspend fun setAppThemeMode(mode: AppThemeMode)
    suspend fun setMapVisualStyle(style: MapVisualStyle)
    suspend fun setTravelMode(mode: TravelMode)
    suspend fun setDefaultSigungu(sigungu: String?)
    suspend fun recordRecentViewedStore(storeId: String)
    suspend fun restoreRecentViewedStores(storeIds: List<String>)
    suspend fun clearRecentViewedStores()
}

@Singleton
class DataStoreAppPreferencesStore @Inject constructor(
    private val dataStore: DataStore<Preferences>,
) : AppPreferencesStore {

    private val safeData: Flow<Preferences> = dataStore.data.catch { e ->
        if (e is IOException) emit(emptyPreferences()) else throw e
    }

    override val externalMapPreferenceFlow: Flow<ExternalMapPreference> = safeData.map { prefs ->
        ExternalMapPreference.fromCode(prefs[KEY_EXTERNAL_MAP_PREFERENCE])
    }

    override val appThemeModeFlow: Flow<AppThemeMode> = safeData.map { prefs ->
        AppThemeMode.fromCode(prefs[KEY_APP_THEME_MODE])
    }

    override val mapVisualStyleFlow: Flow<MapVisualStyle> = safeData.map { prefs ->
        MapVisualStyle.fromCode(prefs[KEY_MAP_VISUAL_STYLE])
    }

    override val travelModeFlow: Flow<TravelMode> = safeData.map { prefs ->
        TravelMode.fromCode(prefs[KEY_TRAVEL_MODE])
    }

    override val recentViewedStoreIdsFlow: Flow<List<String>> = safeData.map { prefs ->
        parseStoreIdList(prefs[KEY_RECENT_VIEWED_STORE_IDS])
    }

    override val defaultSigunguFlow: Flow<String?> = safeData.map { prefs ->
        prefs[KEY_DEFAULT_SIGUNGU]?.trim()?.takeIf { it.isNotEmpty() }
    }

    override suspend fun setExternalMapPreference(preference: ExternalMapPreference) {
        dataStore.edit { prefs ->
            prefs[KEY_EXTERNAL_MAP_PREFERENCE] = preference.code
        }
    }

    override suspend fun setAppThemeMode(mode: AppThemeMode) {
        dataStore.edit { prefs ->
            prefs[KEY_APP_THEME_MODE] = mode.code
        }
    }

    override suspend fun setMapVisualStyle(style: MapVisualStyle) {
        dataStore.edit { prefs ->
            prefs[KEY_MAP_VISUAL_STYLE] = style.code
        }
    }

    override suspend fun setTravelMode(mode: TravelMode) {
        dataStore.edit { prefs ->
            prefs[KEY_TRAVEL_MODE] = mode.code
        }
    }

    override suspend fun setDefaultSigungu(sigungu: String?) {
        val cleaned = sigungu?.trim()?.takeIf { it.isNotEmpty() }
        dataStore.edit { prefs ->
            if (cleaned == null) {
                prefs.remove(KEY_DEFAULT_SIGUNGU)
            } else {
                prefs[KEY_DEFAULT_SIGUNGU] = cleaned
            }
        }
    }

    override suspend fun recordRecentViewedStore(storeId: String) {
        val trimmed = storeId.trim()
        if (trimmed.isEmpty()) return
        dataStore.edit { prefs ->
            val current = parseStoreIdList(prefs[KEY_RECENT_VIEWED_STORE_IDS])
            val updated = (listOf(trimmed) + current.filterNot { it == trimmed }).take(MAX_RECENT_VIEWED)
            prefs[KEY_RECENT_VIEWED_STORE_IDS] = updated.joinToString(ID_SEPARATOR)
        }
    }

    override suspend fun restoreRecentViewedStores(storeIds: List<String>) {
        val cleaned = storeIds.map { it.trim() }.filter { it.isNotEmpty() }.distinct().take(MAX_RECENT_VIEWED)
        dataStore.edit { prefs ->
            if (cleaned.isEmpty()) {
                prefs.remove(KEY_RECENT_VIEWED_STORE_IDS)
            } else {
                prefs[KEY_RECENT_VIEWED_STORE_IDS] = cleaned.joinToString(ID_SEPARATOR)
            }
        }
    }

    override suspend fun clearRecentViewedStores() {
        dataStore.edit { prefs ->
            prefs.remove(KEY_RECENT_VIEWED_STORE_IDS)
        }
    }

    private fun parseStoreIdList(raw: String?): List<String> {
        if (raw.isNullOrBlank()) return emptyList()
        return raw.split(ID_SEPARATOR).map { it.trim() }.filter { it.isNotEmpty() }.distinct().take(MAX_RECENT_VIEWED)
    }

    companion object {
        private const val MAX_RECENT_VIEWED = 10
        private const val ID_SEPARATOR = "|"
        private val KEY_EXTERNAL_MAP_PREFERENCE = stringPreferencesKey("pref_external_map")
        private val KEY_APP_THEME_MODE = stringPreferencesKey("pref_app_theme_mode")
        private val KEY_MAP_VISUAL_STYLE = stringPreferencesKey("pref_map_visual_style")
        private val KEY_TRAVEL_MODE = stringPreferencesKey("pref_travel_mode")
        private val KEY_RECENT_VIEWED_STORE_IDS = stringPreferencesKey("pref_recent_viewed_store_ids")
        private val KEY_DEFAULT_SIGUNGU = stringPreferencesKey("pref_default_sigungu")
    }
}
