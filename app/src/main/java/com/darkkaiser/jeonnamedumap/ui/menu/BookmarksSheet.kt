package com.darkkaiser.jeonnamedumap.ui.menu

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Bookmark
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.outlined.BookmarkBorder
import androidx.compose.material.icons.outlined.EditNote
import androidx.compose.material.icons.outlined.History
import androidx.compose.material.icons.outlined.Map
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material.icons.outlined.Share
import androidx.compose.material.icons.outlined.SwapVert
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.PrimaryTabRow
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Tab
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import com.darkkaiser.jeonnamedumap.domain.model.Store
import com.darkkaiser.jeonnamedumap.domain.model.StoreCategory
import com.darkkaiser.jeonnamedumap.ui.common.StoreRowItem
import com.darkkaiser.jeonnamedumap.ui.detail.ExternalMapIntents
import com.darkkaiser.jeonnamedumap.ui.detail.icon

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun BookmarksSheet(
    stores: List<Store>,
    notedStores: List<Store>,
    recentViewedStores: List<Store> = emptyList(),
    storeNotes: Map<String, String>,
    onStoreClick: (Store) -> Unit,
    onToggleBookmark: (Store) -> Unit,
    onQuickDirections: ((Store) -> Unit)? = null,
    onClearRecentViewed: () -> Unit = {},
    onRestoreRecentViewed: (List<String>) -> Unit = {},
    hasUserLocation: Boolean = false,
    onRequestLocationForSort: (() -> Unit)? = null,
    initialSelectedTab: Int = 0,
    onSelectedTabChange: (Int) -> Unit = {},
    initialSelectedCategoryCode: String? = null,
    onSelectedCategoryCodeChange: (String?) -> Unit = {},
    initialSearchQuery: String = "",
    onSearchQueryChange: (String) -> Unit = {},
    initialSortMode: Int = 0,
    onSortModeChange: (Int) -> Unit = {},
    listState: LazyListState? = null,
    onShowAllOnMap: (stores: List<Store>, isBookmarkTab: Boolean, category: StoreCategory?) -> Unit = { _, _, _ -> },
    onDismiss: () -> Unit,
) {
    val context = LocalContext.current
    val keyboardController = LocalSoftwareKeyboardController.current
    var selectedTab by rememberSaveable { mutableIntStateOf(initialSelectedTab) }
    var selectedCategoryCode by rememberSaveable(selectedTab) {
        mutableStateOf(if (selectedTab == initialSelectedTab) initialSelectedCategoryCode else null)
    }
    var searchQuery by rememberSaveable(selectedTab) {
        mutableStateOf(if (selectedTab == initialSelectedTab) initialSearchQuery else "")
    }
    var sortMode by rememberSaveable(selectedTab) {
        mutableIntStateOf(if (selectedTab == initialSelectedTab) initialSortMode else 0)
    } // 0: 기본, 1: 이름 순, 2: 가까운 순
    val selectedCategory = remember(selectedCategoryCode) {
        selectedCategoryCode?.let { StoreCategory.fromCode(it) }
    }
    val coroutineScope = rememberCoroutineScope()
    val snackbarHostState = remember { SnackbarHostState() }
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    val effectiveListState = listState ?: rememberLazyListState()

    val selectTab: (Int) -> Unit = { tab ->
        if (selectedTab != tab) {
            selectedTab = tab
            selectedCategoryCode = null
            searchQuery = ""
            sortMode = 0
            onSelectedTabChange(tab)
            onSelectedCategoryCodeChange(null)
            onSearchQueryChange("")
            onSortModeChange(0)
        }
    }

    LaunchedEffect(effectiveListState.isScrollInProgress) {
        if (effectiveListState.isScrollInProgress) {
            keyboardController?.hide()
        }
    }

    val baseStores = when (selectedTab) {
        0 -> stores
        1 -> notedStores
        else -> recentViewedStores
    }

    val availableCategories = remember(baseStores) {
        StoreCategory.entries.filter { cat -> baseStores.any { it.category == cat } }
    }
    val activeStores = remember(baseStores, selectedCategory, searchQuery, sortMode, storeNotes) {
        val cat = selectedCategory
        val keyword = searchQuery.trim().lowercase()
        val filtered = baseStores.filter { store ->
            val matchesCat = cat == null || store.category == cat
            val matchesQuery = keyword.isEmpty() ||
                store.name.lowercase().contains(keyword) ||
                store.address.lowercase().contains(keyword) ||
                store.sigungu.lowercase().contains(keyword) ||
                storeNotes[store.id].orEmpty().lowercase().contains(keyword)
            matchesCat && matchesQuery
        }
        when (sortMode) {
            1 -> filtered.sortedBy { it.name }
            2 -> filtered.sortedWith(
                compareBy<Store>(
                    { if (it.distanceMeters != null) 0 else 1 },
                    { it.distanceMeters ?: Double.MAX_VALUE },
                    { it.name },
                ),
            )
            else -> filtered
        }
    }
    val hasGeocodedActiveStore = remember(activeStores) {
        activeStores.any { it.hasLocation }
    }
    val shareTitle = remember(selectedTab, selectedCategory) {
        val tabName = when (selectedTab) {
            0 -> "내 즐겨찾기"
            1 -> "메모한 사용처"
            else -> "최근 본 사용처"
        }
        val cat = selectedCategory
        if (cat != null) "$tabName · ${cat.shortLabel}" else tabName
    }
    val sortLabel = when (sortMode) {
        1 -> "이름 순"
        2 -> "가까운 순"
        else -> when (selectedTab) {
            1 -> "최신 메모 순"
            2 -> "최근 본 순"
            else -> "기본 순"
        }
    }
    val maxListHeight = (LocalConfiguration.current.screenHeightDp * 0.52f).dp.coerceIn(240.dp, 460.dp)

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = sheetState,
    ) {
        Box(modifier = Modifier.fillMaxWidth()) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .navigationBarsPadding()
                    .imePadding()
                    .padding(bottom = 20.dp),
            ) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 20.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Icon(
                    imageVector = when (selectedTab) {
                        0 -> Icons.Filled.Bookmark
                        1 -> Icons.Outlined.EditNote
                        else -> Icons.Outlined.History
                    },
                    contentDescription = null,
                    tint = MaterialTheme.colorScheme.primary,
                )
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = "내 즐겨찾기 · 메모",
                        style = MaterialTheme.typography.titleMedium,
                    )
                    Text(
                        text = "저장·메모·최근 본 사용처를 한눈에 보고 바로 이동합니다.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                if (selectedTab == 2 && recentViewedStores.isNotEmpty()) {
                    TextButton(
                        onClick = {
                            val snapshot = recentViewedStores.map { it.id }
                            onClearRecentViewed()
                            if (snapshot.isNotEmpty()) {
                                coroutineScope.launch {
                                    snackbarHostState.currentSnackbarData?.dismiss()
                                    val result = snackbarHostState.showSnackbar(
                                        message = "최근 본 사용처 기록을 비웠습니다.",
                                        actionLabel = "실행 취소",
                                        duration = SnackbarDuration.Short,
                                    )
                                    if (result == SnackbarResult.ActionPerformed) {
                                        onRestoreRecentViewed(snapshot)
                                    }
                                }
                            }
                        },
                    ) {
                        Text("비우기", style = MaterialTheme.typography.labelMedium)
                    }
                }
            }

            Spacer(modifier = Modifier.height(10.dp))

            PrimaryTabRow(
                selectedTabIndex = selectedTab,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Tab(
                    selected = selectedTab == 0,
                    onClick = { selectTab(0) },
                    text = { Text("찜 (${stores.size})", maxLines = 1, softWrap = false) },
                )
                Tab(
                    selected = selectedTab == 1,
                    onClick = { selectTab(1) },
                    text = { Text("메모 (${notedStores.size})", maxLines = 1, softWrap = false) },
                )
                Tab(
                    selected = selectedTab == 2,
                    onClick = { selectTab(2) },
                    text = { Text("최근 (${recentViewedStores.size})", maxLines = 1, softWrap = false) },
                )
            }

            // 항목이 6개 이상일 때 빠른 검색 입력창 표시
            if (baseStores.size >= 6 || searchQuery.isNotEmpty()) {
                OutlinedTextField(
                    value = searchQuery,
                    onValueChange = {
                        searchQuery = it
                        onSearchQueryChange(it)
                    },
                    placeholder = { Text("이름·주소·메모 검색") },
                    singleLine = true,
                    shape = RoundedCornerShape(12.dp),
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                    keyboardActions = KeyboardActions(
                        onSearch = { keyboardController?.hide() },
                    ),
                    leadingIcon = {
                        Icon(
                            imageVector = Icons.Outlined.Search,
                            contentDescription = null,
                            modifier = Modifier.size(18.dp),
                        )
                    },
                    trailingIcon = {
                        if (searchQuery.isNotEmpty()) {
                            IconButton(
                                onClick = {
                                    searchQuery = ""
                                    onSearchQueryChange("")
                                },
                            ) {
                                Icon(
                                    imageVector = Icons.Filled.Close,
                                    contentDescription = "검색어 지우기",
                                    modifier = Modifier.size(18.dp),
                                )
                            }
                        }
                    },
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 20.dp, vertical = 6.dp),
                )
            }

            // 저장된 업종이 2종 이상이거나 정렬 전환이 필요할 때 칩/정렬 바 표시
            if (availableCategories.size >= 2 || baseStores.size >= 2) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(start = 20.dp, end = 8.dp, top = 4.dp, bottom = 2.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    if (availableCategories.size >= 2) {
                        LazyRow(
                            modifier = Modifier.weight(1f),
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                        ) {
                            item(key = "bm_cat_all") {
                                FilterChip(
                                    selected = selectedCategory == null,
                                    onClick = {
                                        selectedCategoryCode = null
                                        onSelectedCategoryCodeChange(null)
                                    },
                                    label = { Text("전체 (${baseStores.size})") },
                                )
                            }
                            items(availableCategories, key = { it.code }) { category ->
                                val count = baseStores.count { it.category == category }
                                FilterChip(
                                    selected = selectedCategory == category,
                                    onClick = {
                                        val next = if (selectedCategory == category) null else category.code
                                        selectedCategoryCode = next
                                        onSelectedCategoryCodeChange(next)
                                    },
                                    leadingIcon = {
                                        Icon(
                                            imageVector = category.icon,
                                            contentDescription = null,
                                            modifier = Modifier.size(16.dp),
                                        )
                                    },
                                    label = { Text("${category.shortLabel} ($count)") },
                                )
                            }
                        }
                    } else {
                        Spacer(modifier = Modifier.weight(1f))
                    }
                    if (baseStores.size >= 2) {
                        TextButton(
                            onClick = {
                                when (sortMode) {
                                    0 -> {
                                        sortMode = 1
                                        onSortModeChange(1)
                                    }
                                    1 -> {
                                        if (hasUserLocation) {
                                            sortMode = 2
                                            onSortModeChange(2)
                                        } else {
                                            sortMode = 0
                                            onSortModeChange(0)
                                            if (onRequestLocationForSort != null) {
                                                coroutineScope.launch {
                                                    snackbarHostState.currentSnackbarData?.dismiss()
                                                    val result = snackbarHostState.showSnackbar(
                                                        message = "현재 위치를 켜면 가까운 순으로 정렬할 수 있어요.",
                                                        actionLabel = "위치 켜기",
                                                        duration = SnackbarDuration.Short,
                                                    )
                                                    if (result == SnackbarResult.ActionPerformed) {
                                                        onRequestLocationForSort()
                                                    }
                                                }
                                            }
                                        }
                                    }
                                    else -> {
                                        sortMode = 0
                                        onSortModeChange(0)
                                    }
                                }
                            },
                            contentPadding = PaddingValues(horizontal = 8.dp, vertical = 6.dp),
                            modifier = Modifier.defaultMinSize(minHeight = 48.dp),
                        ) {
                            Icon(
                                imageVector = Icons.Outlined.SwapVert,
                                contentDescription = null,
                                modifier = Modifier.size(16.dp),
                            )
                            Spacer(modifier = Modifier.width(3.dp))
                            Text(sortLabel, style = MaterialTheme.typography.labelSmall, maxLines = 1)
                        }
                    }
                }
            }

            if (activeStores.isNotEmpty()) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 20.dp, vertical = 6.dp),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    if (hasGeocodedActiveStore) {
                        FilledTonalButton(
                            onClick = {
                                onShowAllOnMap(activeStores, selectedTab == 0, selectedCategory)
                            },
                            contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
                            modifier = Modifier
                                .weight(1f)
                                .defaultMinSize(minHeight = 40.dp),
                        ) {
                            Icon(
                                imageVector = Icons.Outlined.Map,
                                contentDescription = null,
                                modifier = Modifier.size(16.dp),
                            )
                            Spacer(modifier = Modifier.width(6.dp))
                            Text("지도에서 모두 보기", maxLines = 1, overflow = TextOverflow.Ellipsis)
                        }
                    }
                    OutlinedButton(
                        onClick = {
                            ExternalMapIntents.shareStoreList(
                                context = context,
                                title = shareTitle,
                                stores = activeStores,
                                storeNotes = storeNotes,
                            )
                        },
                        contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
                        modifier = Modifier
                            .weight(if (hasGeocodedActiveStore) 0.72f else 1f)
                            .defaultMinSize(minHeight = 40.dp),
                    ) {
                        Icon(
                            imageVector = Icons.Outlined.Share,
                            contentDescription = null,
                            modifier = Modifier.size(16.dp),
                        )
                        Spacer(modifier = Modifier.width(6.dp))
                        Text("목록 공유", maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                }
            }

            if (activeStores.isEmpty()) {
                val isFilteredEmpty = baseStores.isNotEmpty()
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(vertical = 40.dp, horizontal = 24.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Icon(
                        imageVector = if (isFilteredEmpty) {
                            Icons.Outlined.Search
                        } else {
                            when (selectedTab) {
                                0 -> Icons.Outlined.BookmarkBorder
                                1 -> Icons.Outlined.EditNote
                                else -> Icons.Outlined.History
                            }
                        },
                        contentDescription = null,
                        tint = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.55f),
                        modifier = Modifier.size(44.dp),
                    )
                    Spacer(modifier = Modifier.height(10.dp))
                    Text(
                        text = if (isFilteredEmpty) {
                            "조건과 일치하는 사용처가 없습니다"
                        } else {
                            when (selectedTab) {
                                0 -> "저장한 즐겨찾기 사용처가 없습니다"
                                1 -> "메모를 작성한 사용처가 없습니다"
                                else -> "최근 확인한 사용처가 없습니다"
                            }
                        },
                        style = MaterialTheme.typography.titleSmall,
                        textAlign = TextAlign.Center,
                    )
                    Spacer(modifier = Modifier.height(4.dp))
                    Text(
                        text = if (isFilteredEmpty) {
                            "검색어나 선택한 업종 필터를 확인해 보세요."
                        } else {
                            when (selectedTab) {
                                0 -> "자주 방문하는 서점·학원·체험처의 북마크 아이콘을 눌러 저장해 보세요."
                                1 -> "사용처 상세 화면 하단의 '내 메모'에 결제 일정이나 방문 메모를 남겨 보세요."
                                else -> "지도나 검색에서 사용처를 확인하면 이곳에 최근 10곳이 자동으로 기록됩니다."
                            }
                        },
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        textAlign = TextAlign.Center,
                    )
                    if (isFilteredEmpty) {
                        Spacer(modifier = Modifier.height(14.dp))
                        OutlinedButton(
                            onClick = {
                                searchQuery = ""
                                selectedCategoryCode = null
                                onSearchQueryChange("")
                                onSelectedCategoryCodeChange(null)
                                keyboardController?.hide()
                            },
                        ) {
                            Text("검색·필터 초기화")
                        }
                    }
                }
            } else {
                LazyColumn(
                    state = effectiveListState,
                    modifier = Modifier
                        .fillMaxWidth()
                        .heightIn(max = maxListHeight),
                    contentPadding = PaddingValues(vertical = 4.dp),
                ) {
                    items(activeStores, key = { "${selectedTab}_${it.id}" }) { store ->
                        StoreRowItem(
                            store = store,
                            note = storeNotes[store.id],
                            highlightQuery = searchQuery,
                            showSigunguWithDistance = true,
                            horizontalPadding = 20.dp,
                            onClick = { onStoreClick(store) },
                            onToggleBookmark = {
                                val wasBookmarked = store.isBookmarked
                                onToggleBookmark(store)
                                if (wasBookmarked) {
                                    coroutineScope.launch {
                                        snackbarHostState.currentSnackbarData?.dismiss()
                                        val result = snackbarHostState.showSnackbar(
                                            message = "'${store.name}' 즐겨찾기를 해제했습니다.",
                                            actionLabel = "실행 취소",
                                            duration = SnackbarDuration.Short,
                                        )
                                        if (result == SnackbarResult.ActionPerformed) {
                                            onToggleBookmark(store)
                                        }
                                    }
                                }
                            },
                            onQuickDirections = onQuickDirections?.let { action -> { action(store) } },
                        )
                        HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.6f))
                    }
                }
            }
            }

            SnackbarHost(
                hostState = snackbarHostState,
                modifier = Modifier
                    .align(Alignment.BottomCenter)
                    .navigationBarsPadding()
                    .imePadding()
                    .padding(horizontal = 12.dp, vertical = 8.dp),
            )
        }
    }
}
