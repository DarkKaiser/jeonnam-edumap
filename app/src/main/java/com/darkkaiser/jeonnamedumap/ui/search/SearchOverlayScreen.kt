package com.darkkaiser.jeonnamedumap.ui.search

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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.outlined.History
import androidx.compose.material.icons.outlined.Map
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material.icons.outlined.SwapVert
import androidx.compose.material3.AssistChip
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.InputChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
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
    showResultsWhenBlank: Boolean = false,
    selectedSigungu: String? = null,
    selectedCategories: Set<StoreCategory> = emptySet(),
    onlyBookmarked: Boolean = false,
    onToggleSort: () -> Unit = {},
    onShowResultsOnMap: () -> Unit = {},
    onClearSigungu: () -> Unit = {},
    onRemoveCategory: (StoreCategory) -> Unit = {},
    onClearBookmarked: () -> Unit = {},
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
    val shouldShowResults = query.isNotBlank() || showResultsWhenBlank
    val hasFilterChips = onlyBookmarked || selectedSigungu != null || selectedCategories.isNotEmpty()
    val hasAnyFilter = hasFilterChips || query.isNotBlank()
    val hasGeocodedResult = results.any { it.hasLocation }
    val focusRequester = remember { FocusRequester() }
    val keyboardController = LocalSoftwareKeyboardController.current

    LaunchedEffect(Unit) {
        if (!showResultsWhenBlank) {
            focusRequester.requestFocus()
            keyboardController?.show()
        }
    }
    Surface(
        modifier = Modifier.fillMaxSize(),
        color = MaterialTheme.colorScheme.background,
    ) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .statusBarsPadding()
                .navigationBarsPadding()
                .imePadding(),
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

            // 활성 필터 즉시 해제 칩 바
            if (hasFilterChips) {
                LazyRow(
                    contentPadding = PaddingValues(horizontal = 16.dp),
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(bottom = 6.dp),
                ) {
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
                    if (selectedSigungu != null) {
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
                    if (onClearAllFilters != null) {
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
            }

            if (!shouldShowResults) {
                Column(
                    modifier = Modifier
                        .fillMaxSize()
                        .verticalScroll(rememberScrollState()),
                ) {
                    // 최근 검색어 (48dp 삭제 터치 영역 확보)
                    if (recentSearches.isNotEmpty()) {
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
                                    text = "최근 검색어",
                                    style = MaterialTheme.typography.titleSmall,
                                )
                                TextButton(onClick = onClearRecents) {
                                    Text("전체 삭제", style = MaterialTheme.typography.labelMedium)
                                }
                            }
                            FlowRow(
                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                                verticalArrangement = Arrangement.spacedBy(4.dp),
                            ) {
                                recentSearches.forEach { term ->
                                    InputChip(
                                        selected = false,
                                        onClick = {
                                            keyboardController?.hide()
                                            onRecentClick(term)
                                        },
                                        label = { Text(term) },
                                        leadingIcon = {
                                            Icon(
                                                Icons.Outlined.History,
                                                contentDescription = null,
                                                modifier = Modifier.size(16.dp),
                                            )
                                        },
                                        trailingIcon = {
                                            Box(
                                                modifier = Modifier
                                                    .defaultMinSize(minWidth = 36.dp, minHeight = 36.dp)
                                                    .clickable { onDeleteRecent(term) },
                                                contentAlignment = Alignment.Center,
                                            ) {
                                                Icon(
                                                    Icons.Filled.Close,
                                                    contentDescription = "$term 검색어 삭제",
                                                    modifier = Modifier.size(16.dp),
                                                )
                                            }
                                        },
                                    )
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
                        Spacer(modifier = Modifier.height(8.dp))
                        FlowRow(
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                            verticalArrangement = Arrangement.spacedBy(4.dp),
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
                // 결과 요약 헤더 + 정렬 토글 + '지도에서 보기' 액션
                val countLabel = if (results.size >= MainMapViewModel.SEARCH_RESULT_LIMIT) {
                    "검색 결과 ${MainMapViewModel.SEARCH_RESULT_LIMIT}곳 이상 (상위 ${results.size}곳)"
                } else {
                    "검색 결과 ${results.size}곳 (위치 미확인 포함)"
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
                            onClick = onToggleSort,
                            contentPadding = PaddingValues(horizontal = 10.dp, vertical = 6.dp),
                            modifier = Modifier.defaultMinSize(minHeight = 48.dp),
                        ) {
                            Icon(Icons.Outlined.SwapVert, contentDescription = null, modifier = Modifier.size(16.dp))
                            Spacer(modifier = Modifier.width(4.dp))
                            Text(sortOptionLabel, maxLines = 1)
                        }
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

                if (results.isEmpty()) {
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
                            text = "검색어나 활성화된 업종·지역 필터를 확인해 보세요.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            textAlign = TextAlign.Center,
                        )
                        if (hasAnyFilter && onClearAllFilters != null) {
                            Spacer(modifier = Modifier.height(12.dp))
                            OutlinedButton(onClick = onClearAllFilters) {
                                Text("필터 초기화")
                            }
                        }
                    }
                } else {
                    LazyColumn(modifier = Modifier.fillMaxSize()) {
                        items(results, key = { it.id }) { store ->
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
                }
            }
        }
    }
}

internal fun buildHighlightedText(
    text: String,
    query: String,
    highlightColor: Color,
): AnnotatedString = buildHighlightedStoreText(text, query, highlightColor)
