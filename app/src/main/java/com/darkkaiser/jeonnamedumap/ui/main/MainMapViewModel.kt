package com.darkkaiser.jeonnamedumap.ui.main

import androidx.lifecycle.SavedStateHandle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.darkkaiser.jeonnamedumap.data.preferences.AppPreferencesStore
import com.darkkaiser.jeonnamedumap.data.sync.StoreSyncManager
import com.darkkaiser.jeonnamedumap.data.sync.SyncMetadata
import com.darkkaiser.jeonnamedumap.data.sync.SyncProgress
import com.darkkaiser.jeonnamedumap.data.sync.SyncResult
import com.darkkaiser.jeonnamedumap.data.sync.SyncStage
import com.darkkaiser.jeonnamedumap.di.DefaultDispatcher
import com.darkkaiser.jeonnamedumap.domain.model.AppThemeMode
import com.darkkaiser.jeonnamedumap.domain.model.DatasetStats
import com.darkkaiser.jeonnamedumap.domain.model.ExternalMapPreference
import com.darkkaiser.jeonnamedumap.domain.model.GeoBounds
import com.darkkaiser.jeonnamedumap.domain.model.JeonnamSigungu
import com.darkkaiser.jeonnamedumap.domain.model.LatLngPoint
import com.darkkaiser.jeonnamedumap.domain.model.MapDisplayMode
import com.darkkaiser.jeonnamedumap.domain.model.MapVisualStyle
import com.darkkaiser.jeonnamedumap.domain.model.SameLocationGroup
import com.darkkaiser.jeonnamedumap.domain.model.SigunguAggregate
import com.darkkaiser.jeonnamedumap.domain.model.SortOption
import com.darkkaiser.jeonnamedumap.domain.model.Store
import com.darkkaiser.jeonnamedumap.domain.model.StoreCategory
import com.darkkaiser.jeonnamedumap.domain.model.TravelMode
import com.darkkaiser.jeonnamedumap.domain.repository.StoreRepository
import com.darkkaiser.jeonnamedumap.domain.util.ClusterItem
import com.darkkaiser.jeonnamedumap.domain.util.DistanceCalculator
import com.darkkaiser.jeonnamedumap.domain.util.StoreClusterer
import com.darkkaiser.jeonnamedumap.domain.util.ZoomDisplayPolicy
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.FlowPreview
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.debounce
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.flow.flowOn
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull
import javax.inject.Inject
import kotlin.math.roundToInt

enum class LocationUiStatus {
    PERMISSION_REQUIRED,
    GPS_DISABLED,
    IDLE,
    LOCATING,
    READY,
}

enum class DetailReturnTarget {
    NONE,
    PREVIEW,
    SEARCH,
    BUILDING,
    BOOKMARKS,
}

data class CameraState(
    val bounds: GeoBounds = GeoBounds.JEONNAM_DEFAULT,
    val zoom: Double = JeonnamSigungu.DEFAULT_ZOOM,
)

data class CameraMoveCommand(
    val id: Long = System.nanoTime(),
    val latitude: Double,
    val longitude: Double,
    val zoom: Double,
)

data class CameraBoundsCommand(
    val id: Long = System.nanoTime(),
    val points: List<LatLngPoint>,
)

data class ZoomStepCommand(
    val id: Long = System.nanoTime(),
    val delta: Int,
)

enum class MapScopeMode {
    NONE,
    MEMO,
    RECENT,
}

data class FilterState(
    val query: String = "",
    val selectedCategories: Set<StoreCategory> = emptySet(),
    val selectedSigungu: String? = null,
    val onlyBookmarked: Boolean = false,
    val mapScopeMode: MapScopeMode = MapScopeMode.NONE,
    val sortOption: SortOption = SortOption.DISTANCE,
) {
    val hasActiveFilters: Boolean
        get() = query.isNotBlank() ||
            selectedCategories.isNotEmpty() ||
            selectedSigungu != null ||
            onlyBookmarked ||
            mapScopeMode != MapScopeMode.NONE
}

data class OverlayUiState(
    val isSplashVisible: Boolean = true,
    val isSearchActive: Boolean = false,
    val openSearchUngeocodedOnly: Boolean = false,
    val selectedStoreId: String? = null,
    val selectedStoreSnapshot: Store? = null,
    val previewNavigationStores: List<Store> = emptyList(),
    val isStoreDetailSheetOpen: Boolean = false,
    val detailReturnTarget: DetailReturnTarget = DetailReturnTarget.NONE,
    val returnBuildingStores: List<Store> = emptyList(),
    val selectedBuildingStores: List<Store> = emptyList(),
    val showCategoryPicker: Boolean = false,
    val showSigunguPicker: Boolean = false,
    val isDefaultSigunguPickerMode: Boolean = false,
    val showGuideSheet: Boolean = false,
    val showAppInfoSheet: Boolean = false,
    val showBookmarksSheet: Boolean = false,
    val isSyncing: Boolean = false,
    val syncStatusMessage: String? = null,
    val isSyncStatusError: Boolean = false,
    val syncFeedbackEventId: Long = 0L,
    val pendingCameraCommand: CameraMoveCommand? = null,
    val pendingBoundsCommand: CameraBoundsCommand? = null,
    val pendingZoomCommand: ZoomStepCommand? = null,
)

data class MainUiState(
    val isSplashVisible: Boolean = true,
    val filter: FilterState = FilterState(),
    val cameraZoom: Double = JeonnamSigungu.DEFAULT_ZOOM,
    val displayMode: MapDisplayMode = MapDisplayMode.CLUSTER,
    val userLocation: LatLngPoint? = null,
    val storesInBounds: List<Store> = emptyList(),
    val coordinateGroups: List<SameLocationGroup> = emptyList(),
    val clusterItems: List<ClusterItem> = emptyList(),
    val sigunguCounts: List<SigunguAggregate> = emptyList(),
    val allSigunguCounts: Map<String, Int> = emptyMap(),
    val categoryCounts: Map<StoreCategory, Int> = emptyMap(),
    val searchResults: List<Store> = emptyList(),
    val ungeocodedMatchingCount: Int = 0,
    val searchUngeocodedOnly: Boolean = false,
    val bookmarkedStores: List<Store> = emptyList(),
    val notedStores: List<Store> = emptyList(),
    val recentViewedStores: List<Store> = emptyList(),
    val storeNotes: Map<String, String> = emptyMap(),
    val recentSearches: List<String> = emptyList(),
    val datasetStats: DatasetStats = DatasetStats(),
    val syncMetadata: SyncMetadata = SyncMetadata(),
    val externalMapPreference: ExternalMapPreference = ExternalMapPreference.BOTH,
    val travelMode: TravelMode = TravelMode.CAR,
    val appThemeMode: AppThemeMode = AppThemeMode.SYSTEM,
    val defaultSigungu: String? = null,
    val isSearchActive: Boolean = false,
    val openSearchUngeocodedOnly: Boolean = false,
    val selectedStore: Store? = null,
    val previewNavigationStores: List<Store> = emptyList(),
    val isStoreDetailSheetOpen: Boolean = false,
    val detailReturnTarget: DetailReturnTarget = DetailReturnTarget.NONE,
    val selectedStoreNote: String = "",
    val selectedStoreSameBuildingStores: List<Store> = emptyList(),
    val selectedBuildingStores: List<Store> = emptyList(),
    val showCategoryPicker: Boolean = false,
    val showSigunguPicker: Boolean = false,
    val isDefaultSigunguPickerMode: Boolean = false,
    val showGuideSheet: Boolean = false,
    val showAppInfoSheet: Boolean = false,
    val showBookmarksSheet: Boolean = false,
    val mapVisualStyle: MapVisualStyle = MapVisualStyle.NORMAL,
    val isSyncing: Boolean = false,
    val syncStatusMessage: String? = null,
    val isSyncStatusError: Boolean = false,
    val syncFeedbackEventId: Long = 0L,
    val pendingCameraCommand: CameraMoveCommand? = null,
    val pendingBoundsCommand: CameraBoundsCommand? = null,
    val pendingZoomCommand: ZoomStepCommand? = null,
) {
    val totalCountInBounds: Int
        get() = storesInBounds.size

    /** 지도 위 핀 1차 탭 시 표시되는 경량 프리뷰 카드 대상. */
    val previewStore: Store?
        get() = if (selectedStore != null && !isStoreDetailSheetOpen) selectedStore else null

    /** 상세 바텀시트 대상. */
    val detailStore: Store?
        get() = if (selectedStore != null && isStoreDetailSheetOpen) selectedStore else null

    /** 검색 또는 즐겨찾기·메모·최근 시트에서 연 상세 화면에서 지도로 바로 이동 가능 여부. */
    val canShowSelectedStoreOnMap: Boolean
        get() = detailReturnTarget == DetailReturnTarget.SEARCH ||
            detailReturnTarget == DetailReturnTarget.BOOKMARKS
}

@OptIn(FlowPreview::class, kotlinx.coroutines.ExperimentalCoroutinesApi::class)
@HiltViewModel
class MainMapViewModel @Inject constructor(
    private val repository: StoreRepository,
    private val syncManager: StoreSyncManager,
    private val appPreferencesStore: AppPreferencesStore,
    @param:DefaultDispatcher private val defaultDispatcher: CoroutineDispatcher,
    private val savedStateHandle: SavedStateHandle,
) : ViewModel() {

    private val filterState = MutableStateFlow(restoreFilterState(savedStateHandle))
    private val searchUngeocodedOnly = MutableStateFlow(false)
    private val cameraState = MutableStateFlow(CameraState())
    private val userLocation = MutableStateFlow<LatLngPoint?>(null)
    private val overlayState = MutableStateFlow(OverlayUiState())
    private val syncProgressState = MutableStateFlow(SyncProgress())
    val syncProgress: StateFlow<SyncProgress> = syncProgressState.asStateFlow()
    private var showFeedbackOnSyncFinish: Boolean = false
    private var hasAutoCenteredOnUserLocation: Boolean = false
    private var defaultSigunguResolved: Boolean = false
    private var pendingInitialUserLocation: LatLngPoint? = null

    private val debouncedCamera = cameraState.debounce(CAMERA_DEBOUNCE_MS)

    private val debouncedQuery = filterState
        .map { it.query }
        .distinctUntilChanged()
        .debounce { query -> if (query.isBlank()) 0L else SEARCH_QUERY_DEBOUNCE_MS }

    private val effectiveFilterState = combine(
        filterState,
        debouncedQuery,
    ) { filter, query ->
        filter.copy(query = query)
    }.distinctUntilChanged()

    private val boundsQueryParams = combine(debouncedCamera, effectiveFilterState) { cam, filter ->
        cam to filter
    }

    private val rawStoresInBounds = boundsQueryParams.flatMapLatest { (cam, filter) ->
        repository.observeStoresInBounds(
            bounds = cam.bounds,
            query = filter.query,
            categories = filter.selectedCategories,
            sigungu = filter.selectedSigungu,
            onlyBookmarked = filter.onlyBookmarked,
        )
    }

    private val rawSigunguCounts = boundsQueryParams.flatMapLatest { (cam, filter) ->
        repository.observeSigunguCounts(
            bounds = cam.bounds,
            query = filter.query,
            categories = filter.selectedCategories,
            sigungu = filter.selectedSigungu,
            onlyBookmarked = filter.onlyBookmarked,
        )
    }

    private val effectiveUngeocodedOnly = combine(
        overlayState.map { it.isSearchActive }.distinctUntilChanged(),
        searchUngeocodedOnly,
    ) { isSearchActive, onlyUngeocoded ->
        isSearchActive && onlyUngeocoded
    }.distinctUntilChanged()

    private val searchQueryParams = combine(effectiveFilterState, userLocation, effectiveUngeocodedOnly) { filter, location, onlyUngeocoded ->
        val useDistanceSort = filter.sortOption == SortOption.DISTANCE && location != null
        SearchQueryParams(
            query = filter.query,
            selectedCategories = filter.selectedCategories,
            selectedSigungu = filter.selectedSigungu,
            onlyBookmarked = filter.onlyBookmarked,
            sortByDistance = useDistanceSort,
            // GPS 미세 흔들림으로 인한 빈번한 DB 재조회를 막기 위해 ~110m 격자(소수점 3자리)로 양자화
            quantizedLat = if (useDistanceSort) (location!!.latitude * 1000.0).roundToInt() / 1000.0 else null,
            quantizedLng = if (useDistanceSort) (location!!.longitude * 1000.0).roundToInt() / 1000.0 else null,
            onlyUngeocoded = onlyUngeocoded,
        )
    }.distinctUntilChanged()

    private val rawSearchResults = searchQueryParams.flatMapLatest { params ->
        repository.searchAllStores(
            query = params.query,
            categories = params.selectedCategories,
            sigungu = params.selectedSigungu,
            onlyBookmarked = params.onlyBookmarked,
            limit = SEARCH_RESULT_LIMIT,
            sortByDistance = params.sortByDistance,
            userLat = params.quantizedLat,
            userLng = params.quantizedLng,
            onlyUngeocoded = params.onlyUngeocoded,
        )
    }

    private val rawUngeocodedCount = effectiveFilterState.flatMapLatest { filter ->
        repository.observeUngeocodedCount(
            query = filter.query,
            categories = filter.selectedCategories,
            sigungu = filter.selectedSigungu,
            onlyBookmarked = filter.onlyBookmarked,
        )
    }

    private val bookmarkedIdsFlow = repository.observeBookmarkedIds()

    private val rawRecentViewedStores = appPreferencesStore.recentViewedStoreIdsFlow
        .distinctUntilChanged()
        .flatMapLatest { ids ->
            if (ids.isEmpty()) flowOf(emptyList()) else repository.observeStoresByIds(ids)
        }

    private val scopedStoresFlow = combine(
        filterState.map { it.mapScopeMode }.distinctUntilChanged(),
        repository.observeNotedStores(),
        rawRecentViewedStores,
        bookmarkedIdsFlow,
    ) { scopeMode, notedStores, recentStores, bookmarkedIds ->
        val source = when (scopeMode) {
            MapScopeMode.NONE -> return@combine null
            MapScopeMode.MEMO -> notedStores
            MapScopeMode.RECENT -> recentStores
        }
        source.map { it.copy(isBookmarked = it.id in bookmarkedIds) }
    }

    private val rawMapQueryFlow = combine(
        rawStoresInBounds,
        rawSigunguCounts,
        scopedStoresFlow,
    ) { stores, sigungus, scopedStores ->
        Triple(stores, sigungus, scopedStores)
    }

    private val mapDataFlow = combine(
        rawMapQueryFlow,
        cameraState,
        filterState,
        userLocation,
    ) { (stores, sigungus, scopedStores), cam, filter, location ->
        val effectiveStores: List<Store>
        val effectiveSigungus: List<SigunguAggregate>
        if (scopedStores != null) {
            val normalizedQuery = filter.query.trim()
            val bounds = cam.bounds
            effectiveStores = scopedStores.filter { store ->
                val lat = store.latitude ?: return@filter false
                val lng = store.longitude ?: return@filter false
                val inBounds = lat in bounds.minLat..bounds.maxLat && lng in bounds.minLng..bounds.maxLng
                if (!inBounds) return@filter false
                if (filter.selectedSigungu != null && store.sigungu != filter.selectedSigungu) {
                    return@filter false
                }
                if (filter.selectedCategories.isNotEmpty() && store.category !in filter.selectedCategories) {
                    return@filter false
                }
                if (normalizedQuery.isNotEmpty() &&
                    !store.name.contains(normalizedQuery, ignoreCase = true) &&
                    !store.address.contains(normalizedQuery, ignoreCase = true)
                ) {
                    return@filter false
                }
                true
            }
            effectiveSigungus = effectiveStores
                .groupBy { it.sigungu }
                .mapNotNull { (sigungu, group) ->
                    val lats = group.mapNotNull { it.latitude }
                    val lngs = group.mapNotNull { it.longitude }
                    if (lats.isEmpty() || lngs.isEmpty()) {
                        null
                    } else {
                        SigunguAggregate(
                            sigungu = sigungu,
                            count = group.size,
                            centerLat = lats.average(),
                            centerLng = lngs.average(),
                        )
                    }
                }
        } else {
            effectiveStores = stores
            effectiveSigungus = sigungus
        }

        val enriched = enrichAndSort(effectiveStores, location, filter.sortOption)
        val groups = ZoomDisplayPolicy.groupByCoordinate(enriched)
        val displayMode = ZoomDisplayPolicy.resolveDisplayMode(
            zoom = cam.zoom,
            visibleGroupCount = groups.size,
        )
        val clusterItems = if (displayMode == MapDisplayMode.CLUSTER) {
            StoreClusterer.cluster(enriched, cam.zoom)
        } else {
            emptyList()
        }
        MapDataBundle(
            filter = filter,
            cameraZoom = cam.zoom,
            displayMode = displayMode,
            userLocation = location,
            storesInBounds = enriched,
            coordinateGroups = groups,
            clusterItems = clusterItems,
            sigunguCounts = effectiveSigungus,
        )
    }.flowOn(defaultDispatcher)

    private val sortOptionFlow = filterState
        .map { it.sortOption }
        .distinctUntilChanged()

    private val enrichedSearchFlow = combine(
        rawSearchResults,
        userLocation,
        sortOptionFlow,
    ) { results, location, sortOption ->
        enrichAndSort(
            stores = results,
            userLocation = location,
            sortOption = sortOption,
            keepUngeocodedLast = true,
        )
    }.flowOn(defaultDispatcher)

    private val rawBookmarkedStores = repository.searchAllStores(
        query = "",
        categories = emptySet(),
        sigungu = null,
        onlyBookmarked = true,
        limit = 500,
    )

    private val enrichedBookmarksFlow = combine(
        rawBookmarkedStores,
        userLocation,
        sortOptionFlow,
    ) { stores, location, sortOption ->
        enrichAndSort(
            stores = stores,
            userLocation = location,
            sortOption = sortOption,
            keepUngeocodedLast = true,
        )
    }.flowOn(defaultDispatcher)

    private val enrichedNotedFlow = combine(
        repository.observeNotedStores(),
        bookmarkedIdsFlow,
        userLocation,
    ) { stores, bookmarkedIds, location ->
        stores.map { item ->
            item.copy(
                isBookmarked = item.id in bookmarkedIds,
                distanceMeters = DistanceCalculator.distanceMetersOrNull(
                    fromLat = location?.latitude,
                    fromLng = location?.longitude,
                    toLat = item.latitude,
                    toLng = item.longitude,
                ),
            )
        }
    }.flowOn(defaultDispatcher)

    private val enrichedRecentViewedFlow = combine(
        rawRecentViewedStores,
        bookmarkedIdsFlow,
        userLocation,
    ) { stores, bookmarkedIds, location ->
        stores.map { item ->
            item.copy(
                isBookmarked = item.id in bookmarkedIds,
                distanceMeters = DistanceCalculator.distanceMetersOrNull(
                    fromLat = location?.latitude,
                    fromLng = location?.longitude,
                    toLat = item.latitude,
                    toLng = item.longitude,
                ),
            )
        }
    }.flowOn(defaultDispatcher)

    private val auxDataFlow = combine(
        combine(enrichedSearchFlow, rawUngeocodedCount, effectiveUngeocodedOnly) { results, ungeocodedCount, onlyUngeocoded ->
            Triple(results, ungeocodedCount, onlyUngeocoded)
        },
        repository.observeRecentSearches(),
        repository.observeDatasetStats(),
        syncManager.syncMetadata,
        bookmarkedIdsFlow,
    ) { (searchResults, ungeocodedCount, onlyUngeocoded), recents, stats, syncMeta, bookmarkedIds ->
        AuxDataBundle(
            searchResults = searchResults,
            ungeocodedMatchingCount = ungeocodedCount,
            searchUngeocodedOnly = onlyUngeocoded,
            recentSearches = recents,
            datasetStats = stats,
            syncMetadata = syncMeta,
            bookmarkedIds = bookmarkedIds,
        )
    }

    private val selectedStoreNoteFlow = overlayState
        .map { it.selectedStoreId }
        .distinctUntilChanged()
        .flatMapLatest { storeId ->
            if (storeId == null) flowOf("") else repository.observeStoreNote(storeId)
        }

    private val selectedStoreSameBuildingFlow = overlayState
        .map { snap ->
            val store = snap.selectedStoreSnapshot
            if (store != null && store.latitude != null && store.longitude != null) {
                store.latitude to store.longitude
            } else {
                null
            }
        }
        .distinctUntilChanged()
        .flatMapLatest { coords ->
            if (coords == null) {
                flowOf(emptyList())
            } else {
                repository.observeSameBuildingStores(coords.first, coords.second)
            }
        }

    private val prefCoreFlow = combine(
        appPreferencesStore.externalMapPreferenceFlow,
        appPreferencesStore.travelModeFlow,
        appPreferencesStore.appThemeModeFlow,
        appPreferencesStore.mapVisualStyleFlow,
        appPreferencesStore.defaultSigunguFlow,
    ) { externalMapPreference, travelMode, appThemeMode, mapVisualStyle, defaultSigungu ->
        PrefCoreBundle(
            externalMapPreference = externalMapPreference,
            travelMode = travelMode,
            appThemeMode = appThemeMode,
            mapVisualStyle = mapVisualStyle,
            defaultSigungu = defaultSigungu,
        )
    }

    private val rawCategoryCounts = filterState
        .map { it.selectedSigungu }
        .distinctUntilChanged()
        .flatMapLatest { sigungu ->
            repository.observeCategoryCounts(sigungu)
        }

    private val preferencesFlow = combine(
        prefCoreFlow,
        enrichedBookmarksFlow,
        repository.observeAllSigunguCounts(),
        rawCategoryCounts,
    ) { core, bookmarkedStores, allSigunguCounts, categoryCounts ->
        PreferencesAndBookmarksBundle(
            externalMapPreference = core.externalMapPreference,
            travelMode = core.travelMode,
            appThemeMode = core.appThemeMode,
            mapVisualStyle = core.mapVisualStyle,
            defaultSigungu = core.defaultSigungu,
            bookmarkedStores = bookmarkedStores,
            allSigunguCounts = allSigunguCounts,
            categoryCounts = categoryCounts,
        )
    }

    private val selectedExtrasFlow = combine(
        selectedStoreNoteFlow,
        selectedStoreSameBuildingFlow,
        repository.observeAllStoreNotes(),
        enrichedNotedFlow,
        enrichedRecentViewedFlow,
    ) { note, sameBuilding, allNotes, notedStores, recentViewed ->
        SelectedAndNotesBundle(
            selectedNote = note,
            sameBuildingStores = sameBuilding,
            allNotes = allNotes,
            notedStores = notedStores,
            recentViewedStores = recentViewed,
        )
    }

    val uiState: StateFlow<MainUiState> = combine(
        mapDataFlow,
        auxDataFlow,
        overlayState,
        preferencesFlow,
        selectedExtrasFlow,
    ) { mapData, aux, overlay, prefBundle, notesBundle ->
        val selectedNote = notesBundle.selectedNote
        val sameBuildingStores = notesBundle.sameBuildingStores
        val enrichedSearch = aux.searchResults
        val enrichedBookmarks = prefBundle.bookmarkedStores
        val enrichedNoted = notesBundle.notedStores
        val enrichedRecentViewed = notesBundle.recentViewedStores
        val selectedStore = overlay.selectedStoreSnapshot?.let { snap ->
            val refreshed = mapData.storesInBounds.firstOrNull { it.id == snap.id }
                ?: overlay.previewNavigationStores.firstOrNull { it.id == snap.id }
                ?: enrichedSearch.firstOrNull { it.id == snap.id }
                ?: enrichedBookmarks.firstOrNull { it.id == snap.id }
                ?: enrichedNoted.firstOrNull { it.id == snap.id }
                ?: enrichedRecentViewed.firstOrNull { it.id == snap.id }
                ?: snap
            refreshed.copy(
                isBookmarked = refreshed.id in aux.bookmarkedIds,
                distanceMeters = DistanceCalculator.distanceMetersOrNull(
                    fromLat = mapData.userLocation?.latitude,
                    fromLng = mapData.userLocation?.longitude,
                    toLat = refreshed.latitude,
                    toLng = refreshed.longitude,
                ),
            )
        }
        val previewNavStores = overlay.previewNavigationStores.map { item ->
            item.copy(
                isBookmarked = item.id in aux.bookmarkedIds,
                distanceMeters = DistanceCalculator.distanceMetersOrNull(
                    fromLat = mapData.userLocation?.latitude,
                    fromLng = mapData.userLocation?.longitude,
                    toLat = item.latitude,
                    toLng = item.longitude,
                ),
            )
        }
        val buildingStores = overlay.selectedBuildingStores.map { item ->
            item.copy(
                isBookmarked = item.id in aux.bookmarkedIds,
                distanceMeters = DistanceCalculator.distanceMetersOrNull(
                    fromLat = mapData.userLocation?.latitude,
                    fromLng = mapData.userLocation?.longitude,
                    toLat = item.latitude,
                    toLng = item.longitude,
                ),
            )
        }
        val enrichedSameBuilding = sameBuildingStores.map { item ->
            item.copy(
                isBookmarked = item.id in aux.bookmarkedIds,
                distanceMeters = DistanceCalculator.distanceMetersOrNull(
                    fromLat = mapData.userLocation?.latitude,
                    fromLng = mapData.userLocation?.longitude,
                    toLat = item.latitude,
                    toLng = item.longitude,
                ),
            )
        }

        MainUiState(
            isSplashVisible = overlay.isSplashVisible,
            filter = mapData.filter,
            cameraZoom = mapData.cameraZoom,
            displayMode = mapData.displayMode,
            userLocation = mapData.userLocation,
            storesInBounds = mapData.storesInBounds,
            coordinateGroups = mapData.coordinateGroups,
            clusterItems = mapData.clusterItems,
            sigunguCounts = mapData.sigunguCounts,
            allSigunguCounts = prefBundle.allSigunguCounts,
            categoryCounts = prefBundle.categoryCounts,
            searchResults = enrichedSearch,
            ungeocodedMatchingCount = aux.ungeocodedMatchingCount,
            searchUngeocodedOnly = aux.searchUngeocodedOnly,
            bookmarkedStores = enrichedBookmarks,
            notedStores = enrichedNoted,
            recentViewedStores = enrichedRecentViewed,
            storeNotes = notesBundle.allNotes,
            recentSearches = aux.recentSearches,
            datasetStats = aux.datasetStats,
            syncMetadata = aux.syncMetadata,
            externalMapPreference = prefBundle.externalMapPreference,
            travelMode = prefBundle.travelMode,
            appThemeMode = prefBundle.appThemeMode,
            defaultSigungu = prefBundle.defaultSigungu,
            isSearchActive = overlay.isSearchActive,
            openSearchUngeocodedOnly = overlay.openSearchUngeocodedOnly,
            selectedStore = selectedStore,
            previewNavigationStores = previewNavStores,
            isStoreDetailSheetOpen = overlay.isStoreDetailSheetOpen,
            detailReturnTarget = overlay.detailReturnTarget,
            selectedStoreNote = selectedNote,
            selectedStoreSameBuildingStores = enrichedSameBuilding,
            selectedBuildingStores = buildingStores,
            showCategoryPicker = overlay.showCategoryPicker,
            showSigunguPicker = overlay.showSigunguPicker,
            isDefaultSigunguPickerMode = overlay.isDefaultSigunguPickerMode,
            showGuideSheet = overlay.showGuideSheet,
            showAppInfoSheet = overlay.showAppInfoSheet,
            showBookmarksSheet = overlay.showBookmarksSheet,
            mapVisualStyle = prefBundle.mapVisualStyle,
            isSyncing = overlay.isSyncing,
            syncStatusMessage = overlay.syncStatusMessage,
            isSyncStatusError = overlay.isSyncStatusError,
            syncFeedbackEventId = overlay.syncFeedbackEventId,
            pendingCameraCommand = overlay.pendingCameraCommand,
            pendingBoundsCommand = overlay.pendingBoundsCommand,
            pendingZoomCommand = overlay.pendingZoomCommand,
        )
    }
        .flowOn(defaultDispatcher)
        .stateIn(
            scope = viewModelScope,
            started = SharingStarted.WhileSubscribed(5_000L),
            initialValue = MainUiState(),
        )

    init {
        persistFilterStateChanges()
        initializeData()
        observeInitialDefaultSigungu()
    }

    private fun persistFilterStateChanges() {
        viewModelScope.launch {
            filterState.collect { filter ->
                savedStateHandle[KEY_FILTER_QUERY] = filter.query
                savedStateHandle[KEY_FILTER_SIGUNGU] = filter.selectedSigungu
                savedStateHandle[KEY_FILTER_CATEGORIES] = ArrayList(filter.selectedCategories.map { it.code })
                savedStateHandle[KEY_FILTER_ONLY_BOOKMARKED] = filter.onlyBookmarked
            }
        }
    }

    private fun observeInitialDefaultSigungu() {
        viewModelScope.launch {
            val sigungu = appPreferencesStore.defaultSigunguFlow.first()
            defaultSigunguResolved = true
            val hasExplicitNavigation = overlayState.value.pendingCameraCommand != null ||
                filterState.value.selectedSigungu != null ||
                overlayState.value.selectedStoreId != null
            if (!sigungu.isNullOrBlank()) {
                val region = JeonnamSigungu.findByName(sigungu)
                if (region?.centerLat != null && region.centerLng != null) {
                    hasAutoCenteredOnUserLocation = true
                    if (!hasExplicitNavigation) {
                        requestCameraMove(region.centerLat, region.centerLng, region.defaultZoom)
                    }
                    pendingInitialUserLocation = null
                    return@launch
                }
            }
            val pendingLoc = pendingInitialUserLocation
            pendingInitialUserLocation = null
            if (pendingLoc != null && !hasAutoCenteredOnUserLocation && !hasExplicitNavigation) {
                hasAutoCenteredOnUserLocation = true
                requestCameraMove(pendingLoc.latitude, pendingLoc.longitude, INITIAL_USER_LOCATION_ZOOM)
            }
        }
    }

    private fun initializeData() {
        viewModelScope.launch {
            val minSplashDelayJob = launch { delay(SPLASH_MIN_DURATION_MS) }
            syncProgressState.value = SyncProgress(
                stage = SyncStage.PREPARING,
                progress = 0.05f,
                message = "앱 데이터를 준비하는 중...",
            )
            overlayState.update {
                it.copy(
                    isSplashVisible = true,
                    isSyncing = true,
                )
            }

            syncManager.ensureSeedLoaded { progress ->
                syncProgressState.value = progress
            }

            val syncJob = launch {
                val result = syncManager.syncFromRemote(force = false) { progress ->
                    syncProgressState.value = progress
                }
                val shouldNotify = showFeedbackOnSyncFinish
                showFeedbackOnSyncFinish = false

                val finalProgress = when (result) {
                    is SyncResult.Updated -> SyncProgress(
                        stage = SyncStage.COMPLETED,
                        progress = 1f,
                        message = "최신 사용처 ${result.totalCount}곳 동기화 완료",
                    )
                    is SyncResult.UpToDate -> SyncProgress(
                        stage = SyncStage.COMPLETED,
                        progress = 1f,
                        message = "최신 사용처 데이터가 준비되었습니다",
                    )
                    is SyncResult.SkippedNotConfigured -> SyncProgress(
                        stage = SyncStage.COMPLETED,
                        progress = 1f,
                        message = "내장 사용처 데이터로 시작합니다",
                    )
                    is SyncResult.SeedLoaded -> SyncProgress(
                        stage = SyncStage.COMPLETED,
                        progress = 1f,
                        message = "초기 데이터 ${result.count}곳 준비 완료",
                    )
                    is SyncResult.Failed -> SyncProgress(
                        stage = SyncStage.COMPLETED,
                        progress = 1f,
                        message = "저장된 데이터로 시작합니다",
                    )
                }

                syncProgressState.value = finalProgress
                val message = resolveSyncMessage(result, shouldNotify)
                overlayState.update {
                    it.copy(
                        isSyncing = false,
                        syncStatusMessage = message,
                        isSyncStatusError = result is SyncResult.Failed,
                        syncFeedbackEventId = if (message != null) System.nanoTime() else it.syncFeedbackEventId,
                    )
                }
            }

            // 네트워크 지연/서버 장애 시에도 로컬 데이터로 앱에 즉시 진입할 수 있도록 스플래시 대기 상한을 둔다.
            val completedInTime = withTimeoutOrNull(SPLASH_SYNC_MAX_WAIT_MS) {
                syncJob.join()
                true
            } ?: false

            if (completedInTime) {
                delay(SPLASH_FINISH_DELAY_MS)
            }
            minSplashDelayJob.join()
            overlayState.update { it.copy(isSplashVisible = false) }
        }
    }

    fun triggerRemoteSync(
        force: Boolean = true,
        notifyUser: Boolean = force,
    ) {
        if (notifyUser) {
            showFeedbackOnSyncFinish = true
        }
        if (overlayState.value.isSyncing) return
        syncProgressState.value = SyncProgress(
            stage = SyncStage.CHECKING_MANIFEST,
            progress = 0.1f,
            message = "서버에서 최신 데이터를 확인하는 중...",
        )
        overlayState.update {
            it.copy(
                isSyncing = true,
                syncStatusMessage = null,
                isSyncStatusError = false,
            )
        }
        viewModelScope.launch {
            val result = syncManager.syncFromRemote(force = force) { progress ->
                syncProgressState.value = progress
            }
            val shouldNotify = notifyUser || showFeedbackOnSyncFinish
            showFeedbackOnSyncFinish = false
            val message = resolveSyncMessage(result, shouldNotify)
            overlayState.update {
                it.copy(
                    isSyncing = false,
                    syncStatusMessage = message,
                    isSyncStatusError = result is SyncResult.Failed,
                    syncFeedbackEventId = if (message != null) System.nanoTime() else it.syncFeedbackEventId,
                )
            }
        }
    }

    private fun resolveSyncMessage(result: SyncResult, shouldNotify: Boolean): String? {
        return when (result) {
            is SyncResult.Updated ->
                "최신 사용처 ${result.totalCount}곳 동기화가 완료되었습니다."
            is SyncResult.UpToDate ->
                if (shouldNotify) {
                    val versionPart = result.version.takeIf { it.isNotBlank() }?.let { " ($it)" }.orEmpty()
                    "이미 최신 데이터입니다$versionPart"
                } else {
                    null
                }
            is SyncResult.SkippedNotConfigured ->
                if (shouldNotify) "원격 동기화 URL이 설정되지 않아 내장 시드 데이터를 사용 중입니다." else null
            is SyncResult.SeedLoaded ->
                "초기 데이터 ${result.count}곳 로드 완료"
            is SyncResult.Failed ->
                if (shouldNotify) result.message else null
        }
    }

    fun onCameraIdle(bounds: GeoBounds, zoom: Double) {
        cameraState.value = CameraState(bounds = bounds, zoom = zoom)
    }

    fun onUserLocationUpdated(latitude: Double, longitude: Double) {
        val point = LatLngPoint(latitude, longitude)
        userLocation.value = point
        if (!defaultSigunguResolved) {
            if (pendingInitialUserLocation == null) {
                pendingInitialUserLocation = point
            }
            return
        }
        if (!hasAutoCenteredOnUserLocation) {
            hasAutoCenteredOnUserLocation = true
            val hasExplicitNavigation = overlayState.value.pendingCameraCommand != null ||
                filterState.value.selectedSigungu != null ||
                overlayState.value.selectedStoreId != null
            if (!hasExplicitNavigation) {
                requestCameraMove(latitude, longitude, INITIAL_USER_LOCATION_ZOOM)
            }
        }
    }

    fun onQueryChanged(query: String) {
        filterState.update { it.copy(query = query) }
    }

    fun onSearchSubmit(query: String) {
        val trimmed = query.trim()
        filterState.update { it.copy(query = trimmed) }
        if (trimmed.isNotEmpty()) {
            viewModelScope.launch { repository.saveRecentSearch(trimmed) }
        }
    }

    fun setSearchActive(active: Boolean) {
        if (!active) {
            searchUngeocodedOnly.value = false
        }
        overlayState.update {
            it.copy(
                isSearchActive = active,
                openSearchUngeocodedOnly = if (!active) false else it.openSearchUngeocodedOnly,
            )
        }
    }

    fun openSearchWithUngeocodedOnly() {
        searchUngeocodedOnly.value = true
        overlayState.update {
            it.copy(
                isSearchActive = true,
                openSearchUngeocodedOnly = true,
            )
        }
    }

    fun setSearchUngeocodedOnly(enabled: Boolean) {
        searchUngeocodedOnly.value = enabled
    }

    fun consumeSearchUngeocodedOnly() {
        overlayState.update { it.copy(openSearchUngeocodedOnly = false) }
    }

    /**
     * 현재 검색 결과 중 좌표가 있는 매장들이 모두 보이도록 지도 카메라를 이동하고 검색 오버레이를 닫는다.
     */
    fun fitCameraToSearchResults() {
        val trimmedQuery = filterState.value.query.trim()
        if (trimmedQuery.isNotEmpty()) {
            viewModelScope.launch { repository.saveRecentSearch(trimmedQuery) }
        }
        val geocodedPoints = uiState.value.searchResults.mapNotNull { store ->
            val lat = store.latitude ?: return@mapNotNull null
            val lng = store.longitude ?: return@mapNotNull null
            LatLngPoint(lat, lng)
        }
        searchUngeocodedOnly.value = false
        overlayState.update { current ->
            current.copy(
                isSearchActive = false,
                openSearchUngeocodedOnly = false,
                pendingBoundsCommand = if (geocodedPoints.isNotEmpty()) {
                    CameraBoundsCommand(points = geocodedPoints)
                } else {
                    current.pendingBoundsCommand
                },
            )
        }
    }

    fun resetToJeonnamOverview() {
        requestCameraMove(
            latitude = JeonnamSigungu.DEFAULT_LAT,
            longitude = JeonnamSigungu.DEFAULT_LNG,
            zoom = JEONNAM_OVERVIEW_ZOOM,
        )
    }

    fun onCategoryToggled(category: StoreCategory) {
        filterState.update { current ->
            val next = if (category in current.selectedCategories) {
                current.selectedCategories - category
            } else {
                current.selectedCategories + category
            }
            current.copy(selectedCategories = next)
        }
        overlayState.update { it.copy(previewNavigationStores = emptyList()) }
    }

    fun selectCategoryFromGuide(category: StoreCategory) {
        searchUngeocodedOnly.value = false
        filterState.update { it.copy(selectedCategories = setOf(category)) }
        overlayState.update {
            it.copy(
                showGuideSheet = false,
                isSearchActive = false,
                openSearchUngeocodedOnly = false,
                previewNavigationStores = emptyList(),
            )
        }
    }

    fun clearCategories() {
        filterState.update { it.copy(selectedCategories = emptySet()) }
        overlayState.update { it.copy(previewNavigationStores = emptyList()) }
    }

    fun clearAllFilters() {
        searchUngeocodedOnly.value = false
        filterState.update {
            it.copy(
                query = "",
                selectedCategories = emptySet(),
                selectedSigungu = null,
                onlyBookmarked = false,
                mapScopeMode = MapScopeMode.NONE,
            )
        }
        overlayState.update {
            it.copy(
                openSearchUngeocodedOnly = false,
                previewNavigationStores = emptyList(),
            )
        }
    }

    fun clearMapScopeMode() {
        filterState.update { it.copy(mapScopeMode = MapScopeMode.NONE) }
        overlayState.update { it.copy(previewNavigationStores = emptyList()) }
    }

    fun onSigunguSelected(sigungu: String?) {
        filterState.update { it.copy(selectedSigungu = sigungu) }
        overlayState.update {
            it.copy(
                showSigunguPicker = false,
                isDefaultSigunguPickerMode = false,
                previewNavigationStores = emptyList(),
            )
        }

        if (sigungu != null) {
            val region = JeonnamSigungu.findByName(sigungu)
            if (region?.centerLat != null && region.centerLng != null) {
                requestCameraMove(region.centerLat, region.centerLng, region.defaultZoom)
            } else if (sigungu == JeonnamSigungu.OUTSIDE_JEONNAM) {
                // '전남 외'는 지도 범위 밖/위치 미확인 매장이 많으므로 검색 목록으로 바로 안내
                overlayState.update { it.copy(isSearchActive = true) }
            }
        }
    }

    fun onSigunguBadgeClicked(aggregate: SigunguAggregate) {
        requestCameraMove(aggregate.centerLat, aggregate.centerLng, 12.5)
    }

    fun toggleOnlyBookmarked() {
        filterState.update {
            val nextBookmarked = !it.onlyBookmarked
            it.copy(
                onlyBookmarked = nextBookmarked,
                mapScopeMode = if (nextBookmarked) MapScopeMode.NONE else it.mapScopeMode,
            )
        }
        overlayState.update { it.copy(previewNavigationStores = emptyList()) }
    }

    fun toggleSortOption() {
        filterState.update {
            val next = if (it.sortOption == SortOption.DISTANCE) SortOption.NAME else SortOption.DISTANCE
            it.copy(sortOption = next)
        }
    }

    /**
     * 목록·검색·즐겨찾기 등에서 매장을 선택했을 때 호출한다.
     * 기본값(`openDetail = true`)은 상세 시트를 바로 열며, 지도 핀 1차 탭은 [onStorePinSelected]를 사용한다.
     */
    fun onStoreSelected(
        store: Store,
        moveCamera: Boolean = true,
        openDetail: Boolean = true,
        returnTarget: DetailReturnTarget = DetailReturnTarget.NONE,
    ) {
        val trimmedQuery = filterState.value.query.trim()
        if (trimmedQuery.isNotEmpty() && overlayState.value.isSearchActive) {
            viewModelScope.launch { repository.saveRecentSearch(trimmedQuery) }
        }
        viewModelScope.launch { appPreferencesStore.recordRecentViewedStore(store.id) }
        val keepSearchOpen = returnTarget == DetailReturnTarget.SEARCH
        if (!keepSearchOpen) {
            searchUngeocodedOnly.value = false
        }
        overlayState.update { current ->
            current.copy(
                isSearchActive = if (keepSearchOpen) true else false,
                openSearchUngeocodedOnly = if (keepSearchOpen) current.openSearchUngeocodedOnly else false,
                showBookmarksSheet = if (returnTarget == DetailReturnTarget.BOOKMARKS) false else current.showBookmarksSheet,
                returnBuildingStores = if (returnTarget == DetailReturnTarget.BUILDING) {
                    current.selectedBuildingStores
                } else {
                    emptyList()
                },
                selectedBuildingStores = emptyList(),
                selectedStoreId = store.id,
                selectedStoreSnapshot = store,
                previewNavigationStores = emptyList(),
                isStoreDetailSheetOpen = openDetail,
                detailReturnTarget = returnTarget,
                pendingCameraCommand = if (!keepSearchOpen && moveCamera && store.latitude != null && store.longitude != null) {
                    CameraMoveCommand(
                        latitude = store.latitude,
                        longitude = store.longitude,
                        zoom = 17.0,
                    )
                } else {
                    current.pendingCameraCommand
                },
            )
        }
    }

    /**
     * 상세 시트에서 '지도에서 위치 보기' 탭 시 이전 목록 오버레이를 닫고 지도로 이동해 프리뷰 카드를 연다.
     */
    fun openSelectedStoreOnMap() {
        val store = uiState.value.selectedStore ?: return
        val lat = store.latitude ?: return
        val lng = store.longitude ?: return
        searchUngeocodedOnly.value = false
        overlayState.update {
            it.copy(
                isSearchActive = false,
                openSearchUngeocodedOnly = false,
                showBookmarksSheet = false,
                selectedBuildingStores = emptyList(),
                returnBuildingStores = emptyList(),
                isStoreDetailSheetOpen = false,
                detailReturnTarget = DetailReturnTarget.NONE,
                previewNavigationStores = listOf(store),
                pendingCameraCommand = CameraMoveCommand(
                    latitude = lat,
                    longitude = lng,
                    zoom = 17.0,
                ),
            )
        }
    }

    /**
     * 지도 위 핀을 1차 탭했을 때 지도 조작을 막지 않는 하단 프리뷰 카드를 표시한다.
     * [preservePreviewNavigation]이 false이면 현재 뷰포트 매장 목록을 고정 스냅샷으로 저장한다.
     */
    fun onStorePinSelected(
        store: Store,
        moveCamera: Boolean = false,
        preservePreviewNavigation: Boolean = false,
    ) {
        viewModelScope.launch { appPreferencesStore.recordRecentViewedStore(store.id) }
        val snapshotList = if (preservePreviewNavigation && overlayState.value.previewNavigationStores.isNotEmpty()) {
            overlayState.value.previewNavigationStores
        } else {
            val currentBoundsStores = uiState.value.storesInBounds
            if (currentBoundsStores.any { it.id == store.id }) currentBoundsStores else listOf(store)
        }
        overlayState.update {
            it.copy(
                selectedBuildingStores = emptyList(),
                returnBuildingStores = emptyList(),
                selectedStoreId = store.id,
                selectedStoreSnapshot = store,
                previewNavigationStores = snapshotList,
                isStoreDetailSheetOpen = false,
                detailReturnTarget = DetailReturnTarget.NONE,
                pendingCameraCommand = if (moveCamera && store.latitude != null && store.longitude != null) {
                    CameraMoveCommand(
                        latitude = store.latitude,
                        longitude = store.longitude,
                        // KakaoMapContainer가 정수 줌(toInt)으로 이동하므로 개별 핀 모드(>=16.5)를 확실히 유지하려면 17.0 이상이 필요하다.
                        zoom = cameraState.value.zoom.coerceAtLeast(17.0),
                    )
                } else {
                    it.pendingCameraCommand
                },
            )
        }
    }

    /**
     * 프리뷰 카드에서 고정된 스냅샷 기준으로 이전(-1)/다음(+1) 사용처로 이동한다.
     */
    fun navigatePreviewStore(delta: Int) {
        val navList = overlayState.value.previewNavigationStores
        val currentId = overlayState.value.selectedStoreId ?: return
        if (navList.size <= 1) return
        val currentIdx = navList.indexOfFirst { it.id == currentId }
        if (currentIdx < 0) return
        val targetIdx = (currentIdx + delta + navList.size) % navList.size
        onStorePinSelected(
            store = navList[targetIdx],
            moveCamera = true,
            preservePreviewNavigation = true,
        )
    }

    /** 프리뷰 카드에서 상세 보기 탭 시 전체 상세 바텀시트를 연다. */
    fun openSelectedStoreDetail() {
        overlayState.update { current ->
            if (current.selectedStoreId == null) {
                current
            } else {
                current.copy(
                    isStoreDetailSheetOpen = true,
                    detailReturnTarget = DetailReturnTarget.PREVIEW,
                )
            }
        }
    }

    /** 프리뷰 카드 닫기 (지도 빈 공간 탭 또는 닫기 버튼). */
    fun dismissStorePreview() {
        overlayState.update {
            it.copy(
                selectedStoreId = null,
                selectedStoreSnapshot = null,
                previewNavigationStores = emptyList(),
                isStoreDetailSheetOpen = false,
                detailReturnTarget = DetailReturnTarget.NONE,
            )
        }
    }

    fun onBuildingGroupSelected(group: SameLocationGroup) {
        if (group.stores.size == 1) {
            onStorePinSelected(group.primaryStore, moveCamera = false)
        } else {
            overlayState.update {
                it.copy(
                    selectedStoreId = null,
                    selectedStoreSnapshot = null,
                    previewNavigationStores = emptyList(),
                    isStoreDetailSheetOpen = false,
                    detailReturnTarget = DetailReturnTarget.NONE,
                    returnBuildingStores = emptyList(),
                    selectedBuildingStores = group.stores,
                )
            }
        }
    }

    fun dismissBuildingSheet() {
        overlayState.update { it.copy(selectedBuildingStores = emptyList()) }
    }

    fun dismissStoreDetail() {
        overlayState.update { current ->
            when (current.detailReturnTarget) {
                DetailReturnTarget.PREVIEW -> current.copy(
                    isStoreDetailSheetOpen = false,
                    detailReturnTarget = DetailReturnTarget.NONE,
                )
                DetailReturnTarget.SEARCH -> current.copy(
                    selectedStoreId = null,
                    selectedStoreSnapshot = null,
                    isStoreDetailSheetOpen = false,
                    detailReturnTarget = DetailReturnTarget.NONE,
                    isSearchActive = true,
                )
                DetailReturnTarget.BUILDING -> current.copy(
                    selectedStoreId = null,
                    selectedStoreSnapshot = null,
                    isStoreDetailSheetOpen = false,
                    detailReturnTarget = DetailReturnTarget.NONE,
                    selectedBuildingStores = current.returnBuildingStores,
                    returnBuildingStores = emptyList(),
                )
                DetailReturnTarget.BOOKMARKS -> current.copy(
                    selectedStoreId = null,
                    selectedStoreSnapshot = null,
                    isStoreDetailSheetOpen = false,
                    detailReturnTarget = DetailReturnTarget.NONE,
                    showBookmarksSheet = true,
                )
                DetailReturnTarget.NONE -> current.copy(
                    selectedStoreId = null,
                    selectedStoreSnapshot = null,
                    isStoreDetailSheetOpen = false,
                    detailReturnTarget = DetailReturnTarget.NONE,
                )
            }
        }
    }

    fun setShowCategoryPicker(show: Boolean) {
        overlayState.update { it.copy(showCategoryPicker = show) }
    }

    fun setShowSigunguPicker(show: Boolean, isDefaultMode: Boolean = false) {
        overlayState.update {
            it.copy(
                showSigunguPicker = show,
                isDefaultSigunguPickerMode = if (show) isDefaultMode else false,
            )
        }
    }

    fun onDefaultSigunguPicked(sigungu: String?) {
        val cleaned = sigungu?.trim()?.takeIf { it.isNotEmpty() }
        setDefaultSigungu(cleaned)
        overlayState.update {
            it.copy(
                showSigunguPicker = false,
                isDefaultSigunguPickerMode = false,
            )
        }
        if (cleaned != null) {
            val region = JeonnamSigungu.findByName(cleaned)
            if (region?.centerLat != null && region.centerLng != null) {
                requestCameraMove(region.centerLat, region.centerLng, region.defaultZoom)
            }
        }
    }

    fun setShowGuideSheet(show: Boolean) {
        overlayState.update {
            it.copy(
                showGuideSheet = show,
                syncStatusMessage = if (!show) null else it.syncStatusMessage,
            )
        }
    }

    fun setShowAppInfoSheet(show: Boolean) {
        overlayState.update { it.copy(showAppInfoSheet = show) }
    }

    fun setShowBookmarksSheet(show: Boolean) {
        overlayState.update { it.copy(showBookmarksSheet = show) }
    }

    fun setMapVisualStyle(style: MapVisualStyle) {
        viewModelScope.launch {
            appPreferencesStore.setMapVisualStyle(style)
        }
    }

    fun setTravelMode(mode: TravelMode) {
        viewModelScope.launch {
            appPreferencesStore.setTravelMode(mode)
        }
    }

    fun setDefaultSigungu(sigungu: String?) {
        val cleaned = sigungu?.trim()?.takeIf { it.isNotEmpty() }
        viewModelScope.launch {
            appPreferencesStore.setDefaultSigungu(cleaned)
        }
    }

    fun clearRecentViewedStores() {
        viewModelScope.launch {
            appPreferencesStore.clearRecentViewedStores()
        }
    }

    fun restoreRecentViewedStores(storeIds: List<String>) {
        if (storeIds.isEmpty()) return
        viewModelScope.launch {
            appPreferencesStore.restoreRecentViewedStores(storeIds)
        }
    }

    /**
     * 즐겨찾기·메모·최근 본 목록 등 전달받은 사용처들이 모두 보이도록 지도 카메라를 맞춘다.
     * 충돌하는 기존 필터가 있었던 경우 해제하고 true를 반환한다.
     */
    fun fitCameraToStores(
        stores: List<Store>,
        applyBookmarkedFilter: Boolean = false,
        category: StoreCategory? = null,
        scopeMode: MapScopeMode = MapScopeMode.NONE,
    ): Boolean {
        val geocodedPoints = stores.mapNotNull { store ->
            val lat = store.latitude ?: return@mapNotNull null
            val lng = store.longitude ?: return@mapNotNull null
            LatLngPoint(lat, lng)
        }
        val currentFilter = filterState.value
        val clearedConflictingFilters = if (applyBookmarkedFilter) {
            filterState.update { current ->
                current.copy(
                    query = "",
                    selectedSigungu = null,
                    selectedCategories = setOfNotNull(category),
                    onlyBookmarked = true,
                    mapScopeMode = MapScopeMode.NONE,
                )
            }
            false
        } else if (scopeMode != MapScopeMode.NONE) {
            val hasConflict = currentFilter.query.isNotBlank() ||
                currentFilter.selectedSigungu != null ||
                currentFilter.onlyBookmarked ||
                (currentFilter.selectedCategories.isNotEmpty() &&
                    (category == null || currentFilter.selectedCategories != setOf(category)))
            filterState.update { current ->
                current.copy(
                    query = "",
                    selectedSigungu = null,
                    selectedCategories = setOfNotNull(category),
                    onlyBookmarked = false,
                    mapScopeMode = scopeMode,
                )
            }
            hasConflict
        } else {
            val hasConflict = currentFilter.query.isNotBlank() ||
                currentFilter.selectedSigungu != null ||
                currentFilter.onlyBookmarked ||
                currentFilter.mapScopeMode != MapScopeMode.NONE ||
                (currentFilter.selectedCategories.isNotEmpty() &&
                    (category == null || currentFilter.selectedCategories != setOf(category)))
            if (hasConflict) {
                filterState.update { current ->
                    current.copy(
                        query = "",
                        selectedSigungu = null,
                        selectedCategories = setOfNotNull(category),
                        onlyBookmarked = false,
                        mapScopeMode = MapScopeMode.NONE,
                    )
                }
            }
            hasConflict
        }
        searchUngeocodedOnly.value = false
        overlayState.update { current ->
            current.copy(
                showBookmarksSheet = false,
                isSearchActive = false,
                openSearchUngeocodedOnly = false,
                previewNavigationStores = emptyList(),
                pendingBoundsCommand = if (geocodedPoints.isNotEmpty()) {
                    CameraBoundsCommand(points = geocodedPoints)
                } else {
                    current.pendingBoundsCommand
                },
            )
        }
        return clearedConflictingFilters
    }

    fun openSameBuildingStores(stores: List<Store>) {
        if (stores.size <= 1) return
        overlayState.update {
            it.copy(
                selectedStoreId = null,
                selectedStoreSnapshot = null,
                previewNavigationStores = emptyList(),
                isStoreDetailSheetOpen = false,
                detailReturnTarget = DetailReturnTarget.NONE,
                returnBuildingStores = emptyList(),
                selectedBuildingStores = stores,
            )
        }
    }

    fun saveStoreNote(storeId: String, note: String) {
        viewModelScope.launch {
            repository.saveStoreNote(storeId, note)
        }
    }

    fun setExternalMapPreference(preference: ExternalMapPreference) {
        viewModelScope.launch {
            appPreferencesStore.setExternalMapPreference(preference)
        }
    }

    fun setAppThemeMode(mode: AppThemeMode) {
        viewModelScope.launch {
            appPreferencesStore.setAppThemeMode(mode)
        }
    }

    fun requestZoomIn() {
        overlayState.update { it.copy(pendingZoomCommand = ZoomStepCommand(delta = 1)) }
    }

    fun requestZoomOut() {
        overlayState.update { it.copy(pendingZoomCommand = ZoomStepCommand(delta = -1)) }
    }

    fun consumeZoomCommand(commandId: Long) {
        overlayState.update { current ->
            if (current.pendingZoomCommand?.id == commandId) {
                current.copy(pendingZoomCommand = null)
            } else {
                current
            }
        }
    }

    fun consumeCameraCommand(commandId: Long) {
        overlayState.update { current ->
            if (current.pendingCameraCommand?.id == commandId) {
                current.copy(pendingCameraCommand = null)
            } else {
                current
            }
        }
    }

    fun consumeBoundsCommand(commandId: Long) {
        overlayState.update { current ->
            if (current.pendingBoundsCommand?.id == commandId) {
                current.copy(pendingBoundsCommand = null)
            } else {
                current
            }
        }
    }

    fun clearSyncStatusMessage() {
        overlayState.update { it.copy(syncStatusMessage = null) }
    }

    fun toggleBookmark(storeId: String) {
        viewModelScope.launch { repository.toggleBookmark(storeId) }
    }

    fun deleteRecentSearch(query: String) {
        viewModelScope.launch { repository.deleteRecentSearch(query) }
    }

    fun clearRecentSearches() {
        viewModelScope.launch { repository.clearRecentSearches() }
    }

    fun restoreRecentSearches(terms: List<String>) {
        if (terms.isEmpty()) return
        viewModelScope.launch {
            terms.asReversed().forEach { term ->
                repository.saveRecentSearch(term)
            }
        }
    }

    fun requestCameraMove(latitude: Double, longitude: Double, zoom: Double) {
        overlayState.update {
            it.copy(
                pendingCameraCommand = CameraMoveCommand(
                    latitude = latitude,
                    longitude = longitude,
                    zoom = zoom,
                ),
            )
        }
    }

    private fun enrichAndSort(
        stores: List<Store>,
        userLocation: LatLngPoint?,
        sortOption: SortOption,
        keepUngeocodedLast: Boolean = false,
    ): List<Store> {
        val withDistance = stores.map { store ->
            store.copy(
                distanceMeters = DistanceCalculator.distanceMetersOrNull(
                    fromLat = userLocation?.latitude,
                    fromLng = userLocation?.longitude,
                    toLat = store.latitude,
                    toLng = store.longitude,
                ),
            )
        }

        val comparator = when (sortOption) {
            SortOption.DISTANCE -> compareBy<Store>(
                { if (keepUngeocodedLast && !it.hasLocation) 1 else 0 },
                { it.distanceMeters ?: Double.MAX_VALUE },
                { it.name },
            )
            SortOption.NAME -> compareBy<Store>(
                { if (keepUngeocodedLast && !it.hasLocation) 1 else 0 },
                { it.name },
            )
        }
        return withDistance.sortedWith(comparator)
    }

    private data class MapDataBundle(
        val filter: FilterState,
        val cameraZoom: Double,
        val displayMode: MapDisplayMode,
        val userLocation: LatLngPoint?,
        val storesInBounds: List<Store>,
        val coordinateGroups: List<SameLocationGroup>,
        val clusterItems: List<ClusterItem>,
        val sigunguCounts: List<SigunguAggregate>,
    )

    private data class SearchQueryParams(
        val query: String,
        val selectedCategories: Set<StoreCategory>,
        val selectedSigungu: String?,
        val onlyBookmarked: Boolean,
        val sortByDistance: Boolean,
        val quantizedLat: Double?,
        val quantizedLng: Double?,
        val onlyUngeocoded: Boolean = false,
    )

    private data class AuxDataBundle(
        val searchResults: List<Store>,
        val ungeocodedMatchingCount: Int,
        val searchUngeocodedOnly: Boolean,
        val recentSearches: List<String>,
        val datasetStats: DatasetStats,
        val syncMetadata: SyncMetadata,
        val bookmarkedIds: Set<String>,
    )

    private data class PrefCoreBundle(
        val externalMapPreference: ExternalMapPreference,
        val travelMode: TravelMode,
        val appThemeMode: AppThemeMode,
        val mapVisualStyle: MapVisualStyle,
        val defaultSigungu: String?,
    )

    private data class PreferencesAndBookmarksBundle(
        val externalMapPreference: ExternalMapPreference,
        val travelMode: TravelMode,
        val appThemeMode: AppThemeMode,
        val mapVisualStyle: MapVisualStyle,
        val defaultSigungu: String?,
        val bookmarkedStores: List<Store>,
        val allSigunguCounts: Map<String, Int>,
        val categoryCounts: Map<StoreCategory, Int>,
    )

    private data class SelectedAndNotesBundle(
        val selectedNote: String,
        val sameBuildingStores: List<Store>,
        val allNotes: Map<String, String>,
        val notedStores: List<Store>,
        val recentViewedStores: List<Store>,
    )

    companion object {
        const val CAMERA_DEBOUNCE_MS = 250L
        const val SEARCH_QUERY_DEBOUNCE_MS = 180L
        const val SPLASH_MIN_DURATION_MS = 800L
        const val SPLASH_FINISH_DELAY_MS = 250L
        const val SPLASH_SYNC_MAX_WAIT_MS = 3_000L
        const val INITIAL_USER_LOCATION_ZOOM = 15.0
        const val JEONNAM_OVERVIEW_ZOOM = 9.5
        const val SEARCH_RESULT_LIMIT = 200

        private const val KEY_FILTER_QUERY = "filter_query"
        private const val KEY_FILTER_SIGUNGU = "filter_sigungu"
        private const val KEY_FILTER_CATEGORIES = "filter_categories"
        private const val KEY_FILTER_ONLY_BOOKMARKED = "filter_only_bookmarked"

        private fun restoreFilterState(savedStateHandle: SavedStateHandle): FilterState {
            val savedQuery = savedStateHandle.get<String>(KEY_FILTER_QUERY).orEmpty()
            val savedSigungu = savedStateHandle.get<String>(KEY_FILTER_SIGUNGU)
            val savedCategoryCodes = savedStateHandle.get<List<String>>(KEY_FILTER_CATEGORIES).orEmpty()
            val savedCategories = savedCategoryCodes
                .map { StoreCategory.fromCode(it) }
                .filter { it != StoreCategory.OTHER }
                .toSet()
            val savedOnlyBookmarked = savedStateHandle.get<Boolean>(KEY_FILTER_ONLY_BOOKMARKED) ?: false
            return FilterState(
                query = savedQuery,
                selectedCategories = savedCategories,
                selectedSigungu = savedSigungu,
                onlyBookmarked = savedOnlyBookmarked,
            )
        }
    }
}
