package com.darkkaiser.jeonnamedumap.data.preferences

import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import com.darkkaiser.jeonnamedumap.domain.model.ExternalMapPreference
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import javax.inject.Inject
import javax.inject.Singleton

interface AppPreferencesStore {
    val externalMapPreferenceFlow: Flow<ExternalMapPreference>
    suspend fun setExternalMapPreference(preference: ExternalMapPreference)
}

@Singleton
class DataStoreAppPreferencesStore @Inject constructor(
    private val dataStore: DataStore<Preferences>,
) : AppPreferencesStore {

    override val externalMapPreferenceFlow: Flow<ExternalMapPreference> = dataStore.data.map { prefs ->
        ExternalMapPreference.fromCode(prefs[KEY_EXTERNAL_MAP_PREFERENCE])
    }

    override suspend fun setExternalMapPreference(preference: ExternalMapPreference) {
        dataStore.edit { prefs ->
            prefs[KEY_EXTERNAL_MAP_PREFERENCE] = preference.code
        }
    }

    companion object {
        private val KEY_EXTERNAL_MAP_PREFERENCE = stringPreferencesKey("pref_external_map")
    }
}
