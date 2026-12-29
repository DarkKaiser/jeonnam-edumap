package com.darkkaiser.jeonnamedumap.ui.search

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.KeyboardArrowUp
import androidx.compose.material.icons.outlined.Category
import androidx.compose.material.icons.outlined.History
import androidx.compose.material.icons.outlined.LocationCity
import androidx.compose.material.icons.outlined.LocationOff
import androidx.compose.material.icons.outlined.Map
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material.icons.outlined.SwapVert
import androidx.compose.material3.AssistChip
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.InputChip
import androidx.compose.material3.LocalMinimumInteractiveComponentSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SmallFloatingActionButton
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import com.darkkaiser.jeonnamedumap.domain.model.Store
import com.darkkaiser.jeonnamedumap.domain.model.StoreCategory
import com.darkkaiser.jeonnamedumap.ui.common.StoreRowItem
import com.darkkaiser.jeonnamedumap.ui.common.buildHighlightedStoreText
import com.darkkaiser.jeonnamedumap.ui.main.MainMapViewModel

private val RECOMMENDED_SEARCH_KEYWORDS = listOf(
    "서점",
    "문구",
    "안경",
    "태권도",
    "피아노",
    "미술",
    "아동복",
    "체험",
)

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun SearchOverlayScreen(
    query: String,
    recentSearches: List<String>,
    recentViewedStores: List<Store> = emptyList(),
    results: List<Store>,
    storeNotes: Map<String, String> = emptyMap(),
    sortOptionLabel: String = "가까운 순",
    hasUserLocation: Boolean = true,
    showResultsWhenBlank: Boolean = false,
    onlyUngeocoded: Boolean = false,
    ungeocodedCount: Int = 0,
    onToggleUngeocodedOnly: ((Boolean) -> Unit)? = null,
    initialOnlyUngeocoded: Boolean = false,
    onConsumeInitialOnlyUngeocoded: () -> Unit = {},
    selectedSigungu: String? = null,
    selectedCategories: Set<StoreCategory> = emptySet(),
    onlyBookmarked: Boolean = false,
    snackbarHostState: SnackbarHostState = remember { SnackbarHostState() },
    onToggleSort: () -> Unit = {},
    onRequestLocationForSort: () -> Unit = {},
    onShowResultsOnMap: () -> Unit = {},
    onClearSigungu: () -> Unit = {},
    onRemoveCategory: (StoreCategory) -> Unit = {},
    onClearBookmarked: () -> Unit = {},
    onOpenSigunguPicker: () -> Unit = {},
    onOpenCategoryPicker: () -> Unit = {},
    onClearAllFilters: (() -> Unit)? = null,
    onQueryChange: (String) -> Unit,
    onSubmitSearch: (String) -> Unit,
    onRecentClick: (String) -> Unit,
    onDeleteRecent: (String) -> Unit,
    onClearRecents: () -> Unit,
    onClearRecentViewed: () -> Unit = {},
    onStoreClick: (Store) -> Unit,
    onToggleBookmark: (String) -> Unit,
    onQuickDirections: ((Store) -> Unit)? = null,
    onClose: () -> Unit,
) {
    val hasFilterChips = onlyBookmarked || selectedSigungu != null || selectedCategories.isNotEmpty()
    val hasAnyFilter = hasFilterChips || query.isNotBlank()
    var showFilterResults by rememberSaveable { mutableStateOf(false) }
    var lastObservedSigungu by remember { mutableStateOf(selectedSigungu) }
    var lastObservedCategories by remember { mutableStateOf(selectedCategories) }
    var localOnlyUngeocoded by rememberSaveable { mutableStateOf(initialOnlyUngeocoded) }
    val effectiveOnlyUngeocoded = if (onToggleUngeocodedOnly != null) onlyUngeocoded else localOnlyUngeocoded
    val shouldShowResults = query.isNotBlank() ||
        showResultsWhenBlank ||
        effectiveOnlyUngeocoded ||
        (hasFilterChips && showFilterResults)
    val effectiveUngeocodedCount = if (onToggleUngeocodedOnly != null) {
        ungeocodedCount
    } else {
        remember(results) { results.count { !it.hasLocation } }
    }
    val displayedResults = remember(results, effectiveOnlyUngeocoded) {
        if (effectiveOnlyUngeocoded) results.filter { !it.hasLocation } else results
    }
    val hasGeocodedResult = displayedResults.any { it.hasLocation }
    val focusRequester = remember { FocusRequester() }
    val keyboardController = LocalSoftwareKeyboardController.current
    val coroutineScope = rememberCoroutineScope()
    val resultsListState = rememberLazyListState()
    val showScrollToTop by remember {
        derivedStateOf { resultsListState.firstVisibleItemIndex >= 4 }
    }

    LaunchedEffect(selectedSigungu, selectedCategories) {
        val sigunguChanged = selectedSigungu != lastObservedSigungu
        val categoriesChanged = selectedCategories != lastObservedCategories
        lastObservedSigungu = selectedSigungu
        lastObservedCategories = selectedCategories
        if ((sigunguChanged && selectedSigungu != null) || (categoriesChanged && selectedCategories.isNotEmpty())) {
            showFilterResults = true
            keyboardController?.hide()
        }
    }

    LaunchedEffect(initialOnlyUngeocoded) {
        if (initialOnlyUngeocoded) {
            if (onToggleUngeocodedOnly != null) {
                onToggleUngeocodedOnly(true)
            } else {
                localOnlyUngeocoded = true
            }
            showFilterResults = true
            onConsumeInitialOnlyUngeocoded()
        }
    }

    LaunchedEffect(hasFilterChips) {
        if (!hasFilterChips) {
            showFilterResults = false
        }
    }

    LaunchedEffect(resultsListState.isScrollInProgress) {
        if (resultsListState.isScrollInProgress) {
            keyboardController?.hide()
        }
    }

    LaunchedEffect(query, effectiveOnlyUngeocoded, sortOptionLabel) {
        if (resultsListState.firstVisibleItemIndex > 0 || resultsListState.firstVisibleItemScrollOffset > 0) {
            resultsListState.scrollToItem(0)
        }
    }

    LaunchedEffect(Unit) {
        if (!showResultsWhenBlank && !effectiveOnlyUngeocoded && !initialOnlyUngeocoded && query.isBlank()) {
            focusRequester.requestFocus()
            keyboardController?.show()
        }
    }
    Surface(
        modifier = Modifier.fillMaxSize(),
        color = MaterialTheme.colorScheme.background,
    ) {
        Box(
            modifier = Modifier
                .fillMaxSize()
                .statusBarsPadding()
                .navigationBarsPadding()
                .imePadding(),
        ) {
            Column(
                modifier = Modifier.fillMaxSize(),
            ) {
            // 상단 검색 입력 바
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 12.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                IconButton(onClick = onClose) {
                    Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "뒤로가기")
                }
                OutlinedTextField(
                    value = query,
                    onValueChange = onQueryChange,
                    placeholder = { Text("상호명, 업종, 도로명 주소 검색") },
                    singleLine = true,
                    shape = RoundedCornerShape(14.dp),
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                    keyboardActions = KeyboardActions(
                        onSearch = {
                            keyboardController?.hide()
                            onSubmitSearch(query)
                        },
                    ),
                    trailingIcon = {
                        if (query.isNotEmpty()) {
                            IconButton(onClick = { onQueryChange("") }) {
                                Icon(Icons.Filled.Close, contentDescription = "검색어 지우기")
                            }
                        }
                    },
                    modifier = Modifier
                        .weight(1f)
                        .focusRequester(focusRequester),
                )
            }

            // 필터 추가 및 활성 필터 즉시 해제 칩 바
            LazyRow(
                contentPadding = PaddingValues(horizontal = 16.dp),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(bottom = 6.dp),
            ) {
                if (selectedSigungu == null) {
                    item(key = "add_sigungu_filter") {
                        AssistChip(
                            onClick = {
                                keyboardController?.hide()
                                onOpenSigunguPicker()
                            },
                            label = { Text("지역") },
                            leadingIcon = {
                                Icon(
                                    imageVector = Icons.Outlined.LocationCity,
                                    contentDescription = null,
                                    modifier = Modifier.size(16.dp),
                                )
                            },
                        )
                    }
                } else {
                    item(key = "filter_sigungu") {
                        InputChip(
                            selected = true,
                            onClick = onClearSigungu,
                            label = { Text(selectedSigungu) },
                            trailingIcon = {
                                Icon(
                                    Icons.Filled.Close,
                                    contentDescription = "지역 필터 해제",
                                    modifier = Modifier.size(16.dp),
                                )
                            },
                        )
                    }
                }
                item(key = "add_category_filter") {
                    AssistChip(
                        onClick = {
                            keyboardController?.hide()
                            onOpenCategoryPicker()
                        },
                        label = { Text(if (selectedCategories.isEmpty()) "업종" else "업종 추가") },
                        leadingIcon = {
                            Icon(
                                imageVector = Icons.Outlined.Category,
                                contentDescription = null,
                                modifier = Modifier.size(16.dp),
                            )
                        },
                    )
                }
                if (onlyBookmarked) {
                    item(key = "filter_bookmarked") {
                        InputChip(
                            selected = true,
                            onClick = onClearBookmarked,
                            label = { Text("즐겨찾기") },
                            trailingIcon = {
                                Icon(
                                    Icons.Filled.Close,
                                    contentDescription = "즐겨찾기 필터 해제",
                                    modifier = Modifier.size(16.dp),
                                )
                            },
                        )
                    }
                }
                items(
                    StoreCategory.officialCategories.filter { it in selectedCategories },
                    key = { "filter_cat_${it.code}" },
                ) { category ->
                    InputChip(
                        selected = true,
                        onClick = { onRemoveCategory(category) },
                        label = { Text(category.shortLabel) },
                        trailingIcon = {
                            Icon(
                                Icons.Filled.Close,
                                contentDescription = "${category.shortLabel} 필터 해제",
                                modifier = Modifier.size(16.dp),
                            )
                        },
                    )
                }
                if (hasFilterChips && onClearAllFilters != null) {
                    item(key = "filter_clear_all") {
                        TextButton(
                            onClick = onClearAllFilters,
                            modifier = Modifier.defaultMinSize(minHeight = 48.dp),
                        ) {
                            Text("모두 해제", style = MaterialTheme.typography.labelMedium)
                        }
                    }
                }
            }
            HorizontalDivider()

            if (!shouldShowResults) {
                Column(
                    modifier = Modifier
                        .fillMaxSize()
                        .verticalScroll(rememberScrollState()),
                ) {
                    if (hasFilterChips) {
                        val filterCountText = if (results.size >= MainMapViewModel.SEARCH_RESULT_LIMIT) {
                            "${MainMapViewModel.SEARCH_RESULT_LIMIT}곳 이상"
                        } else {
                            "${results.size}곳"
                        }
                        FilledTonalButton(
                            onClick = {
                                keyboardController?.hide()
                                showFilterResults = true
                            },
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(horizontal = 16.dp, vertical = 10.dp)
                                .defaultMinSize(minHeight = 46.dp),
                        ) {
                            Icon(
                                imageVector = Icons.Outlined.Search,
                                contentDescription = null,
                                modifier = Modifier.size(18.dp),
                            )
                            Spacer(modifier = Modifier.width(6.dp))
                            Text("선택한 필터 사용처 $filterCountText 바로 보기")
                        }
                        HorizontalDivider()
                    }
                    // 최근 검색어 (행 단위 리스트로 48dp 삭제 터치 영역을 분리해 오탭 방지)
                    if (recentSearches.isNotEmpty()) {
                        Column(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(top = 6.dp),
                        ) {
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(start = 16.dp, end = 8.dp),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Text(
                                    text = "최근 검색어",
                                    style = MaterialTheme.typography.titleSmall,
                                )
                                TextButton(onClick = onClearRecents) {
                                    Text("전체 삭제", style = MaterialTheme.typography.labelMedium)
                                }
                            }
                            recentSearches.forEach { term ->
                                Row(
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .defaultMinSize(minHeight = 48.dp)
                                        .clickable {
                                            keyboardController?.hide()
                                            onRecentClick(term)
                                        }
                                        .padding(start = 16.dp, end = 4.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    Icon(
                                        imageVector = Icons.Outlined.History,
                                        contentDescription = null,
                                        tint = MaterialTheme.colorScheme.onSurfaceVariant,
                                        modifier = Modifier.size(18.dp),
                                    )
                                    Spacer(modifier = Modifier.width(12.dp))
                                    Text(
                                        text = term,
                                        style = MaterialTheme.typography.bodyLarge,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                        modifier = Modifier.weight(1f),
                                    )
                                    IconButton(
                                        onClick = { onDeleteRecent(term) },
                                    ) {
                                        Icon(
                                            imageVector = Icons.Filled.Close,
                                            contentDescription = "$term 검색어 삭제",
                                            tint = MaterialTheme.colorScheme.onSurfaceVariant,
                                            modifier = Modifier.size(18.dp),
                                        )
                                    }
                                }
                            }
                        }
                        HorizontalDivider()
                    }

                    // 학부모·학생 다빈도 추천 검색어 프리셋
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 16.dp, vertical = 12.dp),
                    ) {
                        Text(
                            text = "자주 찾는 키워드",
                            style = MaterialTheme.typography.titleSmall,
                        )
                        Spacer(modifier = Modifier.height(10.dp))
                        CompositionLocalProvider(LocalMinimumInteractiveComponentSize provides Dp.Unspecified) {
                            FlowRow(
                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                                verticalArrangement = Arrangement.spacedBy(8.dp),
                            ) {
                                RECOMMENDED_SEARCH_KEYWORDS.forEach { keyword ->
                                    AssistChip(
                                        onClick = {
                                            keyboardController?.hide()
                                            onRecentClick(keyword)
                                        },
                                        label = { Text(keyword) },
                                        leadingIcon = {
                                            Icon(
                                                imageVector = Icons.Outlined.Search,
                                                contentDescription = null,
                                                modifier = Modifier.size(16.dp),
                                            )
                                        },
                                    )
                                }
                            }
                        }
                    }

                    // 최근 본 사용처 (최대 10곳)
                    if (recentViewedStores.isNotEmpty()) {
                        HorizontalDivider()
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(start = 16.dp, end = 8.dp, top = 8.dp, bottom = 2.dp),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(
                                text = "최근 본 사용처",
                                style = MaterialTheme.typography.titleSmall,
                            )
                            TextButton(onClick = onClearRecentViewed) {
                                Text("기록 비우기", style = MaterialTheme.typography.labelMedium)
                            }
                        }
                        recentViewedStores.forEach { store ->
                            StoreRowItem(
                                store = store,
                                note = storeNotes[store.id],
                                showSigunguWithDistance = true,
                                onClick = {
                                    keyboardController?.hide()
                                    onStoreClick(store)
                                },
                                onToggleBookmark = { onToggleBookmark(store.id) },
                                onQuickDirections = onQuickDirections?.let { action -> { action(store) } },
                            )
                            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.6f))
                        }
                    } else if (recentSearches.isEmpty()) {
                        Column(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(horizontal = 28.dp, vertical = 32.dp),
                            horizontalAlignment = Alignment.CenterHorizontally,
                        ) {
                            Icon(
                                imageVector = Icons.Outlined.Search,
                                contentDescription = null,
                                tint = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.55f),
                                modifier = Modifier.size(40.dp),
                            )
                            Spacer(modifier = Modifier.height(10.dp))
                            Text(
                                text = "상호명, 업종, 도로명 주소 또는 시·군 이름으로\n전남 전체 사용처를 빠르게 찾을 수 있습니다.",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                textAlign = TextAlign.Center,
                            )
                        }
                    }
                }
            } else {
                // 결과 요약 헤더 + 정렬 토글 + '위치 미확인만' 필터 + '지도에서 보기' 액션
                val countLabel = if (effectiveOnlyUngeocoded) {
                    if (displayedResults.size >= MainMapViewModel.SEARCH_RESULT_LIMIT) {
                        "위치 미확인 사용처 ${MainMapViewModel.SEARCH_RESULT_LIMIT}곳 이상 (상위 ${displayedResults.size}곳)"
                    } else {
                        "위치 미확인 사용처 ${displayedResults.size}곳"
                    }
                } else if (results.size >= MainMapViewModel.SEARCH_RESULT_LIMIT) {
                    "검색 결과 ${MainMapViewModel.SEARCH_RESULT_LIMIT}곳 이상 (상위 ${results.size}곳)"
                } else {
                    "검색 결과 ${results.size}곳 (위치 미확인 포함)"
                }
                val displayedSortLabel = if (!hasUserLocation && sortOptionLabel == "가까운 순") {
                    "이름 순"
                } else {
                    sortOptionLabel
                }
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp, vertical = 6.dp),
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = countLabel,
                            style = MaterialTheme.typography.labelMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.weight(1f),
                        )
                        TextButton(
                            onClick = {
                                if (!hasUserLocation) {
                                    onRequestLocationForSort()
                                } else {
                                    onToggleSort()
                                }
                            },
                            contentPadding = PaddingValues(horizontal = 10.dp, vertical = 6.dp),
                            modifier = Modifier.defaultMinSize(minHeight = 48.dp),
                        ) {
                            Icon(Icons.Outlined.SwapVert, contentDescription = null, modifier = Modifier.size(16.dp))
                            Spacer(modifier = Modifier.width(4.dp))
                            Text(displayedSortLabel, maxLines = 1)
                        }
                    }
                    if (effectiveUngeocodedCount > 0 || effectiveOnlyUngeocoded) {
                        FilterChip(
                            selected = effectiveOnlyUngeocoded,
                            onClick = {
                                val next = !effectiveOnlyUngeocoded
                                if (onToggleUngeocodedOnly != null) {
                                    onToggleUngeocodedOnly(next)
                                } else {
                                    localOnlyUngeocoded = next
                                }
                            },
                            leadingIcon = {
                                Icon(
                                    imageVector = Icons.Outlined.LocationOff,
                                    contentDescription = null,
                                    modifier = Modifier.size(16.dp),
                                )
                            },
                            label = {
                                Text("위치 미확인만 ($effectiveUngeocodedCount)")
                            },
                            modifier = Modifier.padding(bottom = 4.dp),
                        )
                    }
                    if (hasGeocodedResult) {
                        FilledTonalButton(
                            onClick = {
                                keyboardController?.hide()
                                onShowResultsOnMap()
                            },
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(bottom = 4.dp)
                                .defaultMinSize(minHeight = 44.dp),
                        ) {
                            Icon(Icons.Outlined.Map, contentDescription = null, modifier = Modifier.size(18.dp))
                            Spacer(modifier = Modifier.width(6.dp))
                            Text("검색 결과 지도에서 보기")
                        }
                    }
                }
                HorizontalDivider()

                if (displayedResults.isEmpty()) {
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(32.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                    ) {
                        Text(
                            text = "일치하는 사용처가 없습니다.",
                            style = MaterialTheme.typography.titleSmall,
                        )
                        Spacer(modifier = Modifier.height(4.dp))
                        Text(
                            text = if (effectiveOnlyUngeocoded) {
                                "현재 조건에 위치 미확인 사용처가 없습니다."
                            } else {
                                "검색어나 활성화된 업종·지역 필터를 확인해 보세요."
                            },
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            textAlign = TextAlign.Center,
                        )
                        Spacer(modifier = Modifier.height(12.dp))
                        if (effectiveOnlyUngeocoded) {
                            OutlinedButton(
                                onClick = {
                                    if (onToggleUngeocodedOnly != null) {
                                        onToggleUngeocodedOnly(false)
                                    } else {
                                        localOnlyUngeocoded = false
                                    }
                                },
                            ) {
                                Text("전체 결과 보기")
                            }
                        } else if (hasAnyFilter && onClearAllFilters != null) {
                            OutlinedButton(onClick = onClearAllFilters) {
                                Text("필터 초기화")
                            }
                        }
                    }
                } else {
                    Box(modifier = Modifier.fillMaxSize()) {
                        LazyColumn(
                            state = resultsListState,
                            modifier = Modifier.fillMaxSize(),
                            contentPadding = PaddingValues(bottom = 76.dp),
                        ) {
                            items(displayedResults, key = { it.id }) { store ->
                                StoreRowItem(
                                    store = store,
                                    note = storeNotes[store.id],
                                    highlightQuery = query,
                                    onClick = {
                                        keyboardController?.hide()
                                        onStoreClick(store)
                                    },
                                    onToggleBookmark = { onToggleBookmark(store.id) },
                                    onQuickDirections = onQuickDirections?.let { action -> { action(store) } },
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
                                    coroutineScope.launch {
                                        resultsListState.animateScrollToItem(0)
                                    }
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

            SnackbarHost(
                hostState = snackbarHostState,
                modifier = Modifier
                    .align(Alignment.BottomCenter)
                    .padding(horizontal = 12.dp, vertical = 8.dp),
            )
        }
    }
}

internal fun buildHighlightedText(
    text: String,
    query: String,
    highlightColor: Color,
): AnnotatedString = buildHighlightedStoreText(text, query, highlightColor)
