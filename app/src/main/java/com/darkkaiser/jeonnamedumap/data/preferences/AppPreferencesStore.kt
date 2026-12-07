package com.darkkaiser.jeonnamedumap.data.preferences

import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import com.darkkaiser.jeonnamedumap.domain.model.AppThemeMode
import com.darkkaiser.jeonnamedumap.domain.model.ExternalMapPreference
import com.darkkaiser.jeonnamedumap.domain.model.MapVisualStyle
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import javax.inject.Inject
import javax.inject.Singleton

interface AppPreferencesStore {
    val externalMapPreferenceFlow: Flow<ExternalMapPreference>
    val appThemeModeFlow: Flow<AppThemeMode>
    val mapVisualStyleFlow: Flow<MapVisualStyle>
    suspend fun setExternalMapPreference(preference: ExternalMapPreference)
    suspend fun setAppThemeMode(mode: AppThemeMode)
    suspend fun setMapVisualStyle(style: MapVisualStyle)
}

@Singleton
class DataStoreAppPreferencesStore @Inject constructor(
    private val dataStore: DataStore<Preferences>,
) : AppPreferencesStore {

    override val externalMapPreferenceFlow: Flow<ExternalMapPreference> = dataStore.data.map { prefs ->
        ExternalMapPreference.fromCode(prefs[KEY_EXTERNAL_MAP_PREFERENCE])
    }

    override val appThemeModeFlow: Flow<AppThemeMode> = dataStore.data.map { prefs ->
        AppThemeMode.fromCode(prefs[KEY_APP_THEME_MODE])
    }

    override val mapVisualStyleFlow: Flow<MapVisualStyle> = dataStore.data.map { prefs ->
        MapVisualStyle.fromCode(prefs[KEY_MAP_VISUAL_STYLE])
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

    companion object {
        private val KEY_EXTERNAL_MAP_PREFERENCE = stringPreferencesKey("pref_external_map")
        private val KEY_APP_THEME_MODE = stringPreferencesKey("pref_app_theme_mode")
        private val KEY_MAP_VISUAL_STYLE = stringPreferencesKey("pref_map_visual_style")
    }
}
