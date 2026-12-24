package com.darkkaiser.jeonnamedumap.di

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.core.handlers.ReplaceFileCorruptionHandler
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.emptyPreferences
import androidx.datastore.preferences.preferencesDataStore
import androidx.room.Room
import androidx.room.RoomDatabase
import androidx.sqlite.db.SupportSQLiteDatabase
import com.darkkaiser.jeonnamedumap.BuildConfig
import com.darkkaiser.jeonnamedumap.data.local.AppDatabase
import com.darkkaiser.jeonnamedumap.data.local.UserActivityDatabase
import com.darkkaiser.jeonnamedumap.data.local.dao.StoreDao
import com.darkkaiser.jeonnamedumap.data.local.dao.UserActivityDao
import com.darkkaiser.jeonnamedumap.data.preferences.AppPreferencesStore
import com.darkkaiser.jeonnamedumap.data.preferences.DataStoreAppPreferencesStore
import com.darkkaiser.jeonnamedumap.data.repository.StoreRepositoryImpl
import com.darkkaiser.jeonnamedumap.data.sync.AssetSeedJsonProvider
import com.darkkaiser.jeonnamedumap.data.sync.DataStoreSyncMetadataStore
import com.darkkaiser.jeonnamedumap.data.sync.LocalStoreWriter
import com.darkkaiser.jeonnamedumap.data.sync.RoomLocalStoreWriter
import com.darkkaiser.jeonnamedumap.data.sync.SeedJsonProvider
import com.darkkaiser.jeonnamedumap.data.sync.StoreSyncManager
import com.darkkaiser.jeonnamedumap.data.sync.SyncMetadataStore
import com.darkkaiser.jeonnamedumap.domain.repository.StoreRepository
import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.android.qualifiers.ApplicationContext
import dagger.hilt.components.SingletonComponent
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.serialization.json.Json
import okhttp3.OkHttpClient
import java.util.concurrent.TimeUnit
import javax.inject.Qualifier
import javax.inject.Singleton

@Qualifier
@Retention(AnnotationRetention.BINARY)
annotation class DefaultDispatcher

private val Context.syncDataStore: DataStore<Preferences> by preferencesDataStore(
    name = "jeonnam_edumap_sync_prefs",
    corruptionHandler = ReplaceFileCorruptionHandler { emptyPreferences() },
)

@Module
@InstallIn(SingletonComponent::class)
object AppModule {

    @Provides
    @Singleton
    fun provideDatabase(@ApplicationContext context: Context): AppDatabase {
        return Room.databaseBuilder(
            context,
            AppDatabase::class.java,
            "jeonnam_edumap.db",
        )
            .addMigrations(AppDatabase.MIGRATION_1_2)
            // 업그레이드 시 사용자 즐겨찾기/최근 검색/메모 유실을 막기 위해 다운그레이드 시에만 파괴적 폴백 허용
            .fallbackToDestructiveMigrationOnDowngrade(dropAllTables = true)
            .build()
    }

    @Provides
    @Singleton
    fun provideUserActivityDatabase(@ApplicationContext context: Context): UserActivityDatabase {
        return Room.databaseBuilder(
            context,
            UserActivityDatabase::class.java,
            UserActivityDatabase.DB_NAME,
        )
            .addCallback(
                object : RoomDatabase.Callback() {
                    override fun onOpen(db: SupportSQLiteDatabase) {
                        super.onOpen(db)
                        UserActivityDatabase.migrateLegacyDataIfNeeded(context, db)
                    }
                },
            )
            .fallbackToDestructiveMigrationOnDowngrade(dropAllTables = true)
            .build()
    }

    @Provides
    fun provideStoreDao(db: AppDatabase): StoreDao = db.storeDao()

    @Provides
    fun provideUserActivityDao(db: UserActivityDatabase): UserActivityDao = db.userActivityDao()

    @Provides
    @Singleton
    fun provideDataStore(@ApplicationContext context: Context): DataStore<Preferences> =
        context.syncDataStore

    @Provides
    @Singleton
    fun provideJson(): Json = Json {
        ignoreUnknownKeys = true
        isLenient = true
        coerceInputValues = true
    }

    @Provides
    @Singleton
    fun provideOkHttpClient(): OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .writeTimeout(15, TimeUnit.SECONDS)
        .build()

    @Provides
    @Singleton
    fun provideLocalStoreWriter(dao: StoreDao): LocalStoreWriter = RoomLocalStoreWriter(dao)

    @Provides
    @Singleton
    fun provideSyncMetadataStore(dataStore: DataStore<Preferences>): SyncMetadataStore =
        DataStoreSyncMetadataStore(dataStore)

    @Provides
    @Singleton
    fun provideAppPreferencesStore(dataStore: DataStore<Preferences>): AppPreferencesStore =
        DataStoreAppPreferencesStore(dataStore)

    @Provides
    @Singleton
    fun provideSeedJsonProvider(@ApplicationContext context: Context): SeedJsonProvider =
        AssetSeedJsonProvider(context)

    @Provides
    @Singleton
    fun provideStoreSyncManager(
        @ApplicationContext context: Context,
        localWriter: LocalStoreWriter,
        metadataStore: SyncMetadataStore,
        seedProvider: SeedJsonProvider,
        okHttpClient: OkHttpClient,
        json: Json,
    ): StoreSyncManager = StoreSyncManager(
        localWriter = localWriter,
        metadataStore = metadataStore,
        seedProvider = seedProvider,
        okHttpClient = okHttpClient,
        json = json,
        manifestUrl = BuildConfig.DATA_MANIFEST_URL,
        tempDir = context.cacheDir,
    )

    @Provides
    @DefaultDispatcher
    fun provideDefaultDispatcher(): CoroutineDispatcher = Dispatchers.Default

    @Provides
    @Singleton
    fun provideStoreRepository(impl: StoreRepositoryImpl): StoreRepository = impl
}
