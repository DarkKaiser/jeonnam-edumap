package com.darkkaiser.jeonnamedumap.ui.main

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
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
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Bookmark
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Menu
import androidx.compose.material.icons.filled.MyLocation
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.outlined.BookmarkBorder
import androidx.compose.material.icons.outlined.Category
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material.icons.outlined.Layers
import androidx.compose.material.icons.outlined.LocationCity
import androidx.compose.material.icons.outlined.Map
import androidx.compose.material.icons.outlined.SatelliteAlt
import androidx.compose.material.icons.outlined.Streetview
import androidx.compose.material.icons.outlined.SwapVert
import androidx.compose.material.icons.outlined.Terrain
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
import androidx.compose.material3.RadioButton
import androidx.compose.material3.SheetValue
import androidx.compose.material3.SmallFloatingActionButton
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberBottomSheetScaffoldState
import androidx.compose.material3.rememberDrawerState
import androidx.compose.material3.rememberStandardBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.darkkaiser.jeonnamedumap.domain.model.JeonnamSigungu
import com.darkkaiser.jeonnamedumap.domain.model.MapVisualStyle
import com.darkkaiser.jeonnamedumap.domain.model.Store
import com.darkkaiser.jeonnamedumap.domain.model.StoreCategory
import com.darkkaiser.jeonnamedumap.domain.util.DistanceCalculator
import com.darkkaiser.jeonnamedumap.ui.detail.BuildingStoresSheet
import com.darkkaiser.jeonnamedumap.ui.detail.CategoryBadge
import com.darkkaiser.jeonnamedumap.ui.detail.ExternalMapIntents
import com.darkkaiser.jeonnamedumap.ui.detail.StoreDetailSheet
import com.darkkaiser.jeonnamedumap.ui.detail.icon
import com.darkkaiser.jeonnamedumap.ui.guide.AllowanceGuideSheet
import com.darkkaiser.jeonnamedumap.ui.map.KakaoMapContainer
import com.darkkaiser.jeonnamedumap.ui.menu.AppInfoSheet
import com.darkkaiser.jeonnamedumap.ui.menu.AppMenuDrawerSheet
import com.darkkaiser.jeonnamedumap.ui.search.SearchOverlayScreen
import com.darkkaiser.jeonnamedumap.ui.splash.SplashScreen
import kotlinx.coroutines.launch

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
    val coroutineScope = rememberCoroutineScope()
    val drawerState = rememberDrawerState(initialValue = DrawerValue.Closed)
    val snackbarHostState = remember { SnackbarHostState() }
    val scaffoldState = rememberBottomSheetScaffoldState(
        bottomSheetState = rememberStandardBottomSheetState(initialValue = SheetValue.PartiallyExpanded),
    )

    BackHandler(enabled = drawerState.isOpen) {
        coroutineScope.launch { drawerState.close() }
    }

    BackHandler(enabled = !drawerState.isOpen && uiState.isSearchActive) {
        viewModel.setSearchActive(false)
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
                datasetStats = uiState.datasetStats,
                syncMetadata = uiState.syncMetadata,
                isSyncing = uiState.isSyncing,
                syncProgress = uiState.syncProgress,
                syncStatusMessage = uiState.syncStatusMessage,
                isSyncStatusError = uiState.isSyncStatusError,
                syncFeedbackEventId = uiState.syncFeedbackEventId,
                onSelectExternalMap = viewModel::setExternalMapPreference,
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
                sheetPeekHeight = 164.dp,
                sheetShape = RoundedCornerShape(topStart = 20.dp, topEnd = 20.dp),
                snackbarHost = { SnackbarHost(snackbarHostState) },
                sheetContent = {
                    StoreListBottomSheetContent(
                        stores = uiState.storesInBounds,
                        sortOptionLabel = uiState.filter.sortOption.label,
                        onToggleSort = viewModel::toggleSortOption,
                        onStoreClick = { viewModel.onStoreSelected(it, moveCamera = true) },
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
                        isRoadviewMode = uiState.isRoadviewMode,
                        sigunguCounts = uiState.sigunguCounts,
                        storesInBounds = uiState.storesInBounds,
                        coordinateGroups = uiState.coordinateGroups,
                        userLocation = uiState.userLocation,
                        pendingCameraCommand = uiState.pendingCameraCommand,
                        onCameraCommandConsumed = viewModel::consumeCameraCommand,
                        onCameraIdle = viewModel::onCameraIdle,
                        onSigunguBadgeClick = viewModel::onSigunguBadgeClicked,
                        onStorePinClick = { viewModel.onStoreSelected(it, moveCamera = false) },
                        onBuildingGroupClick = viewModel::onBuildingGroupSelected,
                        onRoadviewMapClick = { lat, lng ->
                            ExternalMapIntents.openKakaoRoadview(context, lat, lng)
                        },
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
                            selectedCategories = uiState.filter.selectedCategories,
                            selectedSigungu = uiState.filter.selectedSigungu,
                            onlyBookmarked = uiState.filter.onlyBookmarked,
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
                            if (uiState.isRoadviewMode) {
                                Surface(
                                    shape = RoundedCornerShape(999.dp),
                                    color = MaterialTheme.colorScheme.primary,
                                    shadowElevation = 4.dp,
                                    modifier = Modifier.clickable { viewModel.setRoadviewMode(false) },
                                ) {
                                    Row(
                                        modifier = Modifier.padding(horizontal = 14.dp, vertical = 6.dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        Icon(
                                            imageVector = Icons.Outlined.Streetview,
                                            contentDescription = null,
                                            tint = MaterialTheme.colorScheme.onPrimary,
                                            modifier = Modifier.size(16.dp),
                                        )
                                        Spacer(modifier = Modifier.width(6.dp))
                                        Text(
                                            text = "로드뷰 모드 · 파란 도로를 탭하세요",
                                            style = MaterialTheme.typography.labelMedium,
                                            color = MaterialTheme.colorScheme.onPrimary,
                                            fontWeight = FontWeight.SemiBold,
                                        )
                                        Spacer(modifier = Modifier.width(6.dp))
                                        Icon(
                                            imageVector = Icons.Filled.Close,
                                            contentDescription = "로드뷰 모드 종료",
                                            tint = MaterialTheme.colorScheme.onPrimary,
                                            modifier = Modifier.size(15.dp),
                                        )
                                    }
                                }
                            } else {
                                Surface(
                                    shape = RoundedCornerShape(999.dp),
                                    color = MaterialTheme.colorScheme.surface,
                                    border = BorderStroke(
                                        width = 1.dp,
                                        color = MaterialTheme.colorScheme.outline.copy(alpha = 0.55f),
                                    ),
                                    shadowElevation = 4.dp,
                                ) {
                                    Text(
                                        text = "현재 지도 사용처 ${uiState.totalCountInBounds}곳",
                                        style = MaterialTheme.typography.labelMedium,
                                        color = MaterialTheme.colorScheme.onSurface,
                                        fontWeight = FontWeight.SemiBold,
                                        modifier = Modifier.padding(horizontal = 14.dp, vertical = 6.dp),
                                    )
                                }
                            }
                        }
                    }

                    // 우측 하단 지도 컨트롤 버튼 (지도 유형 / 로드뷰 / 내 위치)
                    Column(
                        modifier = Modifier
                            .align(Alignment.BottomEnd)
                            .padding(end = 16.dp, bottom = 16.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        SmallFloatingActionButton(
                            onClick = { viewModel.setShowMapLayerSheet(true) },
                            containerColor = if (uiState.mapVisualStyle != MapVisualStyle.NORMAL) {
                                MaterialTheme.colorScheme.primary
                            } else {
                                MaterialTheme.colorScheme.surface
                            },
                            contentColor = if (uiState.mapVisualStyle != MapVisualStyle.NORMAL) {
                                MaterialTheme.colorScheme.onPrimary
                            } else {
                                MaterialTheme.colorScheme.onSurface
                            },
                        ) {
                            Icon(Icons.Outlined.Layers, contentDescription = "지도 유형 변경")
                        }

                        SmallFloatingActionButton(
                            onClick = viewModel::toggleRoadviewMode,
                            containerColor = if (uiState.isRoadviewMode) {
                                MaterialTheme.colorScheme.primary
                            } else {
                                MaterialTheme.colorScheme.surface
                            },
                            contentColor = if (uiState.isRoadviewMode) {
                                MaterialTheme.colorScheme.onPrimary
                            } else {
                                MaterialTheme.colorScheme.onSurface
                            },
                        ) {
                            Icon(Icons.Outlined.Streetview, contentDescription = "로드뷰 도로 표시")
                        }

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
                            contentColor = MaterialTheme.colorScheme.primary,
                        ) {
                            Icon(Icons.Filled.MyLocation, contentDescription = "내 위치로 이동")
                        }
                    }
                }
            }

            // 전체 화면 검색 오버레이
            if (uiState.isSearchActive) {
                val activeFilters = buildList {
                    if (uiState.filter.onlyBookmarked) add("즐겨찾기")
                    uiState.filter.selectedSigungu?.let { add(it) }
                    if (uiState.filter.selectedCategories.isNotEmpty()) {
                        val catText = if (uiState.filter.selectedCategories.size == 1) {
                            uiState.filter.selectedCategories.first().shortLabel
                        } else {
                            "업종 ${uiState.filter.selectedCategories.size}개"
                        }
                        add(catText)
                    }
                }.joinToString(" · ").ifBlank { null }

                SearchOverlayScreen(
                    query = uiState.filter.query,
                    recentSearches = uiState.recentSearches,
                    results = uiState.searchResults,
                    showResultsWhenBlank = uiState.filter.selectedSigungu == JeonnamSigungu.OUTSIDE_JEONNAM,
                    activeFilterSummary = activeFilters,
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

            // 지도 보기(일반/스카이뷰/하이브리드/로드뷰) 설정 시트
            if (uiState.showMapLayerSheet) {
                MapLayerPickerSheet(
                    selectedStyle = uiState.mapVisualStyle,
                    isRoadviewMode = uiState.isRoadviewMode,
                    onSelectStyle = viewModel::setMapVisualStyle,
                    onToggleRoadviewMode = viewModel::setRoadviewMode,
                    onDismiss = { viewModel.setShowMapLayerSheet(false) },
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
    selectedCategories: Set<StoreCategory>,
    selectedSigungu: String?,
    onlyBookmarked: Boolean,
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
    sortOptionLabel: String,
    onToggleSort: () -> Unit,
    onStoreClick: (Store) -> Unit,
    onToggleBookmark: (String) -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .height(420.dp),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp, vertical = 4.dp),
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
                    text = "지도를 이동·축소하면 자동 갱신됩니다",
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
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(32.dp),
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    text = "현재 지도 영역에 조건과 일치하는 사용처가 없습니다.\n지도를 축소하거나 필터를 조정해 보세요.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        } else {
            LazyColumn(
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(bottom = 24.dp),
            ) {
                items(stores, key = { it.id }) { store ->
                    StoreListItem(
                        store = store,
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
    onSelect: (String?) -> Unit,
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
                Text("지역 선택 (전남 22개 시·군 + 전남 외)", style = MaterialTheme.typography.titleMedium)
                TextButton(onClick = { onSelect(null) }) { Text("전체") }
            }
            Spacer(modifier = Modifier.height(8.dp))
            LazyVerticalGrid(
                columns = GridCells.Fixed(3),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
                modifier = Modifier.height(340.dp),
            ) {
                items(JeonnamSigungu.regions, key = { it.name }) { region ->
                    FilterChip(
                        selected = selectedSigungu == region.name,
                        onClick = { onSelect(region.name) },
                        label = {
                            Text(
                                text = region.name,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                        },
                    )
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

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun MapLayerPickerSheet(
    selectedStyle: MapVisualStyle,
    isRoadviewMode: Boolean,
    onSelectStyle: (MapVisualStyle) -> Unit,
    onToggleRoadviewMode: (Boolean) -> Unit,
    onDismiss: () -> Unit,
) {
    ModalBottomSheet(onDismissRequest = onDismiss) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 20.dp)
                .padding(bottom = 28.dp),
        ) {
            Text(
                text = "지도 보기 설정",
                style = MaterialTheme.typography.titleMedium,
            )
            Spacer(modifier = Modifier.height(12.dp))

            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                MapVisualStyle.entries.forEach { style ->
                    val isSelected = style == selectedStyle
                    val icon = when (style) {
                        MapVisualStyle.NORMAL -> Icons.Outlined.Map
                        MapVisualStyle.SKYVIEW -> Icons.Outlined.SatelliteAlt
                        MapVisualStyle.HYBRID -> Icons.Outlined.Terrain
                    }
                    Surface(
                        shape = RoundedCornerShape(12.dp),
                        color = if (isSelected) {
                            MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.55f)
                        } else {
                            MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.45f)
                        },
                        border = BorderStroke(
                            width = if (isSelected) 1.5.dp else 1.dp,
                            color = if (isSelected) {
                                MaterialTheme.colorScheme.primary
                            } else {
                                MaterialTheme.colorScheme.outline.copy(alpha = 0.45f)
                            },
                        ),
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(12.dp))
                            .clickable { onSelectStyle(style) },
                    ) {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(horizontal = 12.dp, vertical = 10.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Icon(
                                imageVector = icon,
                                contentDescription = null,
                                tint = if (isSelected) {
                                    MaterialTheme.colorScheme.primary
                                } else {
                                    MaterialTheme.colorScheme.onSurfaceVariant
                                },
                                modifier = Modifier.size(22.dp),
                            )
                            Spacer(modifier = Modifier.width(12.dp))
                            Column(modifier = Modifier.weight(1f)) {
                                Text(
                                    text = style.label,
                                    style = MaterialTheme.typography.titleSmall,
                                    color = MaterialTheme.colorScheme.onSurface,
                                )
                                Text(
                                    text = style.description,
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                            RadioButton(
                                selected = isSelected,
                                onClick = null,
                            )
                        }
                    }
                }
            }

            Spacer(modifier = Modifier.height(14.dp))
            HorizontalDivider()
            Spacer(modifier = Modifier.height(12.dp))

            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(12.dp))
                    .clickable { onToggleRoadviewMode(!isRoadviewMode) }
                    .padding(vertical = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(
                    imageVector = Icons.Outlined.Streetview,
                    contentDescription = null,
                    tint = if (isRoadviewMode) {
                        MaterialTheme.colorScheme.primary
                    } else {
                        MaterialTheme.colorScheme.onSurfaceVariant
                    },
                    modifier = Modifier.size(22.dp),
                )
                Spacer(modifier = Modifier.width(12.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = "로드뷰 도로 표시",
                        style = MaterialTheme.typography.titleSmall,
                    )
                    Text(
                        text = "지도 위 파란 도로를 탭하면 카카오 로드뷰가 열립니다.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                Switch(
                    checked = isRoadviewMode,
                    onCheckedChange = onToggleRoadviewMode,
                )
            }
        }
    }
}
