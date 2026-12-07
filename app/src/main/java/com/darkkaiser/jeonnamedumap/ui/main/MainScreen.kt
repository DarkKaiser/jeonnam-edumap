package com.darkkaiser.jeonnamedumap.ui.main

import android.app.Activity
import android.widget.Toast
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.FormatListBulleted
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Bookmark
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Menu
import androidx.compose.material.icons.filled.MyLocation
import androidx.compose.material.icons.filled.Remove
import androidx.compose.material.icons.filled.RestartAlt
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.outlined.BookmarkBorder
import androidx.compose.material.icons.outlined.Category
import androidx.compose.material.icons.outlined.EditNote
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material.icons.outlined.LocationCity
import androidx.compose.material.icons.outlined.LocationSearching
import androidx.compose.material.icons.outlined.Map
import androidx.compose.material.icons.outlined.SatelliteAlt
import androidx.compose.material.icons.outlined.SwapVert
import androidx.compose.material.icons.outlined.WifiOff
import androidx.compose.material3.BottomSheetScaffold
import androidx.compose.material3.Button
import androidx.compose.material3.DrawerValue
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.ModalNavigationDrawer
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.SheetValue
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberBottomSheetScaffoldState
import androidx.compose.material3.rememberDrawerState
import androidx.compose.material3.rememberStandardBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.darkkaiser.jeonnamedumap.domain.model.JeonnamSigungu
import com.darkkaiser.jeonnamedumap.domain.model.MapDisplayMode
import com.darkkaiser.jeonnamedumap.domain.model.MapVisualStyle
import com.darkkaiser.jeonnamedumap.domain.model.Store
import com.darkkaiser.jeonnamedumap.domain.model.StoreCategory
import com.darkkaiser.jeonnamedumap.domain.util.DistanceCalculator
import com.darkkaiser.jeonnamedumap.ui.detail.BuildingStoresSheet
import com.darkkaiser.jeonnamedumap.ui.detail.CategoryBadge
import com.darkkaiser.jeonnamedumap.ui.detail.StoreDetailSheet
import com.darkkaiser.jeonnamedumap.ui.detail.icon
import com.darkkaiser.jeonnamedumap.ui.guide.AllowanceGuideSheet
import com.darkkaiser.jeonnamedumap.ui.map.KakaoMapContainer
import com.darkkaiser.jeonnamedumap.ui.menu.AppInfoSheet
import com.darkkaiser.jeonnamedumap.ui.menu.AppMenuDrawerSheet
import com.darkkaiser.jeonnamedumap.ui.menu.BookmarksSheet
import com.darkkaiser.jeonnamedumap.ui.search.SearchOverlayScreen
import com.darkkaiser.jeonnamedumap.ui.splash.SplashScreen
import kotlinx.coroutines.launch
import java.text.NumberFormat
import java.util.Locale

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MainScreen(
    viewModel: MainMapViewModel,
    hasLocationPermission: Boolean,
    onRequestLocationPermission: () -> Unit,
) {
    val uiState by viewModel.uiState.collectAsStateWithLifecycle()

    if (uiState.isSplashVisible) {
        SplashScreen(syncProgress = uiState.syncProgress)
        return
    }

    val context = LocalContext.current
    val isOffline = rememberIsOffline()
    val coroutineScope = rememberCoroutineScope()
    val drawerState = rememberDrawerState(initialValue = DrawerValue.Closed)
    val snackbarHostState = remember { SnackbarHostState() }
    val scaffoldState = rememberBottomSheetScaffoldState(
        bottomSheetState = rememberStandardBottomSheetState(initialValue = SheetValue.PartiallyExpanded),
    )
    var lastBackPressedAt by remember { mutableLongStateOf(0L) }
    val isSheetExpanded = scaffoldState.bottomSheetState.currentValue == SheetValue.Expanded

    BackHandler(enabled = drawerState.isOpen) {
        coroutineScope.launch { drawerState.close() }
    }

    BackHandler(enabled = !drawerState.isOpen && uiState.isSearchActive) {
        viewModel.setSearchActive(false)
    }

    // 하단 목록 시트가 펼쳐진 상태에서 뒤로가기 시 앱 종료 전에 먼저 시트를 접는다.
    BackHandler(enabled = !drawerState.isOpen && !uiState.isSearchActive && isSheetExpanded) {
        coroutineScope.launch { scaffoldState.bottomSheetState.partialExpand() }
    }

    // 메인 지도 화면에서 실수로 뒤로가기 눌러 종료되는 것을 방지한다.
    BackHandler(enabled = !drawerState.isOpen && !uiState.isSearchActive && !isSheetExpanded) {
        val now = System.currentTimeMillis()
        if (now - lastBackPressedAt <= 2_000L) {
            (context as? Activity)?.finish()
        } else {
            lastBackPressedAt = now
            Toast.makeText(context, "한 번 더 누르면 앱이 종료됩니다.", Toast.LENGTH_SHORT).show()
        }
    }

    LaunchedEffect(uiState.syncFeedbackEventId) {
        val msg = uiState.syncStatusMessage ?: return@LaunchedEffect
        if (uiState.syncFeedbackEventId > 0L && !uiState.showGuideSheet && !drawerState.isOpen) {
            snackbarHostState.showSnackbar(msg)
            viewModel.clearSyncStatusMessage()
        }
    }

    LaunchedEffect(drawerState.isOpen) {
        if (!drawerState.isOpen && !uiState.showGuideSheet && !uiState.isSyncing) {
            viewModel.clearSyncStatusMessage()
        }
    }

    ModalNavigationDrawer(
        drawerState = drawerState,
        // 지도 드래그 제스처와 충돌하지 않도록 드로어가 열려 있을 때만 스와이프 닫기를 허용한다.
        gesturesEnabled = drawerState.isOpen,
        drawerContent = {
            AppMenuDrawerSheet(
                isDrawerOpen = drawerState.isOpen,
                externalMapPreference = uiState.externalMapPreference,
                appThemeMode = uiState.appThemeMode,
                bookmarkedCount = uiState.bookmarkedStores.size,
                notedCount = uiState.notedStores.size,
                datasetStats = uiState.datasetStats,
                syncMetadata = uiState.syncMetadata,
                isSyncing = uiState.isSyncing,
                syncProgress = uiState.syncProgress,
                syncStatusMessage = uiState.syncStatusMessage,
                isSyncStatusError = uiState.isSyncStatusError,
                syncFeedbackEventId = uiState.syncFeedbackEventId,
                onSelectExternalMap = viewModel::setExternalMapPreference,
                onSelectThemeMode = viewModel::setAppThemeMode,
                onOpenBookmarks = {
                    coroutineScope.launch { drawerState.close() }
                    viewModel.setShowBookmarksSheet(true)
                },
                onOpenGuide = {
                    coroutineScope.launch { drawerState.close() }
                    viewModel.setShowGuideSheet(true)
                },
                onOpenAppInfo = {
                    coroutineScope.launch { drawerState.close() }
                    viewModel.setShowAppInfoSheet(true)
                },
                onRequestSync = { viewModel.triggerRemoteSync(force = false, notifyUser = true) },
            )
        },
    ) {
        Box(modifier = Modifier.fillMaxSize()) {
            BottomSheetScaffold(
                scaffoldState = scaffoldState,
                sheetPeekHeight = 104.dp,
                sheetShape = RoundedCornerShape(topStart = 20.dp, topEnd = 20.dp),
                snackbarHost = { SnackbarHost(snackbarHostState) },
                sheetContent = {
                    StoreListBottomSheetContent(
                        stores = uiState.storesInBounds,
                        storeNotes = uiState.storeNotes,
                        filterResetKey = uiState.filter,
                        displayMode = uiState.displayMode,
                        sortOptionLabel = uiState.filter.sortOption.label,
                        hasActiveFilters = uiState.filter.hasActiveFilters,
                        onToggleSort = viewModel::toggleSortOption,
                        onClearAllFilters = viewModel::clearAllFilters,
                        onStoreClick = { store ->
                            coroutineScope.launch { scaffoldState.bottomSheetState.partialExpand() }
                            viewModel.onStoreSelected(store, moveCamera = true)
                        },
                        onToggleBookmark = viewModel::toggleBookmark,
                    )
                },
            ) { innerPadding ->
                Box(
                    modifier = Modifier
                        .fillMaxSize()
                        .padding(bottom = innerPadding.calculateBottomPadding()),
                ) {
                    KakaoMapContainer(
                        displayMode = uiState.displayMode,
                        mapVisualStyle = uiState.mapVisualStyle,
                        sigunguCounts = uiState.sigunguCounts,
                        storesInBounds = uiState.storesInBounds,
                        coordinateGroups = uiState.coordinateGroups,
                        selectedStore = uiState.selectedStore,
                        userLocation = uiState.userLocation,
                        pendingCameraCommand = uiState.pendingCameraCommand,
                        onCameraCommandConsumed = viewModel::consumeCameraCommand,
                        pendingZoomCommand = uiState.pendingZoomCommand,
                        onZoomCommandConsumed = viewModel::consumeZoomCommand,
                        onCameraIdle = viewModel::onCameraIdle,
                        onSigunguBadgeClick = viewModel::onSigunguBadgeClicked,
                        onStorePinClick = { viewModel.onStoreSelected(it, moveCamera = false) },
                        onBuildingGroupClick = viewModel::onBuildingGroupSelected,
                    )

                    // 상단 검색바 + 12개 업종/지역/즐겨찾기 필터 + 상태 요약 필
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .statusBarsPadding()
                            .padding(top = 10.dp),
                    ) {
                        TopSearchBar(
                            query = uiState.filter.query,
                            onOpenMenu = { coroutineScope.launch { drawerState.open() } },
                            onOpenSearch = { viewModel.setSearchActive(true) },
                            onClearQuery = { viewModel.onQueryChanged("") },
                            onOpenGuide = { viewModel.setShowGuideSheet(true) },
                            modifier = Modifier.padding(horizontal = 14.dp),
                        )

                        Spacer(modifier = Modifier.height(8.dp))

                        FilterChipBar(
                            hasActiveFilters = uiState.filter.hasActiveFilters,
                            selectedCategories = uiState.filter.selectedCategories,
                            selectedSigungu = uiState.filter.selectedSigungu,
                            onlyBookmarked = uiState.filter.onlyBookmarked,
                            onClearAllFilters = viewModel::clearAllFilters,
                            onToggleBookmarkFilter = viewModel::toggleOnlyBookmarked,
                            onOpenSigunguPicker = { viewModel.setShowSigunguPicker(true) },
                            onOpenCategoryPicker = { viewModel.setShowCategoryPicker(true) },
                            onCategoryToggle = viewModel::onCategoryToggled,
                        )

                        Spacer(modifier = Modifier.height(6.dp))

                        Box(
                            modifier = Modifier.fillMaxWidth(),
                            contentAlignment = Alignment.Center,
                        ) {
                            Surface(
                                shape = RoundedCornerShape(999.dp),
                                color = MaterialTheme.colorScheme.surface,
                                border = BorderStroke(
                                    width = 1.dp,
                                    color = MaterialTheme.colorScheme.outline.copy(alpha = 0.55f),
                                ),
                                shadowElevation = 4.dp,
                                modifier = Modifier
                                    .clip(RoundedCornerShape(999.dp))
                                    .clickable {
                                        coroutineScope.launch {
                                            if (scaffoldState.bottomSheetState.currentValue == SheetValue.Expanded) {
                                                scaffoldState.bottomSheetState.partialExpand()
                                            } else {
                                                scaffoldState.bottomSheetState.expand()
                                            }
                                        }
                                    },
                            ) {
                                Row(
                                    modifier = Modifier.padding(horizontal = 14.dp, vertical = 6.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(5.dp),
                                ) {
                                    Icon(
                                        imageVector = Icons.AutoMirrored.Outlined.FormatListBulleted,
                                        contentDescription = null,
                                        tint = MaterialTheme.colorScheme.primary,
                                        modifier = Modifier.size(15.dp),
                                    )
                                    Text(
                                        text = "현재 지도 사용처 ${uiState.totalCountInBounds}곳",
                                        style = MaterialTheme.typography.labelMedium,
                                        color = MaterialTheme.colorScheme.onSurface,
                                        fontWeight = FontWeight.SemiBold,
                                    )
                                }
                            }
                        }

                        if (isOffline) {
                            Spacer(modifier = Modifier.height(6.dp))
                            Box(
                                modifier = Modifier.fillMaxWidth(),
                                contentAlignment = Alignment.Center,
                            ) {
                                Surface(
                                    shape = RoundedCornerShape(999.dp),
                                    color = MaterialTheme.colorScheme.errorContainer,
                                    border = BorderStroke(
                                        width = 1.dp,
                                        color = MaterialTheme.colorScheme.error.copy(alpha = 0.45f),
                                    ),
                                    shadowElevation = 3.dp,
                                ) {
                                    Row(
                                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 5.dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.spacedBy(5.dp),
                                    ) {
                                        Icon(
                                            imageVector = Icons.Outlined.WifiOff,
                                            contentDescription = null,
                                            tint = MaterialTheme.colorScheme.onErrorContainer,
                                            modifier = Modifier.size(14.dp),
                                        )
                                        Text(
                                            text = "오프라인 상태 · 검색과 저장된 목록은 이용할 수 있어요",
                                            style = MaterialTheme.typography.labelSmall,
                                            color = MaterialTheme.colorScheme.onErrorContainer,
                                            fontWeight = FontWeight.SemiBold,
                                        )
                                    }
                                }
                            }
                        }
                    }

                    // 좌측 하단 한 손용 지도 확대/축소(+/-) 미니 컨트롤
                    MapZoomControls(
                        onZoomIn = viewModel::requestZoomIn,
                        onZoomOut = viewModel::requestZoomOut,
                        modifier = Modifier
                            .align(Alignment.BottomStart)
                            .padding(start = 16.dp, bottom = 16.dp),
                    )

                    // 우측 하단 지도 컨트롤 (지도뷰/스카이뷰 원탭 전환 + 내 위치)
                    Column(
                        modifier = Modifier
                            .align(Alignment.BottomEnd)
                            .padding(end = 16.dp, bottom = 16.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        MapViewModeToggle(
                            selectedStyle = uiState.mapVisualStyle,
                            onSelectStyle = viewModel::setMapVisualStyle,
                        )

                        val isLocationReady = hasLocationPermission && uiState.userLocation != null
                        FloatingActionButton(
                            onClick = {
                                val loc = uiState.userLocation
                                if (hasLocationPermission && loc != null) {
                                    viewModel.requestCameraMove(loc.latitude, loc.longitude, 15.0)
                                } else {
                                    onRequestLocationPermission()
                                }
                            },
                            containerColor = MaterialTheme.colorScheme.surface,
                            contentColor = if (isLocationReady) {
                                MaterialTheme.colorScheme.primary
                            } else {
                                MaterialTheme.colorScheme.onSurfaceVariant
                            },
                        ) {
                            Icon(
                                imageVector = if (isLocationReady) {
                                    Icons.Filled.MyLocation
                                } else {
                                    Icons.Outlined.LocationSearching
                                },
                                contentDescription = if (isLocationReady) {
                                    "내 위치로 이동"
                                } else {
                                    "위치 확인 또는 권한 요청"
                                },
                            )
                        }
                    }
                }
            }

            // 전체 화면 검색 오버레이
            if (uiState.isSearchActive) {
                SearchOverlayScreen(
                    query = uiState.filter.query,
                    recentSearches = uiState.recentSearches,
                    results = uiState.searchResults,
                    storeNotes = uiState.storeNotes,
                    showResultsWhenBlank = uiState.filter.selectedSigungu == JeonnamSigungu.OUTSIDE_JEONNAM,
                    selectedSigungu = uiState.filter.selectedSigungu,
                    selectedCategories = uiState.filter.selectedCategories,
                    onlyBookmarked = uiState.filter.onlyBookmarked,
                    onClearSigungu = { viewModel.onSigunguSelected(null) },
                    onRemoveCategory = viewModel::onCategoryToggled,
                    onClearBookmarked = {
                        if (uiState.filter.onlyBookmarked) viewModel.toggleOnlyBookmarked()
                    },
                    onClearAllFilters = viewModel::clearAllFilters,
                    onQueryChange = viewModel::onQueryChanged,
                    onSubmitSearch = viewModel::onSearchSubmit,
                    onRecentClick = { term ->
                        viewModel.onSearchSubmit(term)
                    },
                    onDeleteRecent = viewModel::deleteRecentSearch,
                    onClearRecents = viewModel::clearRecentSearches,
                    onStoreClick = { store -> viewModel.onStoreSelected(store, moveCamera = true) },
                    onToggleBookmark = viewModel::toggleBookmark,
                    onClose = { viewModel.setSearchActive(false) },
                )
            }

            // 동일 건물 묶음 핀 선택 시트
            if (uiState.selectedBuildingStores.isNotEmpty()) {
                BuildingStoresSheet(
                    stores = uiState.selectedBuildingStores,
                    onDismiss = viewModel::dismissBuildingSheet,
                    onStoreClick = { store -> viewModel.onStoreSelected(store, moveCamera = false) },
                    onToggleBookmark = viewModel::toggleBookmark,
                )
            }

            // 사용처 상세 시트
            uiState.selectedStore?.let { store ->
                StoreDetailSheet(
                    store = store,
                    externalMapPreference = uiState.externalMapPreference,
                    note = uiState.selectedStoreNote,
                    sameBuildingStores = uiState.selectedStoreSameBuildingStores,
                    onSaveNote = { newNote -> viewModel.saveStoreNote(store.id, newNote) },
                    onOpenSameBuildingStores = {
                        viewModel.openSameBuildingStores(uiState.selectedStoreSameBuildingStores)
                    },
                    onDismiss = viewModel::dismissStoreDetail,
                    onToggleBookmark = viewModel::toggleBookmark,
                    onOpenMapSettings = {
                        viewModel.dismissStoreDetail()
                        coroutineScope.launch { drawerState.open() }
                    },
                )
            }

            // 지역(22개 시·군 + 전남 외) 선택 시트
            if (uiState.showSigunguPicker) {
                SigunguPickerSheet(
                    selectedSigungu = uiState.filter.selectedSigungu,
                    sigunguCounts = uiState.allSigunguCounts,
                    onSelect = viewModel::onSigunguSelected,
                    onDismiss = { viewModel.setShowSigunguPicker(false) },
                )
            }

            // 12개 업종 다중 선택 시트
            if (uiState.showCategoryPicker) {
                CategoryPickerSheet(
                    selectedCategories = uiState.filter.selectedCategories,
                    onToggle = viewModel::onCategoryToggled,
                    onClearAll = viewModel::clearCategories,
                    onDismiss = { viewModel.setShowCategoryPicker(false) },
                )
            }

            // 수당 이용 안내 & 수동 동기화 시트
            if (uiState.showGuideSheet) {
                AllowanceGuideSheet(
                    datasetStats = uiState.datasetStats,
                    syncMetadata = uiState.syncMetadata,
                    isSyncing = uiState.isSyncing,
                    syncProgress = uiState.syncProgress,
                    syncStatusMessage = uiState.syncStatusMessage,
                    isSyncStatusError = uiState.isSyncStatusError,
                    syncFeedbackEventId = uiState.syncFeedbackEventId,
                    onRequestSync = { viewModel.triggerRemoteSync(force = false, notifyUser = true) },
                    onDismiss = { viewModel.setShowGuideSheet(false) },
                )
            }

            // 앱 정보 시트
            if (uiState.showAppInfoSheet) {
                AppInfoSheet(
                    datasetStats = uiState.datasetStats,
                    syncMetadata = uiState.syncMetadata,
                    externalMapPreference = uiState.externalMapPreference,
                    onDismiss = { viewModel.setShowAppInfoSheet(false) },
                )
            }

            // 전남 전체 내 즐겨찾기 · 메모 모아보기 시트
            if (uiState.showBookmarksSheet) {
                BookmarksSheet(
                    stores = uiState.bookmarkedStores,
                    notedStores = uiState.notedStores,
                    storeNotes = uiState.storeNotes,
                    onStoreClick = { store ->
                        viewModel.setShowBookmarksSheet(false)
                        viewModel.onStoreSelected(store, moveCamera = true)
                    },
                    onToggleBookmark = viewModel::toggleBookmark,
                    onDismiss = { viewModel.setShowBookmarksSheet(false) },
                )
            }
        }
    }
}

@Composable
private fun TopSearchBar(
    query: String,
    onOpenMenu: () -> Unit,
    onOpenSearch: () -> Unit,
    onClearQuery: () -> Unit,
    onOpenGuide: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(16.dp),
        color = MaterialTheme.colorScheme.surface,
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outline.copy(alpha = 0.45f)),
        shadowElevation = 5.dp,
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 8.dp, vertical = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconButton(
                onClick = onOpenMenu,
                modifier = Modifier.size(36.dp),
            ) {
                Icon(
                    imageVector = Icons.Filled.Menu,
                    contentDescription = "메뉴 열기",
                    tint = MaterialTheme.colorScheme.onSurface,
                )
            }
            Row(
                modifier = Modifier
                    .weight(1f)
                    .clickable(onClick = onOpenSearch)
                    .padding(horizontal = 4.dp, vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(
                    imageVector = Icons.Filled.Search,
                    contentDescription = "검색",
                    tint = MaterialTheme.colorScheme.primary,
                    modifier = Modifier.size(20.dp),
                )
                Spacer(modifier = Modifier.width(8.dp))
                Text(
                    text = query.ifBlank { "전남학생교육수당 사용처·주소 검색" },
                    style = MaterialTheme.typography.bodyLarge,
                    color = if (query.isBlank()) {
                        MaterialTheme.colorScheme.onSurfaceVariant
                    } else {
                        MaterialTheme.colorScheme.onSurface
                    },
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            if (query.isNotBlank()) {
                IconButton(
                    onClick = onClearQuery,
                    modifier = Modifier.size(34.dp),
                ) {
                    Icon(Icons.Filled.Close, contentDescription = "검색어 지우기", modifier = Modifier.size(18.dp))
                }
            }
            IconButton(
                onClick = onOpenGuide,
                modifier = Modifier.size(34.dp),
            ) {
                Icon(
                    imageVector = Icons.Outlined.Info,
                    contentDescription = "수당 이용 안내",
                    tint = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.size(20.dp),
                )
            }
        }
    }
}

@Composable
private fun FilterChipBar(
    hasActiveFilters: Boolean,
    selectedCategories: Set<StoreCategory>,
    selectedSigungu: String?,
    onlyBookmarked: Boolean,
    onClearAllFilters: () -> Unit,
    onToggleBookmarkFilter: () -> Unit,
    onOpenSigunguPicker: () -> Unit,
    onOpenCategoryPicker: () -> Unit,
    onCategoryToggle: (StoreCategory) -> Unit,
) {
    val categorySummaryLabel = when (selectedCategories.size) {
        0 -> "업종 12종"
        1 -> selectedCategories.first().shortLabel
        else -> {
            val firstSelected = StoreCategory.officialCategories.firstOrNull { it in selectedCategories }
                ?: selectedCategories.first()
            "${firstSelected.shortLabel} 외 ${selectedCategories.size - 1}"
        }
    }

    LazyRow(
        contentPadding = PaddingValues(horizontal = 14.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        if (hasActiveFilters) {
            item(key = "reset_all_filters") {
                FilterChip(
                    selected = false,
                    onClick = onClearAllFilters,
                    label = {
                        Text(
                            text = "초기화",
                            fontWeight = FontWeight.SemiBold,
                        )
                    },
                    leadingIcon = {
                        Icon(
                            imageVector = Icons.Filled.RestartAlt,
                            contentDescription = null,
                            modifier = Modifier.size(16.dp),
                        )
                    },
                    shape = RoundedCornerShape(12.dp),
                    colors = FilterChipDefaults.filterChipColors(
                        containerColor = MaterialTheme.colorScheme.errorContainer,
                        labelColor = MaterialTheme.colorScheme.onErrorContainer,
                        iconColor = MaterialTheme.colorScheme.onErrorContainer,
                    ),
                    elevation = FilterChipDefaults.filterChipElevation(
                        elevation = 3.dp,
                        pressedElevation = 5.dp,
                    ),
                    border = FilterChipDefaults.filterChipBorder(
                        enabled = true,
                        selected = false,
                        borderColor = MaterialTheme.colorScheme.error.copy(alpha = 0.45f),
                        borderWidth = 1.dp,
                    ),
                )
            }
        }
        item {
            MapOverlayFilterChip(
                selected = onlyBookmarked,
                onClick = onToggleBookmarkFilter,
                label = "즐겨찾기",
                leadingIcon = if (onlyBookmarked) Icons.Filled.Bookmark else Icons.Outlined.BookmarkBorder,
            )
        }
        item {
            MapOverlayFilterChip(
                selected = selectedSigungu != null,
                onClick = onOpenSigunguPicker,
                label = selectedSigungu ?: "지역 전체",
                leadingIcon = Icons.Outlined.LocationCity,
            )
        }
        item {
            MapOverlayFilterChip(
                selected = selectedCategories.isNotEmpty(),
                onClick = onOpenCategoryPicker,
                label = categorySummaryLabel,
                leadingIcon = Icons.Outlined.Category,
            )
        }
        items(StoreCategory.officialCategories, key = { it.code }) { category ->
            MapOverlayFilterChip(
                selected = category in selectedCategories,
                onClick = { onCategoryToggle(category) },
                label = category.shortLabel,
                leadingIcon = category.icon,
            )
        }
    }
}

/**
 * 지도 배경 위에서도 선명하게 읽히도록 완전 불투명 표면색·테두리·그림자를 적용한 상단 필터 칩.
 */
@Composable
private fun MapOverlayFilterChip(
    selected: Boolean,
    onClick: () -> Unit,
    label: String,
    leadingIcon: ImageVector? = null,
) {
    FilterChip(
        selected = selected,
        onClick = onClick,
        label = {
            Text(
                text = label,
                fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Medium,
            )
        },
        leadingIcon = leadingIcon?.let { icon ->
            {
                Icon(
                    imageVector = icon,
                    contentDescription = null,
                    modifier = Modifier.size(16.dp),
                )
            }
        },
        shape = RoundedCornerShape(12.dp),
        colors = FilterChipDefaults.filterChipColors(
            containerColor = MaterialTheme.colorScheme.surface,
            labelColor = MaterialTheme.colorScheme.onSurface,
            iconColor = MaterialTheme.colorScheme.primary,
            selectedContainerColor = MaterialTheme.colorScheme.primary,
            selectedLabelColor = MaterialTheme.colorScheme.onPrimary,
            selectedLeadingIconColor = MaterialTheme.colorScheme.onPrimary,
        ),
        elevation = FilterChipDefaults.filterChipElevation(
            elevation = 3.dp,
            pressedElevation = 5.dp,
        ),
        border = FilterChipDefaults.filterChipBorder(
            enabled = true,
            selected = selected,
            borderColor = MaterialTheme.colorScheme.outline.copy(alpha = 0.75f),
            selectedBorderColor = MaterialTheme.colorScheme.primary,
            borderWidth = 1.dp,
            selectedBorderWidth = 1.dp,
        ),
    )
}

@Composable
private fun StoreListBottomSheetContent(
    stores: List<Store>,
    storeNotes: Map<String, String>,
    filterResetKey: Any,
    displayMode: MapDisplayMode,
    sortOptionLabel: String,
    hasActiveFilters: Boolean,
    onToggleSort: () -> Unit,
    onClearAllFilters: () -> Unit,
    onStoreClick: (Store) -> Unit,
    onToggleBookmark: (String) -> Unit,
) {
    val screenHeightDp = LocalConfiguration.current.screenHeightDp
    val expandedSheetHeight = (screenHeightDp * 0.72f).dp.coerceIn(360.dp, 640.dp)
    val listState = rememberLazyListState()

    LaunchedEffect(filterResetKey) {
        if (listState.firstVisibleItemIndex > 0 || listState.firstVisibleItemScrollOffset > 0) {
            listState.scrollToItem(0)
        }
    }
    val subtitleHint = when (displayMode) {
        MapDisplayMode.SIGUNGU_BADGE -> "시·군을 누르거나 확대하면 사용처가 표시됩니다"
        MapDisplayMode.CLUSTER -> "지도를 더 확대하면 사용처 이름이 표시됩니다"
        MapDisplayMode.INDIVIDUAL_PIN -> "지도를 이동·축소하면 자동 갱신됩니다"
    }

    Column(
        modifier = Modifier
            .fillMaxWidth()
            .height(expandedSheetHeight),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp, vertical = 2.dp),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(
                modifier = Modifier
                    .weight(1f)
                    .padding(end = 8.dp),
            ) {
                Text(
                    text = "지도 내 사용처 ${stores.size}곳",
                    style = MaterialTheme.typography.titleMedium,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Text(
                    text = subtitleHint,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            TextButton(
                onClick = onToggleSort,
                contentPadding = PaddingValues(horizontal = 10.dp, vertical = 6.dp),
            ) {
                Icon(Icons.Outlined.SwapVert, contentDescription = null, modifier = Modifier.size(16.dp))
                Spacer(modifier = Modifier.width(4.dp))
                Text(
                    text = sortOptionLabel,
                    maxLines = 1,
                    softWrap = false,
                )
            }
        }
        HorizontalDivider()

        if (stores.isEmpty()) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(32.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Text(
                    text = "현재 지도 영역에 조건과 일치하는 사용처가 없습니다.\n지도를 축소하거나 필터를 조정해 보세요.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    textAlign = TextAlign.Center,
                )
                if (hasActiveFilters) {
                    Spacer(modifier = Modifier.height(12.dp))
                    OutlinedButton(onClick = onClearAllFilters) {
                        Icon(
                            imageVector = Icons.Filled.RestartAlt,
                            contentDescription = null,
                            modifier = Modifier.size(16.dp),
                        )
                        Spacer(modifier = Modifier.width(6.dp))
                        Text("필터 초기화")
                    }
                }
            }
        } else {
            LazyColumn(
                state = listState,
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(bottom = 24.dp),
            ) {
                items(stores, key = { it.id }) { store ->
                    StoreListItem(
                        store = store,
                        note = storeNotes[store.id],
                        onClick = { onStoreClick(store) },
                        onToggleBookmark = { onToggleBookmark(store.id) },
                    )
                    HorizontalDivider(color = MaterialTheme.colorScheme.surfaceVariant)
                }
            }
        }
    }
}

@Composable
private fun StoreListItem(
    store: Store,
    note: String?,
    onClick: () -> Unit,
    onToggleBookmark: () -> Unit,
) {
    val distanceLabel = DistanceCalculator.formatDistance(store.distanceMeters)
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onClick)
            .padding(horizontal = 16.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                CategoryBadge(category = store.category)
                if (distanceLabel != null) {
                    Text(
                        text = distanceLabel,
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.primary,
                        fontWeight = FontWeight.SemiBold,
                    )
                }
            }
            Spacer(modifier = Modifier.height(4.dp))
            Text(
                text = store.name,
                style = MaterialTheme.typography.titleSmall,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Text(
                text = store.address,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            if (!note.isNullOrBlank()) {
                Spacer(modifier = Modifier.height(3.dp))
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    Icon(
                        imageVector = Icons.Outlined.EditNote,
                        contentDescription = null,
                        tint = MaterialTheme.colorScheme.primary,
                        modifier = Modifier.size(14.dp),
                    )
                    Text(
                        text = note,
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.primary,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }
        }
        IconButton(onClick = onToggleBookmark) {
            Icon(
                imageVector = if (store.isBookmarked) Icons.Filled.Bookmark else Icons.Outlined.BookmarkBorder,
                contentDescription = "즐겨찾기",
                tint = if (store.isBookmarked) {
                    MaterialTheme.colorScheme.primary
                } else {
                    MaterialTheme.colorScheme.onSurfaceVariant
                },
            )
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun SigunguPickerSheet(
    selectedSigungu: String?,
    sigunguCounts: Map<String, Int>,
    onSelect: (String?) -> Unit,
    onDismiss: () -> Unit,
) {
    val numberFormat = remember { NumberFormat.getNumberInstance(Locale.KOREA) }
    ModalBottomSheet(onDismissRequest = onDismiss) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 20.dp)
                .padding(bottom = 24.dp),
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text("지역 선택 (전남 22개 시·군 + 전남 외)", style = MaterialTheme.typography.titleMedium)
                TextButton(onClick = { onSelect(null) }) { Text("전체") }
            }
            Spacer(modifier = Modifier.height(8.dp))
            LazyVerticalGrid(
                columns = GridCells.Fixed(3),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
                modifier = Modifier.height(380.dp),
            ) {
                items(JeonnamSigungu.regions, key = { it.name }) { region ->
                    val isSelected = selectedSigungu == region.name
                    val count = sigunguCounts[region.name]
                    Surface(
                        shape = RoundedCornerShape(10.dp),
                        color = if (isSelected) {
                            MaterialTheme.colorScheme.primary
                        } else {
                            MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.55f)
                        },
                        border = BorderStroke(
                            width = 1.dp,
                            color = if (isSelected) {
                                MaterialTheme.colorScheme.primary
                            } else {
                                MaterialTheme.colorScheme.outline.copy(alpha = 0.45f)
                            },
                        ),
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(10.dp))
                            .clickable { onSelect(region.name) },
                    ) {
                        Column(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(horizontal = 6.dp, vertical = 9.dp),
                            horizontalAlignment = Alignment.CenterHorizontally,
                        ) {
                            Text(
                                text = region.name,
                                style = MaterialTheme.typography.labelMedium,
                                color = if (isSelected) {
                                    MaterialTheme.colorScheme.onPrimary
                                } else {
                                    MaterialTheme.colorScheme.onSurface
                                },
                                fontWeight = if (isSelected) FontWeight.Bold else FontWeight.SemiBold,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                            if (count != null) {
                                Spacer(modifier = Modifier.height(2.dp))
                                Text(
                                    text = "${numberFormat.format(count)}곳",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = if (isSelected) {
                                        MaterialTheme.colorScheme.onPrimary.copy(alpha = 0.88f)
                                    } else {
                                        MaterialTheme.colorScheme.onSurfaceVariant
                                    },
                                    maxLines = 1,
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun CategoryPickerSheet(
    selectedCategories: Set<StoreCategory>,
    onToggle: (StoreCategory) -> Unit,
    onClearAll: () -> Unit,
    onDismiss: () -> Unit,
) {
    ModalBottomSheet(onDismissRequest = onDismiss) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 20.dp)
                .padding(bottom = 24.dp),
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text("업종 선택 (복수 선택)", style = MaterialTheme.typography.titleMedium)
                    Text(
                        text = if (selectedCategories.isEmpty()) {
                            "원하는 업종을 여러 개 선택할 수 있습니다."
                        } else {
                            "${selectedCategories.size}개 업종 선택됨"
                        },
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                TextButton(
                    onClick = onClearAll,
                    enabled = selectedCategories.isNotEmpty(),
                ) {
                    Text("전체 해제")
                }
            }
            Spacer(modifier = Modifier.height(10.dp))
            LazyVerticalGrid(
                columns = GridCells.Fixed(2),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
                modifier = Modifier.height(312.dp),
            ) {
                items(StoreCategory.officialCategories, key = { it.code }) { category ->
                    val isSelected = category in selectedCategories
                    FilterChip(
                        selected = isSelected,
                        onClick = { onToggle(category) },
                        leadingIcon = {
                            Icon(
                                imageVector = if (isSelected) Icons.Filled.Check else category.icon,
                                contentDescription = null,
                                modifier = Modifier.size(16.dp),
                            )
                        },
                        label = {
                            Text(
                                text = category.displayName,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                        },
                    )
                }
            }
            Spacer(modifier = Modifier.height(12.dp))
            Button(
                onClick = onDismiss,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text(
                    text = if (selectedCategories.isEmpty()) {
                        "전체 업종 보기"
                    } else {
                        "선택 완료 (${selectedCategories.size}개)"
                    },
                )
            }
        }
    }
}

@Composable
private fun MapViewModeToggle(
    selectedStyle: MapVisualStyle,
    onSelectStyle: (MapVisualStyle) -> Unit,
) {
    Surface(
        shape = RoundedCornerShape(14.dp),
        color = MaterialTheme.colorScheme.surface,
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outline.copy(alpha = 0.6f)),
        shadowElevation = 4.dp,
        modifier = Modifier.width(56.dp),
    ) {
        Column(modifier = Modifier.fillMaxWidth()) {
            MapViewModeToggleButton(
                icon = Icons.Outlined.Map,
                label = MapVisualStyle.NORMAL.label,
                selected = selectedStyle == MapVisualStyle.NORMAL,
                onClick = { onSelectStyle(MapVisualStyle.NORMAL) },
            )
            HorizontalDivider(color = MaterialTheme.colorScheme.outline.copy(alpha = 0.4f))
            MapViewModeToggleButton(
                icon = Icons.Outlined.SatelliteAlt,
                label = MapVisualStyle.SKYVIEW.label,
                selected = selectedStyle == MapVisualStyle.SKYVIEW,
                onClick = { onSelectStyle(MapVisualStyle.SKYVIEW) },
            )
        }
    }
}

@Composable
private fun MapViewModeToggleButton(
    icon: ImageVector,
    label: String,
    selected: Boolean,
    onClick: () -> Unit,
) {
    val bgColor = if (selected) {
        MaterialTheme.colorScheme.primary
    } else {
        MaterialTheme.colorScheme.surface
    }
    val contentColor = if (selected) {
        MaterialTheme.colorScheme.onPrimary
    } else {
        MaterialTheme.colorScheme.onSurfaceVariant
    }

    Column(
        modifier = Modifier
            .fillMaxWidth()
            .background(bgColor)
            .clickable(onClick = onClick)
            .padding(vertical = 8.dp, horizontal = 2.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        Icon(
            imageVector = icon,
            contentDescription = label,
            tint = contentColor,
            modifier = Modifier.size(19.dp),
        )
        Spacer(modifier = Modifier.height(2.dp))
        Text(
            text = label,
            color = contentColor,
            fontSize = 10.sp,
            lineHeight = 12.sp,
            fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium,
            maxLines = 1,
            softWrap = false,
        )
    }
}

@Composable
private fun MapZoomControls(
    onZoomIn: () -> Unit,
    onZoomOut: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Surface(
        modifier = modifier.width(44.dp),
        shape = RoundedCornerShape(14.dp),
        color = MaterialTheme.colorScheme.surface,
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outline.copy(alpha = 0.6f)),
        shadowElevation = 4.dp,
    ) {
        Column(
            modifier = Modifier.fillMaxWidth(),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            IconButton(
                onClick = onZoomIn,
                modifier = Modifier.size(44.dp),
            ) {
                Icon(
                    imageVector = Icons.Filled.Add,
                    contentDescription = "지도 확대",
                    tint = MaterialTheme.colorScheme.onSurface,
                    modifier = Modifier.size(20.dp),
                )
            }
            HorizontalDivider(color = MaterialTheme.colorScheme.outline.copy(alpha = 0.4f))
            IconButton(
                onClick = onZoomOut,
                modifier = Modifier.size(44.dp),
            ) {
                Icon(
                    imageVector = Icons.Filled.Remove,
                    contentDescription = "지도 축소",
                    tint = MaterialTheme.colorScheme.onSurface,
                    modifier = Modifier.size(20.dp),
                )
            }
        }
    }
}
