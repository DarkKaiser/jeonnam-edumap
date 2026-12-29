package com.darkkaiser.jeonnamedumap.ui.main

import android.app.Activity
import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.asPaddingValues
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowLeft
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Bookmark
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.KeyboardArrowUp
import androidx.compose.material.icons.filled.LocationDisabled
import androidx.compose.material.icons.filled.Menu
import androidx.compose.material.icons.filled.MyLocation
import androidx.compose.material.icons.filled.Remove
import androidx.compose.material.icons.filled.RestartAlt
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.outlined.BookmarkBorder
import androidx.compose.material.icons.outlined.Category
import androidx.compose.material.icons.outlined.Directions
import androidx.compose.material.icons.outlined.EditNote
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material.icons.outlined.LocationCity
import androidx.compose.material.icons.outlined.LocationOff
import androidx.compose.material.icons.outlined.LocationSearching
import androidx.compose.material.icons.outlined.Map
import androidx.compose.material.icons.outlined.Public
import androidx.compose.material.icons.outlined.SatelliteAlt
import androidx.compose.material.icons.outlined.Share
import androidx.compose.material.icons.outlined.SwapVert
import androidx.compose.material.icons.outlined.WifiOff
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.AlertDialogDefaults
import androidx.compose.material3.AssistChip
import androidx.compose.material3.BasicAlertDialog
import androidx.compose.material3.BottomSheetScaffold
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DrawerValue
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.InputChip
import androidx.compose.material3.LocalMinimumInteractiveComponentSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.ModalNavigationDrawer
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.SheetValue
import androidx.compose.material3.SmallFloatingActionButton
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberBottomSheetScaffoldState
import androidx.compose.material3.rememberDrawerState
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.material3.rememberStandardBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.darkkaiser.jeonnamedumap.domain.model.ExternalMapPreference
import com.darkkaiser.jeonnamedumap.domain.model.JeonnamSigungu
import com.darkkaiser.jeonnamedumap.domain.model.LatLngPoint
import com.darkkaiser.jeonnamedumap.domain.model.MapDisplayMode
import com.darkkaiser.jeonnamedumap.domain.model.MapVisualStyle
import com.darkkaiser.jeonnamedumap.domain.model.Store
import com.darkkaiser.jeonnamedumap.domain.model.StoreCategory
import com.darkkaiser.jeonnamedumap.domain.model.TravelMode
import com.darkkaiser.jeonnamedumap.domain.util.DistanceCalculator
import com.darkkaiser.jeonnamedumap.ui.common.StoreRowItem
import com.darkkaiser.jeonnamedumap.ui.detail.BuildingStoresSheet
import com.darkkaiser.jeonnamedumap.ui.detail.CategoryBadge
import com.darkkaiser.jeonnamedumap.ui.detail.ExternalMapIntents
import com.darkkaiser.jeonnamedumap.ui.detail.StoreDetailSheet
import com.darkkaiser.jeonnamedumap.ui.detail.icon
import com.darkkaiser.jeonnamedumap.ui.guide.AllowanceGuideSheet
import com.darkkaiser.jeonnamedumap.ui.map.KakaoMapContainer
import com.darkkaiser.jeonnamedumap.ui.menu.AppInfoSheet
import com.darkkaiser.jeonnamedumap.ui.menu.AppMenuDrawerSheet
import com.darkkaiser.jeonnamedumap.ui.menu.BookmarksSheet
import com.darkkaiser.jeonnamedumap.ui.search.SearchOverlayScreen
import com.darkkaiser.jeonnamedumap.ui.splash.SplashScreen
import com.darkkaiser.jeonnamedumap.ui.theme.LocalIsDarkTheme
import kotlinx.coroutines.launch
import java.text.NumberFormat
import java.util.Locale

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun MainScreen(
    viewModel: MainMapViewModel,
    locationStatus: LocationUiStatus,
    locationFeedbackMessage: String? = null,
    locationFeedbackEventId: Long = 0L,
    onLocationFeedbackConsumed: () -> Unit = {},
    onMyLocationAction: () -> Unit,
) {
    val uiState by viewModel.uiState.collectAsStateWithLifecycle()

    if (uiState.isSplashVisible) {
        SplashScreen(syncProgressFlow = viewModel.syncProgress)
        return
    }

    val context = LocalContext.current
    val haptic = LocalHapticFeedback.current
    val density = LocalDensity.current
    val isOffline = rememberIsOffline()
    val coroutineScope = rememberCoroutineScope()
    val drawerState = rememberDrawerState(initialValue = DrawerValue.Closed)
    val snackbarHostState = remember { SnackbarHostState() }
    val searchSnackbarHostState = remember { SnackbarHostState() }
    val scaffoldState = rememberBottomSheetScaffoldState(
        bottomSheetState = rememberStandardBottomSheetState(initialValue = SheetValue.PartiallyExpanded),
    )
    var lastBackPressedAt by remember { mutableLongStateOf(0L) }
    var topOverlayHeightPx by remember { mutableIntStateOf(0) }
    var previewCardHeightPx by remember { mutableIntStateOf(0) }
    var pendingDirectionStore by remember { mutableStateOf<Store?>(null) }
    // 즐겨찾기·메모·최근 시트에서 상세 확인 후 복귀 및 화면 회전 시 상태 보존용 호이스팅 상태
    var bookmarksSelectedTab by rememberSaveable { mutableIntStateOf(0) }
    var bookmarksCategoryCode by rememberSaveable { mutableStateOf<String?>(null) }
    var bookmarksSearchQuery by rememberSaveable { mutableStateOf("") }
    var bookmarksSortMode by rememberSaveable { mutableIntStateOf(0) }
    val bookmarksListState = rememberLazyListState()
    val resetBookmarksSheetState: () -> Unit = {
        bookmarksSelectedTab = 0
        bookmarksCategoryCode = null
        bookmarksSearchQuery = ""
        bookmarksSortMode = 0
        coroutineScope.launch { bookmarksListState.scrollToItem(0) }
    }
    val isSheetExpanded = scaffoldState.bottomSheetState.currentValue == SheetValue.Expanded
    val hasPreviewCard = uiState.previewStore != null

    val navBottomDp = WindowInsets.navigationBars.asPaddingValues().calculateBottomPadding()
    val configuration = LocalConfiguration.current
    val fontScale = configuration.fontScale.coerceIn(1.0f, 1.4f)
    val isCompactHeight = configuration.screenHeightDp < 520
    val dynamicSheetPeekHeight = (102.dp * fontScale.coerceAtMost(1.35f)) + navBottomDp
    val hasGeocodedMatchingResult = remember(uiState.searchResults) {
        uiState.searchResults.any { it.hasLocation }
    }
    val ungeocodedMatchingCount = uiState.ungeocodedMatchingCount

    val activeSnackbarHostState = if (uiState.isSearchActive) searchSnackbarHostState else snackbarHostState

    val showUndoSnackbar: (message: String, onUndo: () -> Unit) -> Unit = { message, onUndo ->
        coroutineScope.launch {
            activeSnackbarHostState.currentSnackbarData?.dismiss()
            val result = activeSnackbarHostState.showSnackbar(
                message = message,
                actionLabel = "실행 취소",
                duration = SnackbarDuration.Short,
            )
            if (result == SnackbarResult.ActionPerformed) {
                onUndo()
            }
        }
    }

    val showInfoSnackbar: (String) -> Unit = { message ->
        coroutineScope.launch {
            activeSnackbarHostState.currentSnackbarData?.dismiss()
            activeSnackbarHostState.showSnackbar(
                message = message,
                duration = SnackbarDuration.Short,
            )
        }
    }

    val showLocationForSortSnackbar: () -> Unit = {
        coroutineScope.launch {
            activeSnackbarHostState.currentSnackbarData?.dismiss()
            val result = activeSnackbarHostState.showSnackbar(
                message = "현재 위치를 켜면 가까운 순으로 정렬할 수 있어요.",
                actionLabel = "위치 켜기",
                duration = SnackbarDuration.Short,
            )
            if (result == SnackbarResult.ActionPerformed) {
                onMyLocationAction()
            }
        }
    }

    val handleToggleBookmarkWithUndo: (Store) -> Unit = { store ->
        val wasBookmarked = store.isBookmarked
        viewModel.toggleBookmark(store.id)
        if (wasBookmarked) {
            showUndoSnackbar("'${store.name}' 즐겨찾기를 해제했습니다.") {
                viewModel.toggleBookmark(store.id)
            }
        }
    }

    val handleQuickDirections: (Store) -> Unit = { store ->
        when (val resolved = ExternalMapIntents.resolveQuickDirectionsApp(context, uiState.externalMapPreference)) {
            ExternalMapPreference.NAVER ->
                ExternalMapIntents.openNaverDirections(context, store, uiState.travelMode)
            ExternalMapPreference.KAKAO ->
                ExternalMapIntents.openKakaoDirections(context, store, uiState.travelMode)
            ExternalMapPreference.BOTH, null ->
                pendingDirectionStore = store
        }
    }

    // 하단 목록 시트가 펼쳐질 때 잔존 프리뷰 카드를 정리해 뒤로가기 및 상태 충돌을 방지한다.
    LaunchedEffect(isSheetExpanded) {
        if (isSheetExpanded && hasPreviewCard) {
            viewModel.dismissStorePreview()
        }
    }

    BackHandler(enabled = drawerState.isOpen) {
        coroutineScope.launch { drawerState.close() }
    }

    BackHandler(enabled = !drawerState.isOpen && uiState.isSearchActive) {
        viewModel.setSearchActive(false)
    }

    // 하단 목록 시트가 펼쳐진 상태에서 뒤로가기 시 시트를 먼저 접는다.
    BackHandler(enabled = !drawerState.isOpen && !uiState.isSearchActive && isSheetExpanded) {
        coroutineScope.launch { scaffoldState.bottomSheetState.partialExpand() }
    }

    // 프리뷰 카드가 열려 있으면 뒤로가기 시 닫는다.
    BackHandler(enabled = !drawerState.isOpen && !uiState.isSearchActive && !isSheetExpanded && hasPreviewCard) {
        viewModel.dismissStorePreview()
    }

    // 메인 지도 화면에서 실수로 뒤로가기 눌러 종료되는 것을 방지한다.
    BackHandler(enabled = !drawerState.isOpen && !uiState.isSearchActive && !hasPreviewCard && !isSheetExpanded) {
        val now = System.currentTimeMillis()
        if (now - lastBackPressedAt <= 2_000L) {
            (context as? Activity)?.finish()
        } else {
            lastBackPressedAt = now
            showInfoSnackbar("한 번 더 누르면 앱이 종료됩니다.")
        }
    }

    LaunchedEffect(locationFeedbackEventId) {
        val msg = locationFeedbackMessage ?: return@LaunchedEffect
        if (locationFeedbackEventId > 0L) {
            showInfoSnackbar(msg)
            onLocationFeedbackConsumed()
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
                mapVisualStyle = uiState.mapVisualStyle,
                defaultSigungu = uiState.defaultSigungu,
                bookmarkedCount = uiState.bookmarkedStores.size,
                notedCount = uiState.notedStores.size,
                recentViewedCount = uiState.recentViewedStores.size,
                datasetStats = uiState.datasetStats,
                syncMetadata = uiState.syncMetadata,
                isSyncing = uiState.isSyncing,
                syncProgressFlow = viewModel.syncProgress,
                syncStatusMessage = uiState.syncStatusMessage,
                isSyncStatusError = uiState.isSyncStatusError,
                syncFeedbackEventId = uiState.syncFeedbackEventId,
                onSelectExternalMap = viewModel::setExternalMapPreference,
                onSelectThemeMode = viewModel::setAppThemeMode,
                onSelectMapVisualStyle = viewModel::setMapVisualStyle,
                onOpenSigunguPicker = {
                    coroutineScope.launch { drawerState.close() }
                    viewModel.setShowSigunguPicker(true, isDefaultMode = true)
                },
                onClearDefaultSigungu = { viewModel.setDefaultSigungu(null) },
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
                sheetPeekHeight = dynamicSheetPeekHeight,
                sheetShape = RoundedCornerShape(topStart = 20.dp, topEnd = 20.dp),
                snackbarHost = {
                    SnackbarHost(
                        hostState = snackbarHostState,
                        modifier = Modifier.navigationBarsPadding(),
                    )
                },
                sheetContent = {
                    StoreListBottomSheetContent(
                        stores = uiState.storesInBounds,
                        storeNotes = uiState.storeNotes,
                        filter = uiState.filter,
                        filterResetKey = uiState.filter,
                        sortOptionLabel = uiState.filter.sortOption.label,
                        hasActiveFilters = uiState.filter.hasActiveFilters,
                        totalMatchingCount = uiState.searchResults.size,
                        ungeocodedMatchingCount = ungeocodedMatchingCount,
                        hasGeocodedMatchingResult = hasGeocodedMatchingResult,
                        hasUserLocation = uiState.userLocation != null,
                        isExpanded = isSheetExpanded,
                        onToggleExpand = {
                            coroutineScope.launch {
                                if (isSheetExpanded) {
                                    scaffoldState.bottomSheetState.partialExpand()
                                } else {
                                    scaffoldState.bottomSheetState.expand()
                                }
                            }
                        },
                        onToggleSort = viewModel::toggleSortOption,
                        onRequestLocationForSort = showLocationForSortSnackbar,
                        onFitMatchingStores = {
                            coroutineScope.launch { scaffoldState.bottomSheetState.partialExpand() }
                            viewModel.fitCameraToSearchResults()
                        },
                        onOpenSearchResults = {
                            coroutineScope.launch { scaffoldState.bottomSheetState.partialExpand() }
                            viewModel.setSearchActive(true)
                        },
                        onOpenUngeocodedResults = {
                            coroutineScope.launch { scaffoldState.bottomSheetState.partialExpand() }
                            viewModel.openSearchWithUngeocodedOnly()
                        },
                        onClearQuery = { viewModel.onQueryChanged("") },
                        onClearSigungu = { viewModel.onSigunguSelected(null) },
                        onRemoveCategory = viewModel::onCategoryToggled,
                        onClearBookmarked = {
                            if (uiState.filter.onlyBookmarked) viewModel.toggleOnlyBookmarked()
                        },
                        onClearMapScope = viewModel::clearMapScopeMode,
                        onClearAllFilters = {
                            haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                            viewModel.clearAllFilters()
                        },
                        onResetToJeonnamOverview = {
                            coroutineScope.launch { scaffoldState.bottomSheetState.partialExpand() }
                            viewModel.resetToJeonnamOverview()
                        },
                        onMoveToMyLocation = {
                            coroutineScope.launch { scaffoldState.bottomSheetState.partialExpand() }
                            onMyLocationAction()
                        },
                        onStoreClick = { store ->
                            coroutineScope.launch { scaffoldState.bottomSheetState.partialExpand() }
                            viewModel.onStoreSelected(store, moveCamera = true)
                        },
                        onToggleBookmark = handleToggleBookmarkWithUndo,
                        onQuickDirections = handleQuickDirections,
                    )
                },
            ) { innerPadding ->
                val extraBottomPaddingPx = if (hasPreviewCard) {
                    previewCardHeightPx + with(density) { 12.dp.roundToPx() }
                } else {
                    0
                }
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
                        clusterItems = uiState.clusterItems,
                        selectedStore = uiState.selectedStore,
                        userLocation = uiState.userLocation,
                        pendingCameraCommand = uiState.pendingCameraCommand,
                        onCameraCommandConsumed = viewModel::consumeCameraCommand,
                        pendingBoundsCommand = uiState.pendingBoundsCommand,
                        onBoundsCommandConsumed = viewModel::consumeBoundsCommand,
                        pendingZoomCommand = uiState.pendingZoomCommand,
                        onZoomCommandConsumed = viewModel::consumeZoomCommand,
                        onCameraIdle = viewModel::onCameraIdle,
                        onSigunguBadgeClick = viewModel::onSigunguBadgeClicked,
                        onStorePinClick = { store ->
                            haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                            viewModel.onStorePinSelected(store, moveCamera = true)
                        },
                        onBuildingGroupClick = { group ->
                            haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                            viewModel.onBuildingGroupSelected(group)
                        },
                        onMapClick = {
                            if (uiState.previewStore != null) {
                                viewModel.dismissStorePreview()
                            }
                        },
                        onOpenSearch = { viewModel.setSearchActive(true) },
                        onOpenBookmarks = { viewModel.setShowBookmarksSheet(true) },
                        topPaddingPx = topOverlayHeightPx,
                        bottomPaddingPx = extraBottomPaddingPx,
                    )

                    // 상단 상태바 시인성 보호 스크림 (스카이뷰/밝은 지도 타일 모두에서 상태바 아이콘 판독 보조)
                    val scrimBaseColor = if (uiState.mapVisualStyle == MapVisualStyle.SKYVIEW) {
                        Color.Black.copy(alpha = 0.45f)
                    } else {
                        MaterialTheme.colorScheme.background.copy(alpha = 0.55f)
                    }
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(52.dp)
                            .align(Alignment.TopCenter)
                            .background(
                                Brush.verticalGradient(
                                    colors = listOf(scrimBaseColor, Color.Transparent),
                                ),
                            ),
                    )

                    // 상단 2단 슬림 오버레이: 검색바 + 필터 칩바 (+ 오프라인 상태 시 안내 배지)
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .statusBarsPadding()
                            .padding(top = 8.dp)
                            .onGloballyPositioned { coords ->
                                topOverlayHeightPx = coords.size.height
                            },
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
                            mapScopeMode = uiState.filter.mapScopeMode,
                            savedCount = uiState.bookmarkedStores.size + uiState.notedStores.size,
                            onClearAllFilters = {
                                haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                                viewModel.clearAllFilters()
                            },
                            onToggleBookmarkFilter = {
                                haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                                viewModel.toggleOnlyBookmarked()
                            },
                            onClearMapScope = {
                                haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                                viewModel.clearMapScopeMode()
                            },
                            onOpenBookmarksSheet = {
                                haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                                viewModel.setShowBookmarksSheet(true)
                            },
                            onOpenSigunguPicker = { viewModel.setShowSigunguPicker(true) },
                            onOpenCategoryPicker = { viewModel.setShowCategoryPicker(true) },
                            onCategoryToggle = { category ->
                                haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                                viewModel.onCategoryToggled(category)
                            },
                        )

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
                                    modifier = Modifier
                                        .defaultMinSize(minHeight = 40.dp)
                                        .clip(RoundedCornerShape(999.dp))
                                        .clickable {
                                            haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                                            viewModel.setSearchActive(true)
                                        },
                                ) {
                                    Row(
                                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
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
                                            text = "오프라인 상태 · 검색으로 바로 이동",
                                            style = MaterialTheme.typography.labelSmall,
                                            color = MaterialTheme.colorScheme.onErrorContainer,
                                            fontWeight = FontWeight.SemiBold,
                                        )
                                        Icon(
                                            imageVector = Icons.AutoMirrored.Filled.KeyboardArrowRight,
                                            contentDescription = null,
                                            tint = MaterialTheme.colorScheme.onErrorContainer,
                                            modifier = Modifier.size(15.dp),
                                        )
                                    }
                                }
                            }
                        }

                        // 광역(시·군) 또는 클러스터 단계, 또는 현재 영역 0건일 때 탈출/확대 안내 배지 노출
                        val hasOtherRegionMatches = uiState.storesInBounds.isEmpty() &&
                            uiState.filter.hasActiveFilters &&
                            uiState.searchResults.isNotEmpty()
                        val zoomHintText = when {
                            hasOtherRegionMatches ->
                                "다른 지역에 ${uiState.searchResults.size}곳 있음 · 이동"
                            uiState.displayMode == MapDisplayMode.SIGUNGU_BADGE ->
                                "시·군을 누르거나 확대하면 사용처가 표시돼요"
                            uiState.displayMode == MapDisplayMode.CLUSTER ->
                                "지도를 더 확대하면 사용처 이름이 표시돼요"
                            else -> null
                        }
                        AnimatedVisibility(
                            visible = zoomHintText != null && (!isOffline || hasOtherRegionMatches) && !hasPreviewCard,
                            enter = fadeIn(),
                            exit = fadeOut(),
                        ) {
                            if (zoomHintText != null) {
                                Column {
                                    Spacer(modifier = Modifier.height(6.dp))
                                    Box(
                                        modifier = Modifier.fillMaxWidth(),
                                        contentAlignment = Alignment.Center,
                                    ) {
                                        Surface(
                                            shape = RoundedCornerShape(999.dp),
                                            color = if (hasOtherRegionMatches) {
                                                MaterialTheme.colorScheme.primary.copy(alpha = 0.94f)
                                            } else {
                                                MaterialTheme.colorScheme.inverseSurface.copy(alpha = 0.82f)
                                            },
                                            shadowElevation = 2.dp,
                                            modifier = Modifier
                                                .defaultMinSize(minHeight = 40.dp)
                                                .clip(RoundedCornerShape(999.dp))
                                                .clickable {
                                                    haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                                                    if (hasOtherRegionMatches) {
                                                        if (!isOffline && hasGeocodedMatchingResult) {
                                                            viewModel.fitCameraToSearchResults()
                                                        } else {
                                                            viewModel.setSearchActive(true)
                                                        }
                                                    } else {
                                                        viewModel.requestZoomIn()
                                                    }
                                                },
                                        ) {
                                            Row(
                                                modifier = Modifier.padding(horizontal = 12.dp, vertical = 5.dp),
                                                verticalAlignment = Alignment.CenterVertically,
                                                horizontalArrangement = Arrangement.spacedBy(4.dp),
                                            ) {
                                                Icon(
                                                    imageVector = if (hasOtherRegionMatches) {
                                                        Icons.Outlined.Public
                                                    } else {
                                                        Icons.Filled.Add
                                                    },
                                                    contentDescription = null,
                                                    tint = if (hasOtherRegionMatches) {
                                                        MaterialTheme.colorScheme.onPrimary
                                                    } else {
                                                        MaterialTheme.colorScheme.inverseOnSurface
                                                    },
                                                    modifier = Modifier.size(13.dp),
                                                )
                                                Text(
                                                    text = zoomHintText,
                                                    style = MaterialTheme.typography.labelSmall,
                                                    color = if (hasOtherRegionMatches) {
                                                        MaterialTheme.colorScheme.onPrimary
                                                    } else {
                                                        MaterialTheme.colorScheme.inverseOnSurface
                                                    },
                                                    fontWeight = if (hasOtherRegionMatches) FontWeight.SemiBold else FontWeight.Medium,
                                                )
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // 하단 플로팅 컨트롤 영역 (프리뷰 카드가 열려 있으면 그 위로 자연스럽게 배치)
                    val controlsBottomOffset = if (hasPreviewCard) {
                        with(density) { previewCardHeightPx.toDp() } + 20.dp
                    } else {
                        16.dp
                    }

                    // 좌측 하단 한 손용 지도 확대/축소(+/-) 컨트롤 (프리뷰 카드·컴팩트 높이에서는 겹침 방지를 위해 숨김)
                    AnimatedVisibility(
                        visible = !hasPreviewCard && !isCompactHeight,
                        enter = fadeIn(),
                        exit = fadeOut(),
                        modifier = Modifier
                            .align(Alignment.BottomStart)
                            .padding(start = 16.dp, bottom = controlsBottomOffset),
                    ) {
                        MapZoomControls(
                            onZoomIn = {
                                haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                                viewModel.requestZoomIn()
                            },
                            onZoomOut = {
                                haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                                viewModel.requestZoomOut()
                            },
                        )
                    }

                    // 우측 하단 지도 컨트롤 (프리뷰 카드·컴팩트 높이에서는 뷰 전환 토글을 숨겨 상단 오버레이와 겹침 방지)
                    Column(
                        modifier = Modifier
                            .align(Alignment.BottomEnd)
                            .padding(end = 16.dp, bottom = controlsBottomOffset),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        AnimatedVisibility(
                            visible = !hasPreviewCard && !isCompactHeight,
                            enter = fadeIn(),
                            exit = fadeOut(),
                        ) {
                            MapViewModeToggle(
                                selectedStyle = uiState.mapVisualStyle,
                                onSelectStyle = { style ->
                                    haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                                    viewModel.setMapVisualStyle(style)
                                },
                            )
                        }

                        AnimatedVisibility(
                            visible = !isCompactHeight || !hasPreviewCard,
                            enter = fadeIn(),
                            exit = fadeOut(),
                        ) {
                            MyLocationFab(
                                locationStatus = locationStatus,
                                onClick = {
                                    haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                                    onMyLocationAction()
                                },
                            )
                        }
                    }

                    // 핀 1차 탭 시 표시되는 경량 플로팅 요약 카드 (지도 조작 유지 + 이전/다음 탐색 + 원탭 길찾기)
                    AnimatedVisibility(
                        visible = hasPreviewCard,
                        enter = slideInVertically(initialOffsetY = { it / 2 }) + fadeIn(),
                        exit = slideOutVertically(targetOffsetY = { it / 2 }) + fadeOut(),
                        modifier = Modifier
                            .align(Alignment.BottomCenter)
                            .fillMaxWidth()
                            .padding(horizontal = 14.dp, vertical = 10.dp)
                            .onGloballyPositioned { coords ->
                                previewCardHeightPx = coords.size.height
                            },
                    ) {
                        uiState.previewStore?.let { store ->
                            val navStores = uiState.previewNavigationStores
                            val currentIdx = navStores.indexOfFirst { it.id == store.id }
                            val totalInSnapshot = navStores.size
                            StorePreviewCard(
                                store = store,
                                note = uiState.storeNotes[store.id],
                                sameBuildingCount = uiState.selectedStoreSameBuildingStores.size,
                                externalMapPreference = uiState.externalMapPreference,
                                travelMode = uiState.travelMode,
                                currentIndex = currentIdx,
                                totalCount = totalInSnapshot,
                                onPrevious = if (currentIdx >= 0 && totalInSnapshot > 1) {
                                    {
                                        haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                                        viewModel.navigatePreviewStore(-1)
                                    }
                                } else {
                                    null
                                },
                                onNext = if (currentIdx >= 0 && totalInSnapshot > 1) {
                                    {
                                        haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                                        viewModel.navigatePreviewStore(1)
                                    }
                                } else {
                                    null
                                },
                                onOpenDetail = viewModel::openSelectedStoreDetail,
                                onOpenSameBuilding = if (uiState.selectedStoreSameBuildingStores.size > 1) {
                                    {
                                        haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                                        viewModel.openSameBuildingStores(uiState.selectedStoreSameBuildingStores)
                                    }
                                } else {
                                    null
                                },
                                onDirections = { handleQuickDirections(store) },
                                onShare = {
                                    haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                                    ExternalMapIntents.shareStore(context, store)
                                },
                                onToggleBookmark = { handleToggleBookmarkWithUndo(store) },
                                onDismiss = viewModel::dismissStorePreview,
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
                    recentViewedStores = uiState.recentViewedStores,
                    results = uiState.searchResults,
                    storeNotes = uiState.storeNotes,
                    sortOptionLabel = uiState.filter.sortOption.label,
                    hasUserLocation = uiState.userLocation != null,
                    showResultsWhenBlank = uiState.filter.selectedSigungu == JeonnamSigungu.OUTSIDE_JEONNAM || uiState.openSearchUngeocodedOnly,
                    onlyUngeocoded = uiState.searchUngeocodedOnly,
                    ungeocodedCount = uiState.ungeocodedMatchingCount,
                    onToggleUngeocodedOnly = viewModel::setSearchUngeocodedOnly,
                    initialOnlyUngeocoded = uiState.openSearchUngeocodedOnly,
                    onConsumeInitialOnlyUngeocoded = viewModel::consumeSearchUngeocodedOnly,
                    selectedSigungu = uiState.filter.selectedSigungu,
                    selectedCategories = uiState.filter.selectedCategories,
                    onlyBookmarked = uiState.filter.onlyBookmarked,
                    snackbarHostState = searchSnackbarHostState,
                    onToggleSort = viewModel::toggleSortOption,
                    onRequestLocationForSort = showLocationForSortSnackbar,
                    onShowResultsOnMap = viewModel::fitCameraToSearchResults,
                    onClearSigungu = { viewModel.onSigunguSelected(null) },
                    onRemoveCategory = viewModel::onCategoryToggled,
                    onClearBookmarked = {
                        if (uiState.filter.onlyBookmarked) viewModel.toggleOnlyBookmarked()
                    },
                    onOpenSigunguPicker = { viewModel.setShowSigunguPicker(true) },
                    onOpenCategoryPicker = { viewModel.setShowCategoryPicker(true) },
                    onClearAllFilters = viewModel::clearAllFilters,
                    onQueryChange = viewModel::onQueryChanged,
                    onSubmitSearch = viewModel::onSearchSubmit,
                    onRecentClick = { term ->
                        viewModel.onSearchSubmit(term)
                    },
                    onDeleteRecent = viewModel::deleteRecentSearch,
                    onClearRecents = {
                        val snapshot = uiState.recentSearches
                        viewModel.clearRecentSearches()
                        if (snapshot.isNotEmpty()) {
                            showUndoSnackbar("최근 검색어를 모두 삭제했습니다.") {
                                viewModel.restoreRecentSearches(snapshot)
                            }
                        }
                    },
                    onClearRecentViewed = {
                        val snapshot = uiState.recentViewedStores.map { it.id }
                        viewModel.clearRecentViewedStores()
                        if (snapshot.isNotEmpty()) {
                            showUndoSnackbar("최근 본 사용처 기록을 비웠습니다.") {
                                viewModel.restoreRecentViewedStores(snapshot)
                            }
                        }
                    },
                    onStoreClick = { store ->
                        viewModel.onStoreSelected(
                            store = store,
                            moveCamera = false,
                            returnTarget = DetailReturnTarget.SEARCH,
                        )
                    },
                    onToggleBookmark = { storeId ->
                        val target = uiState.searchResults.firstOrNull { it.id == storeId }
                            ?: uiState.recentViewedStores.firstOrNull { it.id == storeId }
                        if (target != null) {
                            handleToggleBookmarkWithUndo(target)
                        } else {
                            viewModel.toggleBookmark(storeId)
                        }
                    },
                    onQuickDirections = handleQuickDirections,
                    onClose = { viewModel.setSearchActive(false) },
                )
            }

            // 동일 건물 묶음 핀 선택 시트 (즐겨찾기 Undo 스낵바는 시트 내부에서 표시)
            if (uiState.selectedBuildingStores.isNotEmpty()) {
                BuildingStoresSheet(
                    stores = uiState.selectedBuildingStores,
                    storeNotes = uiState.storeNotes,
                    onDismiss = viewModel::dismissBuildingSheet,
                    onStoreClick = { store ->
                        viewModel.onStoreSelected(
                            store = store,
                            moveCamera = false,
                            returnTarget = DetailReturnTarget.BUILDING,
                        )
                    },
                    onToggleBookmark = viewModel::toggleBookmark,
                    onQuickDirections = handleQuickDirections,
                )
            }

            // 사용처 상세 시트 (즐겨찾기·메모 Undo 및 복사 스낵바는 시트 내부에서 표시)
            uiState.detailStore?.let { store ->
                StoreDetailSheet(
                    store = store,
                    externalMapPreference = uiState.externalMapPreference,
                    travelMode = uiState.travelMode,
                    note = uiState.selectedStoreNote,
                    sameBuildingStores = uiState.selectedStoreSameBuildingStores,
                    onSelectTravelMode = viewModel::setTravelMode,
                    onSaveNote = { newNote -> viewModel.saveStoreNote(store.id, newNote) },
                    onOpenSameBuildingStores = {
                        viewModel.openSameBuildingStores(uiState.selectedStoreSameBuildingStores)
                    },
                    onShowOnMap = if (store.hasLocation && uiState.canShowSelectedStoreOnMap) {
                        { viewModel.openSelectedStoreOnMap() }
                    } else {
                        null
                    },
                    onDismiss = viewModel::dismissStoreDetail,
                    onToggleBookmark = viewModel::toggleBookmark,
                    onSelectExternalMapPreference = viewModel::setExternalMapPreference,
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
                    defaultSigungu = uiState.defaultSigungu,
                    sigunguCounts = uiState.allSigunguCounts,
                    userLocation = uiState.userLocation,
                    isDefaultRegionMode = uiState.isDefaultSigunguPickerMode,
                    onSelect = viewModel::onSigunguSelected,
                    onSelectDefaultRegion = { sigungu ->
                        viewModel.onDefaultSigunguPicked(sigungu)
                        showInfoSnackbar(
                            if (sigungu != null) {
                                "'$sigungu'을(를) 시작 지역으로 설정했습니다."
                            } else {
                                "시작 지역 설정을 해제했습니다."
                            },
                        )
                    },
                    onSetDefaultSigungu = { sigungu ->
                        viewModel.setDefaultSigungu(sigungu)
                    },
                    onDismiss = { viewModel.setShowSigunguPicker(false) },
                )
            }

            // 12개 업종 다중 선택 시트
            if (uiState.showCategoryPicker) {
                CategoryPickerSheet(
                    selectedCategories = uiState.filter.selectedCategories,
                    selectedSigungu = uiState.filter.selectedSigungu,
                    categoryCounts = uiState.categoryCounts,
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
                    syncProgressFlow = viewModel.syncProgress,
                    syncStatusMessage = uiState.syncStatusMessage,
                    isSyncStatusError = uiState.isSyncStatusError,
                    syncFeedbackEventId = uiState.syncFeedbackEventId,
                    onRequestSync = { viewModel.triggerRemoteSync(force = false, notifyUser = true) },
                    onSelectCategory = { category ->
                        viewModel.selectCategoryFromGuide(category)
                        showInfoSnackbar("'${category.displayName}' 업종 필터를 적용했습니다.")
                    },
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

            // 전남 전체 내 즐겨찾기 · 메모 · 최근 본 곳 모아보기 시트
            if (uiState.showBookmarksSheet) {
                BookmarksSheet(
                    stores = uiState.bookmarkedStores,
                    notedStores = uiState.notedStores,
                    recentViewedStores = uiState.recentViewedStores,
                    storeNotes = uiState.storeNotes,
                    onStoreClick = { store ->
                        viewModel.onStoreSelected(
                            store = store,
                            moveCamera = true,
                            returnTarget = DetailReturnTarget.BOOKMARKS,
                        )
                    },
                    onToggleBookmark = { store -> viewModel.toggleBookmark(store.id) },
                    onQuickDirections = handleQuickDirections,
                    onClearRecentViewed = viewModel::clearRecentViewedStores,
                    onRestoreRecentViewed = viewModel::restoreRecentViewedStores,
                    hasUserLocation = uiState.userLocation != null,
                    onRequestLocationForSort = onMyLocationAction,
                    initialSelectedTab = bookmarksSelectedTab,
                    onSelectedTabChange = { bookmarksSelectedTab = it },
                    initialSelectedCategoryCode = bookmarksCategoryCode,
                    onSelectedCategoryCodeChange = { bookmarksCategoryCode = it },
                    initialSearchQuery = bookmarksSearchQuery,
                    onSearchQueryChange = { bookmarksSearchQuery = it },
                    initialSortMode = bookmarksSortMode,
                    onSortModeChange = { bookmarksSortMode = it },
                    listState = bookmarksListState,
                    onShowAllOnMap = { targetStores, tabIndex, category ->
                        resetBookmarksSheetState()
                        val scopeMode = when (tabIndex) {
                            1 -> MapScopeMode.MEMO
                            2 -> MapScopeMode.RECENT
                            else -> MapScopeMode.NONE
                        }
                        val cleared = viewModel.fitCameraToStores(
                            stores = targetStores,
                            applyBookmarkedFilter = tabIndex == 0,
                            category = category,
                            scopeMode = scopeMode,
                        )
                        if (cleared) {
                            showInfoSnackbar("기존 필터를 해제하고 지도에서 표시합니다.")
                        }
                    },
                    onDismiss = {
                        resetBookmarksSheetState()
                        viewModel.setShowBookmarksSheet(false)
                    },
                )
            }

            // '모두 표시(BOTH)' 설정에서 원탭 길찾기 시 지도 앱 선택 다이얼로그
            pendingDirectionStore?.let { store ->
                MapAppChoiceDialog(
                    storeName = store.name,
                    travelMode = uiState.travelMode,
                    onChoose = { app, rememberAsDefault ->
                        if (rememberAsDefault) {
                            viewModel.setExternalMapPreference(app)
                        }
                        pendingDirectionStore = null
                        when (app) {
                            ExternalMapPreference.NAVER ->
                                ExternalMapIntents.openNaverDirections(context, store, uiState.travelMode)
                            ExternalMapPreference.KAKAO ->
                                ExternalMapIntents.openKakaoDirections(context, store, uiState.travelMode)
                            ExternalMapPreference.BOTH -> Unit
                        }
                    },
                    onDismiss = { pendingDirectionStore = null },
                )
            }
        }
    }
}

@Composable
private fun MyLocationFab(
    locationStatus: LocationUiStatus,
    onClick: () -> Unit,
) {
    val contentColor = when (locationStatus) {
        LocationUiStatus.READY -> MaterialTheme.colorScheme.primary
        LocationUiStatus.GPS_DISABLED -> MaterialTheme.colorScheme.error
        LocationUiStatus.LOCATING -> MaterialTheme.colorScheme.primary
        LocationUiStatus.IDLE,
        LocationUiStatus.PERMISSION_REQUIRED,
        -> MaterialTheme.colorScheme.onSurfaceVariant
    }
    FloatingActionButton(
        onClick = onClick,
        containerColor = MaterialTheme.colorScheme.surface,
        contentColor = contentColor,
    ) {
        when (locationStatus) {
            LocationUiStatus.LOCATING -> {
                CircularProgressIndicator(
                    modifier = Modifier.size(22.dp),
                    strokeWidth = 2.4.dp,
                    color = MaterialTheme.colorScheme.primary,
                )
            }
            LocationUiStatus.READY -> {
                Icon(
                    imageVector = Icons.Filled.MyLocation,
                    contentDescription = "내 위치로 이동",
                )
            }
            LocationUiStatus.IDLE -> {
                Icon(
                    imageVector = Icons.Outlined.LocationSearching,
                    contentDescription = "현재 위치 다시 확인",
                )
            }
            LocationUiStatus.GPS_DISABLED -> {
                Icon(
                    imageVector = Icons.Filled.LocationDisabled,
                    contentDescription = "GPS 꺼짐 · 위치 서비스 켜기",
                )
            }
            LocationUiStatus.PERMISSION_REQUIRED -> {
                Icon(
                    imageVector = Icons.Outlined.LocationSearching,
                    contentDescription = "위치 권한 요청",
                )
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun StorePreviewCard(
    store: Store,
    note: String?,
    sameBuildingCount: Int,
    externalMapPreference: ExternalMapPreference,
    travelMode: TravelMode,
    currentIndex: Int,
    totalCount: Int,
    onPrevious: (() -> Unit)?,
    onNext: (() -> Unit)?,
    onOpenDetail: () -> Unit,
    onOpenSameBuilding: (() -> Unit)? = null,
    onDirections: () -> Unit,
    onShare: () -> Unit,
    onToggleBookmark: () -> Unit,
    onDismiss: () -> Unit,
) {
    val haptic = LocalHapticFeedback.current
    val swipeThresholdPx = with(LocalDensity.current) { 48.dp.toPx() }
    val currentOnPrevious by rememberUpdatedState(onPrevious)
    val currentOnNext by rememberUpdatedState(onNext)
    val swipeEnabled = onPrevious != null && onNext != null
    var dragAccumulatorPx by remember { mutableFloatStateOf(0f) }
    var dragTriggered by remember { mutableStateOf(false) }
    val distanceLabel = DistanceCalculator.formatDistance(store.distanceMeters)
    val directionsButtonLabel = when (externalMapPreference) {
        ExternalMapPreference.KAKAO -> "카카오맵 길찾기"
        ExternalMapPreference.NAVER -> "네이버지도 길찾기"
        ExternalMapPreference.BOTH -> "길찾기 (${travelMode.label})"
    }

    val swipeModifier = if (swipeEnabled) {
        Modifier.pointerInput(swipeThresholdPx) {
            detectHorizontalDragGestures(
                onDragStart = {
                    dragAccumulatorPx = 0f
                    dragTriggered = false
                },
                onDragEnd = {
                    dragAccumulatorPx = 0f
                    dragTriggered = false
                },
                onDragCancel = {
                    dragAccumulatorPx = 0f
                    dragTriggered = false
                },
                onHorizontalDrag = { change, dragAmount ->
                    if (dragTriggered) return@detectHorizontalDragGestures
                    dragAccumulatorPx += dragAmount
                    if (dragAccumulatorPx <= -swipeThresholdPx) {
                        dragTriggered = true
                        change.consume()
                        haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                        currentOnNext?.invoke()
                    } else if (dragAccumulatorPx >= swipeThresholdPx) {
                        dragTriggered = true
                        change.consume()
                        haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                        currentOnPrevious?.invoke()
                    }
                },
            )
        }
    } else {
        Modifier
    }

    Surface(
        shape = RoundedCornerShape(18.dp),
        color = MaterialTheme.colorScheme.surface,
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
        shadowElevation = 8.dp,
        modifier = Modifier
            .fillMaxWidth()
            .then(swipeModifier)
            .clip(RoundedCornerShape(18.dp))
            .clickable(onClick = onOpenDetail),
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(start = 16.dp, end = 8.dp, top = 10.dp, bottom = 12.dp),
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                FlowRow(
                    modifier = Modifier.weight(1f),
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                    verticalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    CategoryBadge(category = store.category)
                    if (distanceLabel != null) {
                        Text(
                            text = distanceLabel,
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.primary,
                            fontWeight = FontWeight.SemiBold,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.align(Alignment.CenterVertically),
                        )
                    }
                }

                IconButton(
                    onClick = onShare,
                    modifier = Modifier.size(40.dp),
                ) {
                    Icon(
                        imageVector = Icons.Outlined.Share,
                        contentDescription = "사용처 공유",
                        tint = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.size(20.dp),
                    )
                }
                IconButton(
                    onClick = onToggleBookmark,
                    modifier = Modifier.size(40.dp),
                ) {
                    Icon(
                        imageVector = if (store.isBookmarked) Icons.Filled.Bookmark else Icons.Outlined.BookmarkBorder,
                        contentDescription = if (store.isBookmarked) "즐겨찾기 해제" else "즐겨찾기 추가",
                        tint = if (store.isBookmarked) {
                            MaterialTheme.colorScheme.primary
                        } else {
                            MaterialTheme.colorScheme.onSurfaceVariant
                        },
                        modifier = Modifier.size(22.dp),
                    )
                }
                IconButton(
                    onClick = onDismiss,
                    modifier = Modifier.size(40.dp),
                ) {
                    Icon(
                        imageVector = Icons.Filled.Close,
                        contentDescription = "요약 카드 닫기",
                        tint = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.size(20.dp),
                    )
                }
            }

            Spacer(modifier = Modifier.height(4.dp))
            Text(
                text = store.name,
                style = MaterialTheme.typography.titleMedium,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.padding(end = 8.dp),
            )
            Text(
                text = store.address.ifBlank { store.sigungu },
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.padding(end = 8.dp),
            )
            if (!note.isNullOrBlank()) {
                Spacer(modifier = Modifier.height(3.dp))
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(4.dp),
                    modifier = Modifier.padding(end = 8.dp),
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

            Spacer(modifier = Modifier.height(10.dp))

            // 길찾기 + 상세 보기 2개 버튼만 배치해 라벨이 잘리지 않도록 여유 폭 확보
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(end = 8.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                if (store.hasLocation) {
                    Button(
                        onClick = onDirections,
                        contentPadding = PaddingValues(horizontal = 14.dp, vertical = 10.dp),
                        modifier = Modifier
                            .weight(1f)
                            .defaultMinSize(minHeight = 44.dp),
                    ) {
                        Icon(Icons.Outlined.Directions, contentDescription = null, modifier = Modifier.size(17.dp))
                        Spacer(modifier = Modifier.width(6.dp))
                        Text(directionsButtonLabel, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                }
                FilledTonalButton(
                    onClick = onOpenDetail,
                    contentPadding = PaddingValues(horizontal = 16.dp, vertical = 10.dp),
                    modifier = Modifier.defaultMinSize(minHeight = 44.dp),
                ) {
                    Text("상세 보기", maxLines = 1, softWrap = false)
                }
            }

            if (sameBuildingCount > 1 && onOpenSameBuilding != null) {
                Spacer(modifier = Modifier.height(6.dp))
                OutlinedButton(
                    onClick = onOpenSameBuilding,
                    contentPadding = PaddingValues(horizontal = 14.dp, vertical = 8.dp),
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(end = 8.dp)
                        .defaultMinSize(minHeight = 44.dp),
                ) {
                    Text("같은 건물 ${sameBuildingCount}곳 보기", maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Spacer(modifier = Modifier.width(4.dp))
                    Icon(
                        imageVector = Icons.AutoMirrored.Filled.KeyboardArrowRight,
                        contentDescription = null,
                        modifier = Modifier.size(16.dp),
                    )
                }
            }

            // 지도 내 사용처가 2곳 이상일 때 하단 별도 줄에서 이전/다음 이동
            if (onPrevious != null && onNext != null) {
                Spacer(modifier = Modifier.height(6.dp))
                HorizontalDivider(
                    color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.6f),
                    modifier = Modifier.padding(end = 8.dp),
                )
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(end = 8.dp, top = 2.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    TextButton(
                        onClick = onPrevious,
                        contentPadding = PaddingValues(horizontal = 10.dp, vertical = 6.dp),
                        modifier = Modifier.defaultMinSize(minHeight = 48.dp),
                    ) {
                        Icon(
                            imageVector = Icons.AutoMirrored.Filled.KeyboardArrowLeft,
                            contentDescription = null,
                            modifier = Modifier.size(18.dp),
                        )
                        Text("이전", style = MaterialTheme.typography.labelMedium)
                    }
                    Text(
                        text = "${currentIndex + 1} / $totalCount",
                        style = MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    TextButton(
                        onClick = onNext,
                        contentPadding = PaddingValues(horizontal = 10.dp, vertical = 6.dp),
                        modifier = Modifier.defaultMinSize(minHeight = 48.dp),
                    ) {
                        Text("다음", style = MaterialTheme.typography.labelMedium)
                        Icon(
                            imageVector = Icons.AutoMirrored.Filled.KeyboardArrowRight,
                            contentDescription = null,
                            modifier = Modifier.size(18.dp),
                        )
                    }
                }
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
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outline.copy(alpha = 0.5f)),
        shadowElevation = 5.dp,
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 4.dp, vertical = 2.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            // MD3 최소 터치 영역 48dp 준수 (기본 IconButton 크기 유지)
            IconButton(onClick = onOpenMenu) {
                Icon(
                    imageVector = Icons.Filled.Menu,
                    contentDescription = "메뉴 열기",
                    tint = MaterialTheme.colorScheme.onSurface,
                )
            }
            Row(
                modifier = Modifier
                    .weight(1f)
                    .defaultMinSize(minHeight = 48.dp)
                    .clip(RoundedCornerShape(12.dp))
                    .clickable(onClick = onOpenSearch)
                    .padding(horizontal = 4.dp, vertical = 8.dp),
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
                IconButton(onClick = onClearQuery) {
                    Icon(Icons.Filled.Close, contentDescription = "검색어 지우기", modifier = Modifier.size(20.dp))
                }
            }
            IconButton(onClick = onOpenGuide) {
                Icon(
                    imageVector = Icons.Outlined.Info,
                    contentDescription = "수당 이용 안내",
                    tint = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.size(21.dp),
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
    mapScopeMode: MapScopeMode,
    savedCount: Int,
    onClearAllFilters: () -> Unit,
    onToggleBookmarkFilter: () -> Unit,
    onClearMapScope: () -> Unit,
    onOpenBookmarksSheet: () -> Unit,
    onOpenSigunguPicker: () -> Unit,
    onOpenCategoryPicker: () -> Unit,
    onCategoryToggle: (StoreCategory) -> Unit,
) {
    val isDark = LocalIsDarkTheme.current
    val categorySummaryLabel = when (selectedCategories.size) {
        0 -> "업종 12종"
        1 -> StoreCategory.officialCategories.firstOrNull { it in selectedCategories }?.shortLabel
            ?: "업종 · 1"
        else -> {
            val firstLabel = StoreCategory.officialCategories
                .firstOrNull { it in selectedCategories }
                ?.shortLabel
                .orEmpty()
            if (firstLabel.isNotBlank()) {
                "$firstLabel 외 ${selectedCategories.size - 1}"
            } else {
                "업종 · ${selectedCategories.size}"
            }
        }
    }

    val listState = rememberLazyListState()

    LazyRow(
        state = listState,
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
        if (mapScopeMode != MapScopeMode.NONE) {
            item(key = "chip_map_scope") {
                val scopeLabel = if (mapScopeMode == MapScopeMode.MEMO) "메모한 사용처" else "최근 본 사용처"
                MapOverlayFilterChip(
                    selected = true,
                    onClick = onClearMapScope,
                    label = "$scopeLabel ×",
                    leadingIcon = Icons.Outlined.EditNote,
                )
            }
        }
        item(key = "chip_bookmark") {
            MapOverlayFilterChip(
                selected = onlyBookmarked,
                onClick = onToggleBookmarkFilter,
                label = "즐겨찾기",
                leadingIcon = if (onlyBookmarked) Icons.Filled.Bookmark else Icons.Outlined.BookmarkBorder,
            )
        }
        item(key = "chip_bookmarks_sheet") {
            MapOverlayFilterChip(
                selected = false,
                onClick = onOpenBookmarksSheet,
                label = if (savedCount > 0) "내 찜·메모 ($savedCount)" else "내 찜·메모",
                leadingIcon = Icons.Outlined.EditNote,
            )
        }
        item(key = "chip_sigungu") {
            MapOverlayFilterChip(
                selected = selectedSigungu != null,
                onClick = onOpenSigunguPicker,
                label = selectedSigungu ?: "지역 전체",
                leadingIcon = Icons.Outlined.LocationCity,
            )
        }
        item(key = "chip_category_picker") {
            MapOverlayFilterChip(
                selected = selectedCategories.isNotEmpty(),
                onClick = onOpenCategoryPicker,
                label = categorySummaryLabel,
                leadingIcon = Icons.Outlined.Category,
            )
        }
        items(StoreCategory.officialCategories, key = { it.code }) { category ->
            val categoryColor = Color(if (isDark) category.darkColorArgb else category.colorArgb)
            MapOverlayFilterChip(
                selected = category in selectedCategories,
                onClick = { onCategoryToggle(category) },
                label = category.shortLabel,
                leadingIcon = category.icon,
                leadingIconTint = categoryColor,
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
    leadingIconTint: Color? = null,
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
            iconColor = leadingIconTint ?: MaterialTheme.colorScheme.primary,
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

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun StoreListBottomSheetContent(
    stores: List<Store>,
    storeNotes: Map<String, String>,
    filter: FilterState,
    filterResetKey: Any,
    sortOptionLabel: String,
    hasActiveFilters: Boolean,
    totalMatchingCount: Int = 0,
    ungeocodedMatchingCount: Int = 0,
    hasGeocodedMatchingResult: Boolean = false,
    hasUserLocation: Boolean,
    isExpanded: Boolean,
    onToggleExpand: () -> Unit,
    onToggleSort: () -> Unit,
    onRequestLocationForSort: () -> Unit,
    onFitMatchingStores: () -> Unit = {},
    onOpenSearchResults: () -> Unit = {},
    onOpenUngeocodedResults: () -> Unit = {},
    onClearQuery: () -> Unit = {},
    onClearSigungu: () -> Unit = {},
    onRemoveCategory: (StoreCategory) -> Unit = {},
    onClearBookmarked: () -> Unit = {},
    onClearMapScope: () -> Unit = {},
    onClearAllFilters: () -> Unit,
    onResetToJeonnamOverview: () -> Unit,
    onMoveToMyLocation: () -> Unit,
    onStoreClick: (Store) -> Unit,
    onToggleBookmark: (Store) -> Unit,
    onQuickDirections: (Store) -> Unit,
) {
    val screenHeightDp = LocalConfiguration.current.screenHeightDp
    val expandedSheetHeight = (screenHeightDp * 0.72f).dp.coerceIn(220.dp, 640.dp)
    val listState = rememberLazyListState()
    val coroutineScope = rememberCoroutineScope()
    val showScrollToTop by remember {
        derivedStateOf { listState.firstVisibleItemIndex >= 4 }
    }
    val displayedSortLabel = if (!hasUserLocation && sortOptionLabel == "가까운 순") {
        "이름 순"
    } else {
        sortOptionLabel
    }

    LaunchedEffect(filterResetKey) {
        if (listState.firstVisibleItemIndex > 0 || listState.firstVisibleItemScrollOffset > 0) {
            listState.scrollToItem(0)
        }
    }

    Column(
        modifier = Modifier
            .fillMaxWidth()
            .height(expandedSheetHeight)
            .navigationBarsPadding(),
    ) {
        // 헤더 전체 탭 시 펼침/접힘 전환 (엄지 영역 원탭 목록 전환)
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .clickable(onClick = onToggleExpand)
                .padding(start = 16.dp, end = 4.dp, top = 0.dp, bottom = 4.dp),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = "지도 내 사용처 ${stores.size}곳",
                style = MaterialTheme.typography.titleMedium,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier
                    .weight(1f)
                    .padding(end = 6.dp),
            )
            Row(verticalAlignment = Alignment.CenterVertically) {
                TextButton(
                    onClick = {
                        if (!hasUserLocation) {
                            onRequestLocationForSort()
                        } else {
                            onToggleSort()
                        }
                    },
                    contentPadding = PaddingValues(horizontal = 10.dp, vertical = 8.dp),
                    modifier = Modifier.defaultMinSize(minHeight = 48.dp),
                ) {
                    Icon(Icons.Outlined.SwapVert, contentDescription = null, modifier = Modifier.size(16.dp))
                    Spacer(modifier = Modifier.width(4.dp))
                    Text(
                        text = displayedSortLabel,
                        maxLines = 1,
                    )
                }
                if (isExpanded) {
                    IconButton(onClick = onToggleExpand) {
                        Icon(
                            imageVector = Icons.Filled.Close,
                            contentDescription = "지도 보기",
                            tint = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.size(20.dp),
                        )
                    }
                }
            }
        }
        if (isExpanded && hasActiveFilters) {
            LazyRow(
                contentPadding = PaddingValues(horizontal = 16.dp),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(bottom = 6.dp),
            ) {
                if (filter.query.isNotBlank()) {
                    item(key = "sheet_filter_query") {
                        InputChip(
                            selected = true,
                            onClick = onClearQuery,
                            label = {
                                Text(
                                    text = "\"${filter.query}\"",
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                            },
                            trailingIcon = {
                                Icon(
                                    imageVector = Icons.Filled.Close,
                                    contentDescription = "검색어 해제",
                                    modifier = Modifier.size(16.dp),
                                )
                            },
                        )
                    }
                }
                if (filter.mapScopeMode != MapScopeMode.NONE) {
                    item(key = "sheet_filter_map_scope") {
                        val scopeLabel = if (filter.mapScopeMode == MapScopeMode.MEMO) {
                            "메모한 사용처"
                        } else {
                            "최근 본 사용처"
                        }
                        InputChip(
                            selected = true,
                            onClick = onClearMapScope,
                            label = { Text(scopeLabel) },
                            trailingIcon = {
                                Icon(
                                    imageVector = Icons.Filled.Close,
                                    contentDescription = "$scopeLabel 필터 해제",
                                    modifier = Modifier.size(16.dp),
                                )
                            },
                        )
                    }
                }
                if (filter.onlyBookmarked) {
                    item(key = "sheet_filter_bookmarked") {
                        InputChip(
                            selected = true,
                            onClick = onClearBookmarked,
                            label = { Text("즐겨찾기") },
                            trailingIcon = {
                                Icon(
                                    imageVector = Icons.Filled.Close,
                                    contentDescription = "즐겨찾기 필터 해제",
                                    modifier = Modifier.size(16.dp),
                                )
                            },
                        )
                    }
                }
                filter.selectedSigungu?.let { sigungu ->
                    item(key = "sheet_filter_sigungu") {
                        InputChip(
                            selected = true,
                            onClick = onClearSigungu,
                            label = { Text(sigungu) },
                            trailingIcon = {
                                Icon(
                                    imageVector = Icons.Filled.Close,
                                    contentDescription = "지역 필터 해제",
                                    modifier = Modifier.size(16.dp),
                                )
                            },
                        )
                    }
                }
                items(
                    StoreCategory.officialCategories.filter { it in filter.selectedCategories },
                    key = { "sheet_filter_cat_${it.code}" },
                ) { category ->
                    InputChip(
                        selected = true,
                        onClick = { onRemoveCategory(category) },
                        label = { Text(category.shortLabel) },
                        trailingIcon = {
                            Icon(
                                imageVector = Icons.Filled.Close,
                                contentDescription = "${category.shortLabel} 필터 해제",
                                modifier = Modifier.size(16.dp),
                            )
                        },
                    )
                }
                item(key = "sheet_filter_clear_all") {
                    TextButton(
                        onClick = onClearAllFilters,
                        modifier = Modifier.defaultMinSize(minHeight = 48.dp),
                    ) {
                        Text("초기화", style = MaterialTheme.typography.labelMedium)
                    }
                }
            }
        }
        HorizontalDivider()

        if (ungeocodedMatchingCount > 0) {
            Surface(
                color = MaterialTheme.colorScheme.surfaceContainer,
                modifier = Modifier
                    .fillMaxWidth()
                    .clickable(onClick = onOpenUngeocodedResults),
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .defaultMinSize(minHeight = 44.dp)
                        .padding(horizontal = 16.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                        modifier = Modifier.weight(1f),
                    ) {
                        Icon(
                            imageVector = Icons.Outlined.LocationOff,
                            contentDescription = null,
                            tint = MaterialTheme.colorScheme.error,
                            modifier = Modifier.size(16.dp),
                        )
                        Text(
                            text = "지도에 없는 위치 미확인 사용처 ${ungeocodedMatchingCount}곳",
                            style = MaterialTheme.typography.labelMedium,
                            color = MaterialTheme.colorScheme.onSurface,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                    Text(
                        text = "보기",
                        style = MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.primary,
                        fontWeight = FontWeight.SemiBold,
                    )
                }
            }
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.7f))
        }

        if (stores.isEmpty()) {
            val hasOtherRegionMatches = hasActiveFilters && totalMatchingCount > 0
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 24.dp, vertical = 24.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Text(
                    text = if (hasOtherRegionMatches) {
                        "현재 지도 영역에는 사용처가 없지만,\n다른 지역에 조건 일치 사용처가 ${totalMatchingCount}곳 있어요."
                    } else {
                        "현재 지도 영역에 조건과 일치하는 사용처가 없습니다.\n지도를 이동하거나 필터를 조정해 보세요."
                    },
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    textAlign = TextAlign.Center,
                )
                Spacer(modifier = Modifier.height(14.dp))
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    if (hasOtherRegionMatches && hasGeocodedMatchingResult) {
                        Button(onClick = onFitMatchingStores) {
                            Icon(
                                imageVector = Icons.Outlined.Map,
                                contentDescription = null,
                                modifier = Modifier.size(16.dp),
                            )
                            Spacer(modifier = Modifier.width(6.dp))
                            Text("일치 사용처 위치로 이동")
                        }
                    }
                    if (hasOtherRegionMatches) {
                        FilledTonalButton(onClick = onOpenSearchResults) {
                            Icon(
                                imageVector = Icons.Filled.Search,
                                contentDescription = null,
                                modifier = Modifier.size(16.dp),
                            )
                            Spacer(modifier = Modifier.width(6.dp))
                            Text("전체 목록 보기")
                        }
                    }
                    if (hasActiveFilters) {
                        if (hasOtherRegionMatches) {
                            OutlinedButton(onClick = onClearAllFilters) {
                                Icon(
                                    imageVector = Icons.Filled.RestartAlt,
                                    contentDescription = null,
                                    modifier = Modifier.size(16.dp),
                                )
                                Spacer(modifier = Modifier.width(6.dp))
                                Text("필터 초기화")
                            }
                        } else {
                            Button(onClick = onClearAllFilters) {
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
                    OutlinedButton(onClick = onResetToJeonnamOverview) {
                        Icon(
                            imageVector = Icons.Outlined.Public,
                            contentDescription = null,
                            modifier = Modifier.size(16.dp),
                        )
                        Spacer(modifier = Modifier.width(6.dp))
                        Text("전남 전체 보기")
                    }
                    if (hasUserLocation) {
                        FilledTonalButton(onClick = onMoveToMyLocation) {
                            Icon(
                                imageVector = Icons.Filled.MyLocation,
                                contentDescription = null,
                                modifier = Modifier.size(16.dp),
                            )
                            Spacer(modifier = Modifier.width(6.dp))
                            Text("내 위치로 이동")
                        }
                    }
                }
            }
        } else {
            Box(modifier = Modifier.fillMaxSize()) {
                LazyColumn(
                    state = listState,
                    modifier = Modifier.fillMaxSize(),
                    contentPadding = PaddingValues(bottom = 76.dp),
                ) {
                    items(stores, key = { it.id }) { store ->
                        StoreRowItem(
                            store = store,
                            note = storeNotes[store.id],
                            onClick = { onStoreClick(store) },
                            onToggleBookmark = { onToggleBookmark(store) },
                            onQuickDirections = { onQuickDirections(store) },
                        )
                        HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.6f))
                    }
                }

                androidx.compose.animation.AnimatedVisibility(
                    visible = showScrollToTop,
                    enter = fadeIn(),
                    exit = fadeOut(),
                    modifier = Modifier
                        .align(Alignment.BottomEnd)
                        .padding(16.dp),
                ) {
                    SmallFloatingActionButton(
                        onClick = {
                            coroutineScope.launch { listState.animateScrollToItem(0) }
                        },
                        containerColor = MaterialTheme.colorScheme.secondaryContainer,
                        contentColor = MaterialTheme.colorScheme.onSecondaryContainer,
                    ) {
                        Icon(
                            imageVector = Icons.Filled.KeyboardArrowUp,
                            contentDescription = "목록 맨 위로 이동",
                        )
                    }
                }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun SigunguPickerSheet(
    selectedSigungu: String?,
    defaultSigungu: String?,
    sigunguCounts: Map<String, Int>,
    userLocation: LatLngPoint?,
    isDefaultRegionMode: Boolean = false,
    onSelect: (String?) -> Unit,
    onSelectDefaultRegion: (String?) -> Unit = {},
    onSetDefaultSigungu: (String?) -> Unit,
    onDismiss: () -> Unit,
) {
    val numberFormat = remember { NumberFormat.getNumberInstance(Locale.KOREA) }
    val maxGridHeight = (LocalConfiguration.current.screenHeightDp * 0.54f).dp.coerceIn(280.dp, 460.dp)
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    val coroutineScope = rememberCoroutineScope()
    val snackbarHostState = remember { SnackbarHostState() }

    // 현재 GPS 위치 기준 가장 가까운 전남 시·군 추천
    val nearestRegion = remember(userLocation) {
        val loc = userLocation ?: return@remember null
        JeonnamSigungu.regions
            .filter { it.centerLat != null && it.centerLng != null }
            .minByOrNull { region ->
                DistanceCalculator.distanceMeters(
                    fromLat = loc.latitude,
                    fromLng = loc.longitude,
                    toLat = region.centerLat!!,
                    toLng = region.centerLng!!,
                )
            }
    }

    val cityRegions = remember { JeonnamSigungu.regions.filter { it.name.endsWith("시") } }
    val gunRegions = remember { JeonnamSigungu.regions.filter { it.name.endsWith("군") } }
    val outsideRegions = remember(isDefaultRegionMode) {
        if (isDefaultRegionMode) {
            emptyList()
        } else {
            JeonnamSigungu.regions.filter { it.name == JeonnamSigungu.OUTSIDE_JEONNAM }
        }
    }
    val highlightedSigungu = if (isDefaultRegionMode) defaultSigungu else selectedSigungu
    val onRegionTileClick: (String) -> Unit = { regionName ->
        if (isDefaultRegionMode) {
            onSelectDefaultRegion(regionName)
        } else {
            onSelect(regionName)
        }
    }

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = sheetState,
    ) {
        Box(modifier = Modifier.fillMaxWidth()) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 20.dp)
                    .navigationBarsPadding()
                    .padding(bottom = 24.dp),
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = if (isDefaultRegionMode) "앱 시작 지역 선택" else "지역 선택 (전남 22개 시·군)",
                        style = MaterialTheme.typography.titleMedium,
                        modifier = Modifier.weight(1f),
                    )
                    TextButton(
                        onClick = {
                            if (isDefaultRegionMode) {
                                onSelectDefaultRegion(null)
                            } else {
                                onSelect(null)
                            }
                        },
                        enabled = !isDefaultRegionMode || defaultSigungu != null,
                        modifier = Modifier.defaultMinSize(minHeight = 48.dp),
                    ) {
                        Text(if (isDefaultRegionMode) "설정 해제" else "전체")
                    }
                }
                if (isDefaultRegionMode) {
                    Text(
                        text = "앱 실행 시 처음 이동할 우리 지역을 선택하세요.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(bottom = 8.dp),
                    )
                }

                if (defaultSigungu != null || nearestRegion != null) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        if (defaultSigungu != null && !isDefaultRegionMode) {
                            FilterChip(
                                selected = selectedSigungu == defaultSigungu,
                                onClick = { onSelect(defaultSigungu) },
                                leadingIcon = {
                                    Icon(
                                        imageVector = Icons.Filled.Bookmark,
                                        contentDescription = null,
                                        modifier = Modifier.size(16.dp),
                                    )
                                },
                                label = {
                                    Text("우리 지역: $defaultSigungu", maxLines = 1, overflow = TextOverflow.Ellipsis)
                                },
                            )
                        }
                        if (nearestRegion != null && (isDefaultRegionMode || nearestRegion.name != defaultSigungu)) {
                            AssistChip(
                                onClick = { onRegionTileClick(nearestRegion.name) },
                                leadingIcon = {
                                    Icon(
                                        imageVector = Icons.Filled.MyLocation,
                                        contentDescription = null,
                                        modifier = Modifier.size(16.dp),
                                    )
                                },
                                label = {
                                    val cnt = sigunguCounts[nearestRegion.name]
                                    val countSuffix = if (cnt != null) " (${numberFormat.format(cnt)}곳)" else ""
                                    Text("가까운 지역: ${nearestRegion.name}$countSuffix", maxLines = 1, overflow = TextOverflow.Ellipsis)
                                },
                            )
                        }
                    }
                    Spacer(modifier = Modifier.height(6.dp))
                }

                val pinCandidate = if (isDefaultRegionMode) {
                    null
                } else {
                    selectedSigungu?.takeIf { it != JeonnamSigungu.OUTSIDE_JEONNAM }
                        ?: nearestRegion?.name
                }
                if (pinCandidate != null) {
                    val isPinned = defaultSigungu == pinCandidate
                    Surface(
                        shape = RoundedCornerShape(10.dp),
                        color = MaterialTheme.colorScheme.surfaceContainer,
                        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(bottom = 8.dp)
                            .clip(RoundedCornerShape(10.dp))
                            .clickable {
                                val nextDefault = if (isPinned) null else pinCandidate
                                onSetDefaultSigungu(nextDefault)
                                coroutineScope.launch {
                                    snackbarHostState.currentSnackbarData?.dismiss()
                                    snackbarHostState.showSnackbar(
                                        message = if (nextDefault != null) {
                                            "'$nextDefault'을(를) 시작 지역으로 고정했습니다."
                                        } else {
                                            "시작 지역 고정을 해제했습니다."
                                        },
                                        duration = SnackbarDuration.Short,
                                    )
                                }
                            },
                    ) {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .defaultMinSize(minHeight = 44.dp)
                                .padding(horizontal = 12.dp, vertical = 6.dp),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(
                                text = if (isPinned) {
                                    "'$pinCandidate'이(가) 시작 지역으로 고정됨"
                                } else {
                                    "'$pinCandidate'을(를) 앱 시작 지역으로 고정"
                                },
                                style = MaterialTheme.typography.labelMedium,
                                color = MaterialTheme.colorScheme.onSurface,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                                modifier = Modifier.weight(1f),
                            )
                            Spacer(modifier = Modifier.width(8.dp))
                            Text(
                                text = if (isPinned) "해제" else "고정",
                                style = MaterialTheme.typography.labelMedium,
                                color = if (isPinned) {
                                    MaterialTheme.colorScheme.error
                                } else {
                                    MaterialTheme.colorScheme.primary
                                },
                                fontWeight = FontWeight.SemiBold,
                            )
                        }
                    }
                }

                LazyVerticalGrid(
                    columns = GridCells.Fixed(3),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                    modifier = Modifier.heightIn(max = maxGridHeight),
                ) {
                    item(span = { GridItemSpan(maxLineSpan) }, key = "header_city") {
                        Text(
                            text = "시 (${cityRegions.size})",
                            style = MaterialTheme.typography.labelMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.padding(top = 4.dp),
                        )
                    }
                    items(cityRegions, key = { it.name }) { region ->
                        SigunguGridTile(
                            name = region.name,
                            count = sigunguCounts[region.name],
                            selected = highlightedSigungu == region.name,
                            numberFormat = numberFormat,
                            onClick = { onRegionTileClick(region.name) },
                        )
                    }
                    item(span = { GridItemSpan(maxLineSpan) }, key = "header_gun") {
                        Text(
                            text = "군 (${gunRegions.size})",
                            style = MaterialTheme.typography.labelMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.padding(top = 6.dp),
                        )
                    }
                    items(gunRegions, key = { it.name }) { region ->
                        SigunguGridTile(
                            name = region.name,
                            count = sigunguCounts[region.name],
                            selected = highlightedSigungu == region.name,
                            numberFormat = numberFormat,
                            onClick = { onRegionTileClick(region.name) },
                        )
                    }
                    if (outsideRegions.isNotEmpty()) {
                        item(span = { GridItemSpan(maxLineSpan) }, key = "header_outside") {
                            Text(
                                text = "기타",
                                style = MaterialTheme.typography.labelMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.padding(top = 6.dp),
                            )
                        }
                        items(outsideRegions, key = { it.name }) { region ->
                            SigunguGridTile(
                                name = region.name,
                                count = sigunguCounts[region.name],
                                selected = highlightedSigungu == region.name,
                                numberFormat = numberFormat,
                                onClick = { onRegionTileClick(region.name) },
                            )
                        }
                    }
                }
            }

            SnackbarHost(
                hostState = snackbarHostState,
                modifier = Modifier
                    .align(Alignment.BottomCenter)
                    .navigationBarsPadding()
                    .padding(horizontal = 12.dp, vertical = 8.dp),
            )
        }
    }
}

@Composable
private fun SigunguGridTile(
    name: String,
    count: Int?,
    selected: Boolean,
    numberFormat: NumberFormat,
    onClick: () -> Unit,
) {
    Surface(
        shape = RoundedCornerShape(10.dp),
        color = if (selected) {
            MaterialTheme.colorScheme.primary
        } else {
            MaterialTheme.colorScheme.surfaceContainer
        },
        border = BorderStroke(
            width = 1.dp,
            color = if (selected) {
                MaterialTheme.colorScheme.primary
            } else {
                MaterialTheme.colorScheme.outlineVariant
            },
        ),
        modifier = Modifier
            .fillMaxWidth()
            .defaultMinSize(minHeight = 48.dp)
            .clip(RoundedCornerShape(10.dp))
            .clickable(onClick = onClick),
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 6.dp, vertical = 9.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center,
        ) {
            Text(
                text = name,
                style = MaterialTheme.typography.labelMedium,
                color = if (selected) {
                    MaterialTheme.colorScheme.onPrimary
                } else {
                    MaterialTheme.colorScheme.onSurface
                },
                fontWeight = if (selected) FontWeight.Bold else FontWeight.SemiBold,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            if (count != null) {
                Spacer(modifier = Modifier.height(2.dp))
                Text(
                    text = "${numberFormat.format(count)}곳",
                    style = MaterialTheme.typography.labelSmall,
                    color = if (selected) {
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

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun CategoryPickerSheet(
    selectedCategories: Set<StoreCategory>,
    selectedSigungu: String?,
    categoryCounts: Map<StoreCategory, Int>,
    onToggle: (StoreCategory) -> Unit,
    onClearAll: () -> Unit,
    onDismiss: () -> Unit,
) {
    val isDark = LocalIsDarkTheme.current
    val maxGridHeight = (LocalConfiguration.current.screenHeightDp * 0.48f).dp.coerceIn(220.dp, 400.dp)
    val numberFormat = remember { NumberFormat.getNumberInstance(Locale.KOREA) }
    val regionScopeLabel = selectedSigungu ?: "전남 전체"
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = sheetState,
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 20.dp)
                .navigationBarsPadding()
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
                            "$regionScopeLabel 기준 · 원하는 업종을 여러 개 선택하세요."
                        } else {
                            "$regionScopeLabel 기준 · ${selectedCategories.size}개 업종 선택됨"
                        },
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                TextButton(
                    onClick = onClearAll,
                    enabled = selectedCategories.isNotEmpty(),
                    modifier = Modifier.defaultMinSize(minHeight = 48.dp),
                ) {
                    Text("전체 해제")
                }
            }
            Spacer(modifier = Modifier.height(10.dp))
            LazyVerticalGrid(
                columns = GridCells.Fixed(2),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
                modifier = Modifier.heightIn(max = maxGridHeight),
            ) {
                items(StoreCategory.officialCategories, key = { it.code }) { category ->
                    val isSelected = category in selectedCategories
                    val count = categoryCounts[category] ?: 0
                    val isEmpty = count == 0 && categoryCounts.isNotEmpty()
                    val categoryColor = Color(if (isDark) category.darkColorArgb else category.colorArgb)
                    Surface(
                        shape = RoundedCornerShape(12.dp),
                        color = if (isSelected) {
                            MaterialTheme.colorScheme.secondaryContainer
                        } else {
                            MaterialTheme.colorScheme.surfaceContainer
                        },
                        border = BorderStroke(
                            width = 1.dp,
                            color = if (isSelected) {
                                MaterialTheme.colorScheme.secondary
                            } else {
                                MaterialTheme.colorScheme.outlineVariant
                            },
                        ),
                        modifier = Modifier
                            .fillMaxWidth()
                            .heightIn(min = 52.dp)
                            .clip(RoundedCornerShape(12.dp))
                            .clickable { onToggle(category) },
                    ) {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(horizontal = 10.dp, vertical = 10.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            Icon(
                                imageVector = if (isSelected) Icons.Filled.Check else category.icon,
                                contentDescription = null,
                                modifier = Modifier.size(18.dp),
                                tint = if (isSelected) {
                                    MaterialTheme.colorScheme.onSecondaryContainer
                                } else if (isEmpty) {
                                    MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.45f)
                                } else {
                                    categoryColor
                                },
                            )
                            Column(modifier = Modifier.weight(1f)) {
                                Text(
                                    text = category.displayName,
                                    style = MaterialTheme.typography.labelMedium,
                                    fontWeight = if (isSelected) FontWeight.Bold else FontWeight.Medium,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                    color = if (isSelected) {
                                        MaterialTheme.colorScheme.onSecondaryContainer
                                    } else if (isEmpty) {
                                        MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.55f)
                                    } else {
                                        MaterialTheme.colorScheme.onSurface
                                    },
                                )
                                if (categoryCounts.isNotEmpty()) {
                                    Text(
                                        text = "${numberFormat.format(count)}곳",
                                        style = MaterialTheme.typography.labelSmall,
                                        color = if (isSelected) {
                                            MaterialTheme.colorScheme.onSecondaryContainer.copy(alpha = 0.85f)
                                        } else if (isEmpty) {
                                            MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.45f)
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
            Spacer(modifier = Modifier.height(12.dp))
            Button(
                onClick = onDismiss,
                modifier = Modifier
                    .fillMaxWidth()
                    .defaultMinSize(minHeight = 48.dp),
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
    val isSkyview = selectedStyle == MapVisualStyle.SKYVIEW
    val nextStyle = if (isSkyview) MapVisualStyle.NORMAL else MapVisualStyle.SKYVIEW
    val containerColor = if (isSkyview) {
        MaterialTheme.colorScheme.primary
    } else {
        MaterialTheme.colorScheme.surface
    }
    val contentColor = if (isSkyview) {
        MaterialTheme.colorScheme.onPrimary
    } else {
        MaterialTheme.colorScheme.onSurfaceVariant
    }

    FloatingActionButton(
        onClick = { onSelectStyle(nextStyle) },
        containerColor = containerColor,
        contentColor = contentColor,
        modifier = Modifier.size(56.dp),
    ) {
        Column(
            modifier = Modifier.padding(horizontal = 2.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center,
        ) {
            Icon(
                imageVector = if (isSkyview) Icons.Outlined.Map else Icons.Outlined.SatelliteAlt,
                contentDescription = if (isSkyview) "일반 지도뷰로 전환" else "스카이뷰로 전환",
                modifier = Modifier.size(20.dp),
            )
            Spacer(modifier = Modifier.height(2.dp))
            Text(
                text = nextStyle.label,
                fontSize = 10.sp,
                lineHeight = 11.sp,
                fontWeight = FontWeight.SemiBold,
                maxLines = 1,
                softWrap = false,
                overflow = TextOverflow.Ellipsis,
            )
        }
    }
}

@Composable
private fun MapZoomControls(
    onZoomIn: () -> Unit,
    onZoomOut: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Surface(
        modifier = modifier.width(48.dp),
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
                modifier = Modifier.size(48.dp),
            ) {
                Icon(
                    imageVector = Icons.Filled.Add,
                    contentDescription = "지도 확대",
                    tint = MaterialTheme.colorScheme.onSurface,
                    modifier = Modifier.size(20.dp),
                )
            }
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
            IconButton(
                onClick = onZoomOut,
                modifier = Modifier.size(48.dp),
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

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun MapAppChoiceDialog(
    storeName: String,
    travelMode: TravelMode,
    onChoose: (ExternalMapPreference, rememberAsDefault: Boolean) -> Unit,
    onDismiss: () -> Unit,
) {
    var rememberDefault by remember { mutableStateOf(false) }

    BasicAlertDialog(onDismissRequest = onDismiss) {
        Surface(
            shape = AlertDialogDefaults.shape,
            color = AlertDialogDefaults.containerColor,
            tonalElevation = AlertDialogDefaults.TonalElevation,
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(
                modifier = Modifier.padding(
                    start = 24.dp,
                    top = 24.dp,
                    end = 24.dp,
                    bottom = 10.dp,
                ),
            ) {
                Text(
                    text = "길찾기 앱 선택",
                    style = MaterialTheme.typography.headlineSmall,
                    color = AlertDialogDefaults.titleContentColor,
                )
                Spacer(modifier = Modifier.height(14.dp))
                Text(
                    text = "'$storeName' (${travelMode.label}) 경로를 열 지도 앱을 선택해 주세요.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = AlertDialogDefaults.textContentColor,
                )
                Spacer(modifier = Modifier.height(12.dp))
                Button(
                    onClick = { onChoose(ExternalMapPreference.NAVER, rememberDefault) },
                    modifier = Modifier
                        .fillMaxWidth()
                        .defaultMinSize(minHeight = 48.dp),
                ) {
                    Icon(Icons.Outlined.Directions, contentDescription = null, modifier = Modifier.size(18.dp))
                    Spacer(modifier = Modifier.width(6.dp))
                    Text("네이버지도로 길찾기")
                }
                Spacer(modifier = Modifier.height(8.dp))
                FilledTonalButton(
                    onClick = { onChoose(ExternalMapPreference.KAKAO, rememberDefault) },
                    modifier = Modifier
                        .fillMaxWidth()
                        .defaultMinSize(minHeight = 48.dp),
                ) {
                    Icon(Icons.Outlined.Directions, contentDescription = null, modifier = Modifier.size(18.dp))
                    Spacer(modifier = Modifier.width(6.dp))
                    Text("카카오맵으로 길찾기")
                }
                Spacer(modifier = Modifier.height(10.dp))
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(8.dp))
                        .clickable { rememberDefault = !rememberDefault }
                        .padding(vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Checkbox(
                        checked = rememberDefault,
                        onCheckedChange = null,
                    )
                    Spacer(modifier = Modifier.width(8.dp))
                    Text(
                        text = "선택한 앱을 기본 지도 앱으로 기억",
                        style = MaterialTheme.typography.bodySmall,
                        color = AlertDialogDefaults.textContentColor,
                    )
                }
                Spacer(modifier = Modifier.height(4.dp))
                CompositionLocalProvider(LocalMinimumInteractiveComponentSize provides Dp.Unspecified) {
                    Box(
                        modifier = Modifier.fillMaxWidth(),
                        contentAlignment = Alignment.CenterEnd,
                    ) {
                        TextButton(
                            onClick = onDismiss,
                            contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp),
                            modifier = Modifier.defaultMinSize(minWidth = 48.dp, minHeight = 32.dp),
                        ) {
                            Text("닫기")
                        }
                    }
                }
            }
        }
    }
}
