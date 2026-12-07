package com.darkkaiser.jeonnamedumap.ui.search

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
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
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Bookmark
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.outlined.BookmarkBorder
import androidx.compose.material.icons.outlined.EditNote
import androidx.compose.material.icons.outlined.History
import androidx.compose.material.icons.outlined.LocationOff
import androidx.compose.material.icons.outlined.Search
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
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import com.darkkaiser.jeonnamedumap.domain.model.Store
import com.darkkaiser.jeonnamedumap.domain.model.StoreCategory
import com.darkkaiser.jeonnamedumap.domain.util.DistanceCalculator
import com.darkkaiser.jeonnamedumap.ui.detail.CategoryBadge

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun SearchOverlayScreen(
    query: String,
    recentSearches: List<String>,
    results: List<Store>,
    storeNotes: Map<String, String> = emptyMap(),
    showResultsWhenBlank: Boolean = false,
    selectedSigungu: String? = null,
    selectedCategories: Set<StoreCategory> = emptySet(),
    onlyBookmarked: Boolean = false,
    onClearSigungu: () -> Unit = {},
    onRemoveCategory: (StoreCategory) -> Unit = {},
    onClearBookmarked: () -> Unit = {},
    onClearAllFilters: (() -> Unit)? = null,
    onQueryChange: (String) -> Unit,
    onSubmitSearch: (String) -> Unit,
    onRecentClick: (String) -> Unit,
    onDeleteRecent: (String) -> Unit,
    onClearRecents: () -> Unit,
    onStoreClick: (Store) -> Unit,
    onToggleBookmark: (String) -> Unit,
    onClose: () -> Unit,
) {
    val shouldShowResults = query.isNotBlank() || showResultsWhenBlank
    val hasFilterChips = onlyBookmarked || selectedSigungu != null || selectedCategories.isNotEmpty()
    val hasAnyFilter = hasFilterChips || query.isNotBlank()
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
                    keyboardActions = KeyboardActions(onSearch = { onSubmitSearch(query) }),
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

            // 활성 필터 즉시 해제 칩 바 (검색 화면을 벗어나지 않고 바로 필터 해제 가능)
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
                                        modifier = Modifier.size(15.dp),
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
                                        modifier = Modifier.size(15.dp),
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
                                    modifier = Modifier.size(15.dp),
                                )
                            },
                        )
                    }
                    if (onClearAllFilters != null) {
                        item(key = "filter_clear_all") {
                            TextButton(
                                onClick = onClearAllFilters,
                                contentPadding = PaddingValues(horizontal = 8.dp, vertical = 0.dp),
                            ) {
                                Text("모두 해제", style = MaterialTheme.typography.labelMedium)
                            }
                        }
                    }
                }
                HorizontalDivider()
            }

            // 최근 검색어 (검색어가 비어 있을 때 표시)
            if (query.isBlank() && recentSearches.isNotEmpty()) {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp, vertical = 4.dp),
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
                                onClick = { onRecentClick(term) },
                                label = { Text(term) },
                                leadingIcon = {
                                    Icon(
                                        Icons.Outlined.History,
                                        contentDescription = null,
                                        modifier = Modifier.size(16.dp),
                                    )
                                },
                                trailingIcon = {
                                    Icon(
                                        Icons.Filled.Close,
                                        contentDescription = "삭제",
                                        modifier = Modifier
                                            .size(16.dp)
                                            .clickable { onDeleteRecent(term) },
                                    )
                                },
                            )
                        }
                    }
                }
                Spacer(modifier = Modifier.height(6.dp))
                HorizontalDivider()
            }

            if (!shouldShowResults) {
                // 검색어 입력 전: 최근 검색어 아래 깔끔한 검색 안내만 표시
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 28.dp, vertical = 48.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Icon(
                        imageVector = Icons.Outlined.Search,
                        contentDescription = null,
                        tint = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.55f),
                        modifier = Modifier.size(44.dp),
                    )
                    Spacer(modifier = Modifier.height(12.dp))
                    Text(
                        text = "사용처를 검색해 보세요",
                        style = MaterialTheme.typography.titleMedium,
                        color = MaterialTheme.colorScheme.onSurface,
                        textAlign = TextAlign.Center,
                    )
                    Spacer(modifier = Modifier.height(6.dp))
                    Text(
                        text = "상호명, 업종, 도로명 주소 또는 시·군 이름으로\n전남 전체 사용처를 빠르게 찾을 수 있습니다.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        textAlign = TextAlign.Center,
                    )
                }
            } else {
                // 결과 요약 헤더
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp, vertical = 8.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = "검색 결과 ${results.size}곳 (위치 미확인 포함)",
                        style = MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }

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
                            SearchResultRow(
                                store = store,
                                note = storeNotes[store.id],
                                highlightQuery = query,
                                onClick = { onStoreClick(store) },
                                onToggleBookmark = { onToggleBookmark(store.id) },
                            )
                            HorizontalDivider(color = MaterialTheme.colorScheme.surfaceVariant)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun SearchResultRow(
    store: Store,
    note: String?,
    highlightQuery: String,
    onClick: () -> Unit,
    onToggleBookmark: () -> Unit,
) {
    val distanceLabel = DistanceCalculator.formatDistance(store.distanceMeters)
    val highlightColor = MaterialTheme.colorScheme.primary
    val nameText = remember(store.name, highlightQuery, highlightColor) {
        buildHighlightedText(store.name, highlightQuery, highlightColor)
    }
    val addressRaw = store.address.ifBlank { store.sigungu }
    val addressText = remember(addressRaw, highlightQuery, highlightColor) {
        buildHighlightedText(addressRaw, highlightQuery, highlightColor)
    }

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
                if (!store.hasLocation) {
                    Surface(
                        shape = RoundedCornerShape(6.dp),
                        color = MaterialTheme.colorScheme.errorContainer,
                    ) {
                        Row(
                            modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Icon(
                                Icons.Outlined.LocationOff,
                                contentDescription = null,
                                modifier = Modifier.size(12.dp),
                                tint = MaterialTheme.colorScheme.onErrorContainer,
                            )
                            Spacer(modifier = Modifier.width(3.dp))
                            Text(
                                text = "위치 미확인",
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onErrorContainer,
                            )
                        }
                    }
                } else if (distanceLabel != null) {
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
                text = nameText,
                style = MaterialTheme.typography.titleSmall,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Text(
                text = addressText,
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
                imageVector = if (store.isBookmarked) {
                    Icons.Filled.Bookmark
                } else {
                    Icons.Outlined.BookmarkBorder
                },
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

internal fun buildHighlightedText(
    text: String,
    query: String,
    highlightColor: Color,
): AnnotatedString {
    val keyword = query.trim()
    if (keyword.isEmpty()) return AnnotatedString(text)

    return buildAnnotatedString {
        var cursor = 0
        while (cursor < text.length) {
            val matchIndex = text.indexOf(keyword, startIndex = cursor, ignoreCase = true)
            if (matchIndex < 0) {
                append(text.substring(cursor))
                break
            }
            if (matchIndex > cursor) {
                append(text.substring(cursor, matchIndex))
            }
            val endIndex = (matchIndex + keyword.length).coerceAtMost(text.length)
            withStyle(
                SpanStyle(
                    color = highlightColor,
                    fontWeight = FontWeight.Bold,
                    background = highlightColor.copy(alpha = 0.14f),
                ),
            ) {
                append(text.substring(matchIndex, endIndex))
            }
            cursor = endIndex
        }
    }
}
