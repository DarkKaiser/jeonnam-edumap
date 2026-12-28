package com.darkkaiser.jeonnamedumap.ui.detail

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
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
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.DirectionsWalk
import androidx.compose.material.icons.filled.Bookmark
import androidx.compose.material.icons.outlined.Apartment
import androidx.compose.material.icons.outlined.BookmarkBorder
import androidx.compose.material.icons.outlined.ContentCopy
import androidx.compose.material.icons.outlined.Directions
import androidx.compose.material.icons.outlined.DirectionsCar
import androidx.compose.material.icons.outlined.DirectionsTransit
import androidx.compose.material.icons.outlined.EditNote
import androidx.compose.material.icons.outlined.LocationOff
import androidx.compose.material.icons.outlined.LocationOn
import androidx.compose.material.icons.outlined.Phone
import androidx.compose.material.icons.outlined.Share
import androidx.compose.material.icons.outlined.TravelExplore
import androidx.compose.material.icons.outlined.Tune
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.AlertDialogDefaults
import androidx.compose.material3.BasicAlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LocalMinimumInteractiveComponentSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SheetValue
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import com.darkkaiser.jeonnamedumap.domain.model.ExternalMapPreference
import com.darkkaiser.jeonnamedumap.domain.model.Store
import com.darkkaiser.jeonnamedumap.domain.model.StoreCategory
import com.darkkaiser.jeonnamedumap.domain.model.TravelMode
import com.darkkaiser.jeonnamedumap.domain.util.DistanceCalculator
import com.darkkaiser.jeonnamedumap.ui.common.StoreRowItem
import com.darkkaiser.jeonnamedumap.ui.theme.LocalIsDarkTheme

private enum class PendingDetailNavigationAction {
    DISMISS,
    OPEN_MAP_SETTINGS,
    OPEN_SAME_BUILDING,
    SHOW_ON_MAP,
}

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun StoreDetailSheet(
    store: Store,
    externalMapPreference: ExternalMapPreference = ExternalMapPreference.BOTH,
    travelMode: TravelMode = TravelMode.CAR,
    note: String = "",
    sameBuildingStores: List<Store> = emptyList(),
    onSelectTravelMode: (TravelMode) -> Unit = {},
    onSaveNote: ((String) -> Unit)? = null,
    onDeleteNoteWithUndo: ((previousNote: String) -> Unit)? = null,
    onOpenSameBuildingStores: (() -> Unit)? = null,
    onShowOnMap: (() -> Unit)? = null,
    onFeedbackMessage: ((String) -> Unit)? = null,
    onDismiss: () -> Unit,
    onToggleBookmark: (String) -> Unit,
    onSelectExternalMapPreference: ((ExternalMapPreference) -> Unit)? = null,
    onOpenMapSettings: (() -> Unit)? = null,
) {
    val context = LocalContext.current
    val haptic = LocalHapticFeedback.current
    val keyboardController = LocalSoftwareKeyboardController.current
    val coroutineScope = rememberCoroutineScope()
    val snackbarHostState = remember { SnackbarHostState() }
    val scrollState = rememberScrollState()
    val noteFocusRequester = remember { FocusRequester() }
    val distanceLabel = DistanceCalculator.formatDistance(store.distanceMeters)
    var isEditingNote by rememberSaveable(store.id) { mutableStateOf(false) }
    var draftNote by rememberSaveable(store.id) { mutableStateOf(note) }
    var showDiscardNoteDialog by remember { mutableStateOf(false) }
    var showExternalMapSettingsDialog by remember { mutableStateOf(false) }
    var pendingNavigationAction by remember { mutableStateOf<PendingDetailNavigationAction?>(null) }
    val hasUnsavedNoteChanges = isEditingNote && draftNote.trim() != note.trim()
    val currentHasUnsavedNoteChanges by rememberUpdatedState(hasUnsavedNoteChanges)

    val sheetState = rememberModalBottomSheetState(
        skipPartiallyExpanded = true,
        confirmValueChange = { targetValue ->
            if (targetValue == SheetValue.Hidden && currentHasUnsavedNoteChanges) {
                pendingNavigationAction = PendingDetailNavigationAction.DISMISS
                showDiscardNoteDialog = true
                false
            } else {
                true
            }
        },
    )

    val showSheetSnackbar: (String, (() -> Unit)?) -> Unit = { message, onUndo ->
        coroutineScope.launch {
            snackbarHostState.currentSnackbarData?.dismiss()
            val result = snackbarHostState.showSnackbar(
                message = message,
                actionLabel = if (onUndo != null) "실행 취소" else null,
                duration = SnackbarDuration.Short,
            )
            if (result == SnackbarResult.ActionPerformed) {
                onUndo?.invoke()
            }
        }
    }

    val executeNavigationAction: (PendingDetailNavigationAction?) -> Unit = { action ->
        when (action) {
            PendingDetailNavigationAction.OPEN_MAP_SETTINGS -> onOpenMapSettings?.invoke()
            PendingDetailNavigationAction.OPEN_SAME_BUILDING -> onOpenSameBuildingStores?.invoke()
            PendingDetailNavigationAction.SHOW_ON_MAP -> onShowOnMap?.invoke()
            PendingDetailNavigationAction.DISMISS, null -> onDismiss()
        }
    }

    val requestNavigationAction: (PendingDetailNavigationAction) -> Unit = { action ->
        if (hasUnsavedNoteChanges) {
            pendingNavigationAction = action
            showDiscardNoteDialog = true
        } else {
            executeNavigationAction(action)
        }
    }

    LaunchedEffect(note, isEditingNote) {
        if (!isEditingNote) {
            draftNote = note
        }
    }

    LaunchedEffect(isEditingNote) {
        if (isEditingNote) {
            try {
                sheetState.expand()
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
            }
            runCatching { noteFocusRequester.requestFocus() }
            keyboardController?.show()
            scrollState.animateScrollTo(scrollState.maxValue)
        } else {
            keyboardController?.hide()
        }
    }

    LaunchedEffect(isEditingNote, scrollState.maxValue) {
        if (isEditingNote && scrollState.maxValue > 0) {
            scrollState.animateScrollTo(scrollState.maxValue)
        }
    }

    ModalBottomSheet(
        onDismissRequest = { requestNavigationAction(PendingDetailNavigationAction.DISMISS) },
        sheetState = sheetState,
    ) {
        BackHandler(enabled = hasUnsavedNoteChanges) {
            requestNavigationAction(PendingDetailNavigationAction.DISMISS)
        }

        Box(modifier = Modifier.fillMaxWidth()) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .verticalScroll(scrollState)
                    .padding(horizontal = 20.dp)
                    .navigationBarsPadding()
                    .imePadding()
                    .padding(bottom = 24.dp),
            ) {
            // 상단 배지 + 상호명 + 즐겨찾기
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.Top,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    FlowRow(
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                        verticalArrangement = Arrangement.spacedBy(4.dp),
                    ) {
                        CategoryBadge(category = store.category)
                        if (store.rawCategory.isNotBlank() &&
                            store.rawCategory != store.category.displayName
                        ) {
                            Surface(
                                shape = RoundedCornerShape(6.dp),
                                color = MaterialTheme.colorScheme.surfaceVariant,
                            ) {
                                Text(
                                    text = store.rawCategory,
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp),
                                )
                            }
                        }
                        if (!store.hasLocation) {
                            Surface(
                                shape = RoundedCornerShape(6.dp),
                                color = MaterialTheme.colorScheme.errorContainer,
                            ) {
                                Row(
                                    modifier = Modifier.padding(horizontal = 6.dp, vertical = 3.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    Icon(
                                        imageVector = Icons.Outlined.LocationOff,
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
                        }
                    }

                    Spacer(modifier = Modifier.height(8.dp))

                    Text(
                        text = store.name,
                        style = MaterialTheme.typography.titleLarge,
                    )

                    Spacer(modifier = Modifier.height(2.dp))
                    if (distanceLabel != null) {
                        Text(
                            text = "현재 위치에서 $distanceLabel · ${store.sigungu}",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.primary,
                            fontWeight = FontWeight.Medium,
                        )
                    } else {
                        Text(
                            text = store.sigungu,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }

                Row(verticalAlignment = Alignment.CenterVertically) {
                    IconButton(
                        onClick = {
                            haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                            ExternalMapIntents.shareStore(context, store)
                        },
                    ) {
                        Icon(
                            imageVector = Icons.Outlined.Share,
                            contentDescription = "사용처 공유",
                            tint = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    IconButton(
                        onClick = {
                            haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                            val wasBookmarked = store.isBookmarked
                            onToggleBookmark(store.id)
                            if (wasBookmarked) {
                                showSheetSnackbar("'${store.name}' 즐겨찾기를 해제했습니다.") {
                                    onToggleBookmark(store.id)
                                }
                            }
                        },
                    ) {
                        Icon(
                            imageVector = if (store.isBookmarked) {
                                Icons.Filled.Bookmark
                            } else {
                                Icons.Outlined.BookmarkBorder
                            },
                            contentDescription = if (store.isBookmarked) "즐겨찾기 해제" else "즐겨찾기 추가",
                            tint = if (store.isBookmarked) {
                                MaterialTheme.colorScheme.primary
                            } else {
                                MaterialTheme.colorScheme.onSurfaceVariant
                            },
                        )
                    }
                }
            }

            Spacer(modifier = Modifier.height(14.dp))
            HorizontalDivider()
            Spacer(modifier = Modifier.height(14.dp))

            // 정규화 주소 + 복사 버튼
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(
                    imageVector = Icons.Outlined.LocationOn,
                    contentDescription = null,
                    modifier = Modifier.size(18.dp),
                    tint = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(modifier = Modifier.width(8.dp))
                Text(
                    text = store.address.ifBlank { "주소 정보 없음" },
                    style = MaterialTheme.typography.bodyMedium,
                    modifier = Modifier.weight(1f),
                )
                if (store.address.isNotBlank()) {
                    IconButton(
                        onClick = {
                            haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                            ExternalMapIntents.copyAddress(
                                context = context,
                                address = store.address,
                                onCopiedFeedback = { msg ->
                                    showSheetSnackbar(msg, null)
                                    onFeedbackMessage?.invoke(msg)
                                },
                            )
                        },
                    ) {
                        Icon(
                            imageVector = Icons.Outlined.ContentCopy,
                            contentDescription = "주소 복사",
                            modifier = Modifier.size(18.dp),
                        )
                    }
                }
            }

            // 전화번호가 있는 경우에만 전화 버튼 표시
            if (!store.phone.isNullOrBlank()) {
                Spacer(modifier = Modifier.height(8.dp))
                OutlinedButton(
                    onClick = {
                        haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                        ExternalMapIntents.dialPhone(context, store.phone)
                    },
                    modifier = Modifier
                        .fillMaxWidth()
                        .defaultMinSize(minHeight = 48.dp),
                ) {
                    Icon(Icons.Outlined.Phone, contentDescription = null, modifier = Modifier.size(18.dp))
                    Spacer(modifier = Modifier.width(6.dp))
                    Text("전화 걸기 (${store.phone})")
                }
            }

            // 좌표 보유 시 길찾기 액션 (이동수단 선택 + 선호 지도 앱)
            if (store.hasLocation) {
                Spacer(modifier = Modifier.height(14.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = "길찾기",
                        style = MaterialTheme.typography.titleSmall,
                    )
                    if (onSelectExternalMapPreference != null || onOpenMapSettings != null) {
                        TextButton(
                            onClick = {
                                if (onSelectExternalMapPreference != null) {
                                    showExternalMapSettingsDialog = true
                                } else {
                                    requestNavigationAction(PendingDetailNavigationAction.OPEN_MAP_SETTINGS)
                                }
                            },
                            contentPadding = PaddingValues(horizontal = 10.dp, vertical = 8.dp),
                            modifier = Modifier.defaultMinSize(minHeight = 48.dp),
                        ) {
                            Icon(
                                imageVector = Icons.Outlined.Tune,
                                contentDescription = null,
                                modifier = Modifier.size(15.dp),
                            )
                            Spacer(modifier = Modifier.width(4.dp))
                            Text(
                                text = "지도 설정 (${externalMapPreference.shortLabel})",
                                style = MaterialTheme.typography.labelMedium,
                            )
                        }
                    }
                }

                // 이동수단 3단 선택 (자동차 / 대중교통 / 도보)
                SingleChoiceSegmentedButtonRow(
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    val modes = TravelMode.entries
                    modes.forEachIndexed { index, mode ->
                        val icon = when (mode) {
                            TravelMode.CAR -> Icons.Outlined.DirectionsCar
                            TravelMode.PUBLIC_TRANSIT -> Icons.Outlined.DirectionsTransit
                            TravelMode.WALK -> Icons.AutoMirrored.Outlined.DirectionsWalk
                        }
                        SegmentedButton(
                            selected = mode == travelMode,
                            onClick = {
                                haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                                onSelectTravelMode(mode)
                            },
                            shape = SegmentedButtonDefaults.itemShape(
                                index = index,
                                count = modes.size,
                            ),
                            icon = {
                                Icon(
                                    imageVector = icon,
                                    contentDescription = null,
                                    modifier = Modifier.size(16.dp),
                                )
                            },
                        ) {
                            Text(
                                text = mode.label,
                                style = MaterialTheme.typography.labelMedium,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                        }
                    }
                }

                Spacer(modifier = Modifier.height(10.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    if (externalMapPreference.showNaver) {
                        Button(
                            onClick = {
                                ExternalMapIntents.openNaverDirections(context, store, travelMode)
                            },
                            modifier = Modifier
                                .weight(1f)
                                .defaultMinSize(minHeight = 48.dp),
                        ) {
                            Icon(Icons.Outlined.Directions, contentDescription = null, modifier = Modifier.size(18.dp))
                            Spacer(modifier = Modifier.width(6.dp))
                            Text(
                                text = if (externalMapPreference == ExternalMapPreference.NAVER) {
                                    "네이버지도 길찾기"
                                } else {
                                    "네이버지도"
                                },
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                        }
                    }
                    if (externalMapPreference.showKakao) {
                        if (externalMapPreference == ExternalMapPreference.KAKAO) {
                            Button(
                                onClick = {
                                    ExternalMapIntents.openKakaoDirections(context, store, travelMode)
                                },
                                modifier = Modifier
                                    .weight(1f)
                                    .defaultMinSize(minHeight = 48.dp),
                            ) {
                                Icon(Icons.Outlined.Directions, contentDescription = null, modifier = Modifier.size(18.dp))
                                Spacer(modifier = Modifier.width(6.dp))
                                Text("카카오맵 길찾기", maxLines = 1, overflow = TextOverflow.Ellipsis)
                            }
                        } else {
                            FilledTonalButton(
                                onClick = {
                                    ExternalMapIntents.openKakaoDirections(context, store, travelMode)
                                },
                                modifier = Modifier
                                    .weight(1f)
                                    .defaultMinSize(minHeight = 48.dp),
                            ) {
                                Icon(Icons.Outlined.Directions, contentDescription = null, modifier = Modifier.size(18.dp))
                                Spacer(modifier = Modifier.width(6.dp))
                                Text("카카오맵", maxLines = 1, overflow = TextOverflow.Ellipsis)
                            }
                        }
                    }
                }
            }

            // 플레이스 검색 바로가기 (전화번호·영업시간·리뷰 확인)
            Spacer(modifier = Modifier.height(14.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    text = "매장 정보 더보기 (영업시간·리뷰)",
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.weight(1f),
                )
                if (!store.hasLocation && (onSelectExternalMapPreference != null || onOpenMapSettings != null)) {
                    TextButton(
                        onClick = {
                            if (onSelectExternalMapPreference != null) {
                                showExternalMapSettingsDialog = true
                            } else {
                                requestNavigationAction(PendingDetailNavigationAction.OPEN_MAP_SETTINGS)
                            }
                        },
                        contentPadding = PaddingValues(horizontal = 10.dp, vertical = 8.dp),
                        modifier = Modifier.defaultMinSize(minHeight = 48.dp),
                    ) {
                        Icon(
                            imageVector = Icons.Outlined.Tune,
                            contentDescription = null,
                            modifier = Modifier.size(15.dp),
                        )
                        Spacer(modifier = Modifier.width(4.dp))
                        Text("지도 설정", style = MaterialTheme.typography.labelMedium)
                    }
                }
            }
            Spacer(modifier = Modifier.height(6.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                if (externalMapPreference.showNaver) {
                    OutlinedButton(
                        onClick = { ExternalMapIntents.openNaverPlaceSearch(context, store) },
                        modifier = Modifier
                            .weight(1f)
                            .defaultMinSize(minHeight = 48.dp),
                    ) {
                        Icon(Icons.Outlined.TravelExplore, contentDescription = null, modifier = Modifier.size(17.dp))
                        Spacer(modifier = Modifier.width(5.dp))
                        Text("네이버 검색", maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                }
                if (externalMapPreference.showKakao) {
                    OutlinedButton(
                        onClick = { ExternalMapIntents.openKakaoPlaceSearch(context, store) },
                        modifier = Modifier
                            .weight(1f)
                            .defaultMinSize(minHeight = 48.dp),
                    ) {
                        Icon(Icons.Outlined.TravelExplore, contentDescription = null, modifier = Modifier.size(17.dp))
                        Spacer(modifier = Modifier.width(5.dp))
                        Text("카카오 검색", maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                }
            }

            // 검색·목록에서 상세 시트를 연 경우 지도로 바로 이동하는 보조 버튼
            if (store.hasLocation && onShowOnMap != null) {
                Spacer(modifier = Modifier.height(10.dp))
                OutlinedButton(
                    onClick = { requestNavigationAction(PendingDetailNavigationAction.SHOW_ON_MAP) },
                    modifier = Modifier
                        .fillMaxWidth()
                        .defaultMinSize(minHeight = 48.dp),
                ) {
                    Icon(
                        imageVector = Icons.Outlined.LocationOn,
                        contentDescription = null,
                        modifier = Modifier.size(18.dp),
                    )
                    Spacer(modifier = Modifier.width(6.dp))
                    Text("지도에서 위치 보기")
                }
            }

            // 같은 건물(동일 좌표)에 다른 사용처가 함께 있는 경우 바로가기 버튼
            if (sameBuildingStores.size > 1 && onOpenSameBuildingStores != null) {
                Spacer(modifier = Modifier.height(12.dp))
                FilledTonalButton(
                    onClick = { requestNavigationAction(PendingDetailNavigationAction.OPEN_SAME_BUILDING) },
                    modifier = Modifier
                        .fillMaxWidth()
                        .defaultMinSize(minHeight = 48.dp),
                ) {
                    Icon(
                        imageVector = Icons.Outlined.Apartment,
                        contentDescription = null,
                        modifier = Modifier.size(18.dp),
                    )
                    Spacer(modifier = Modifier.width(6.dp))
                    Text("같은 건물 다른 사용처 ${sameBuildingStores.size - 1}곳 보기")
                }
            }

            // 사용처별 로컬 개인 메모 섹션
            if (onSaveNote != null) {
                Spacer(modifier = Modifier.height(14.dp))
                Surface(
                    shape = RoundedCornerShape(12.dp),
                    color = MaterialTheme.colorScheme.surfaceContainer,
                    border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 12.dp, vertical = 10.dp),
                    ) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Icon(
                                    imageVector = Icons.Outlined.EditNote,
                                    contentDescription = null,
                                    tint = MaterialTheme.colorScheme.primary,
                                    modifier = Modifier.size(18.dp),
                                )
                                Spacer(modifier = Modifier.width(5.dp))
                                Text(
                                    text = "내 메모 (이 기기에만 저장)",
                                    style = MaterialTheme.typography.labelMedium,
                                    fontWeight = FontWeight.SemiBold,
                                )
                            }
                            if (!isEditingNote) {
                                TextButton(
                                    onClick = {
                                        draftNote = note
                                        isEditingNote = true
                                    },
                                    contentPadding = PaddingValues(horizontal = 10.dp, vertical = 8.dp),
                                    modifier = Modifier.defaultMinSize(minHeight = 48.dp),
                                ) {
                                    Text(
                                        text = if (note.isBlank()) "메모 추가" else "수정",
                                        style = MaterialTheme.typography.labelMedium,
                                    )
                                }
                            }
                        }

                        if (isEditingNote) {
                            Spacer(modifier = Modifier.height(6.dp))
                            OutlinedTextField(
                                value = draftNote,
                                onValueChange = { if (it.length <= 120) draftNote = it },
                                placeholder = { Text("예: 둘째 피아노 학원 · 매월 5일 결제") },
                                supportingText = {
                                    Text(
                                        text = "${draftNote.length} / 120",
                                        modifier = Modifier.fillMaxWidth(),
                                        textAlign = androidx.compose.ui.text.style.TextAlign.End,
                                    )
                                },
                                singleLine = false,
                                maxLines = 3,
                                shape = RoundedCornerShape(10.dp),
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .focusRequester(noteFocusRequester),
                            )
                            Spacer(modifier = Modifier.height(6.dp))
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.End,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                if (note.isNotBlank()) {
                                    TextButton(
                                        onClick = {
                                            val previous = note
                                            onSaveNote("")
                                            showSheetSnackbar("메모를 삭제했습니다.") {
                                                onSaveNote(previous)
                                            }
                                            onDeleteNoteWithUndo?.invoke(previous)
                                            draftNote = ""
                                            isEditingNote = false
                                        },
                                    ) {
                                        Text("삭제", color = MaterialTheme.colorScheme.error)
                                    }
                                }
                                TextButton(
                                    onClick = {
                                        draftNote = note
                                        isEditingNote = false
                                    },
                                ) {
                                    Text("취소")
                                }
                                Spacer(modifier = Modifier.width(4.dp))
                                Button(
                                    onClick = {
                                        haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                                        onSaveNote(draftNote)
                                        isEditingNote = false
                                        keyboardController?.hide()
                                        showSheetSnackbar("메모를 저장했습니다.", null)
                                    },
                                    contentPadding = PaddingValues(horizontal = 16.dp, vertical = 10.dp),
                                ) {
                                    Text("저장")
                                }
                            }
                        } else {
                            Text(
                                text = note.ifBlank { "방문 메모나 결제 일정을 기록해 둘 수 있어요." },
                                style = MaterialTheme.typography.bodySmall,
                                color = if (note.isBlank()) {
                                    MaterialTheme.colorScheme.onSurfaceVariant
                                } else {
                                    MaterialTheme.colorScheme.onSurface
                                },
                            )
                        }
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

    if (showExternalMapSettingsDialog && onSelectExternalMapPreference != null) {
        BasicAlertDialog(
            onDismissRequest = { showExternalMapSettingsDialog = false },
        ) {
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
                        text = "사용처 지도 연결 설정",
                        style = MaterialTheme.typography.headlineSmall,
                        color = AlertDialogDefaults.titleContentColor,
                    )
                    Spacer(modifier = Modifier.height(14.dp))
                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(
                            text = "길찾기·매장 검색에 표시할 지도 앱을 선택하세요.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        ExternalMapPreference.entries.forEach { option ->
                            val isSelected = option == externalMapPreference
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
                                    .clickable {
                                        haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                                        onSelectExternalMapPreference(option)
                                        showExternalMapSettingsDialog = false
                                        showSheetSnackbar("지도 앱 설정을 '${option.label}'(으)로 변경했습니다.", null)
                                    },
                            ) {
                                Row(
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .padding(horizontal = 10.dp, vertical = 10.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    RadioButton(
                                        selected = isSelected,
                                        onClick = null,
                                    )
                                    Spacer(modifier = Modifier.width(6.dp))
                                    Column(modifier = Modifier.weight(1f)) {
                                        Text(
                                            text = option.label,
                                            style = MaterialTheme.typography.titleSmall,
                                            color = if (isSelected) {
                                                MaterialTheme.colorScheme.onPrimaryContainer
                                            } else {
                                                MaterialTheme.colorScheme.onSurface
                                            },
                                        )
                                        Spacer(modifier = Modifier.height(2.dp))
                                        Text(
                                            text = option.description,
                                            style = MaterialTheme.typography.bodySmall,
                                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                                        )
                                    }
                                }
                            }
                        }
                    }
                    Spacer(modifier = Modifier.height(8.dp))
                    CompositionLocalProvider(LocalMinimumInteractiveComponentSize provides Dp.Unspecified) {
                        Box(
                            modifier = Modifier.fillMaxWidth(),
                            contentAlignment = Alignment.CenterEnd,
                        ) {
                            TextButton(
                                onClick = { showExternalMapSettingsDialog = false },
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

    if (showDiscardNoteDialog) {
        val actionToRun = pendingNavigationAction
        val isClosing = actionToRun == null || actionToRun == PendingDetailNavigationAction.DISMISS
        AlertDialog(
            onDismissRequest = {
                showDiscardNoteDialog = false
                pendingNavigationAction = null
                coroutineScope.launch {
                    try {
                        sheetState.show()
                    } catch (e: CancellationException) {
                        throw e
                    } catch (_: Exception) {
                    }
                }
            },
            title = { Text("작성 중인 메모가 있습니다") },
            text = {
                Text(
                    if (isClosing) {
                        "변경한 내용을 저장하지 않고 상세 화면을 닫을까요?"
                    } else {
                        "변경한 내용을 저장하지 않고 다른 화면으로 이동할까요?"
                    },
                )
            },
            confirmButton = {
                Button(
                    onClick = {
                        showDiscardNoteDialog = false
                        pendingNavigationAction = null
                        onSaveNote?.invoke(draftNote)
                        isEditingNote = false
                        executeNavigationAction(actionToRun)
                    },
                ) {
                    Text(if (isClosing) "저장 후 닫기" else "저장 후 이동")
                }
            },
            dismissButton = {
                Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    TextButton(
                        onClick = {
                            showDiscardNoteDialog = false
                            pendingNavigationAction = null
                            draftNote = note
                            isEditingNote = false
                            executeNavigationAction(actionToRun)
                        },
                    ) {
                        Text("버리기", color = MaterialTheme.colorScheme.error)
                    }
                    TextButton(
                        onClick = {
                            showDiscardNoteDialog = false
                            pendingNavigationAction = null
                            coroutineScope.launch {
                                try {
                                    sheetState.show()
                                } catch (e: CancellationException) {
                                    throw e
                                } catch (_: Exception) {
                                }
                            }
                        },
                    ) {
                        Text("계속 작성")
                    }
                }
            },
        )
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun BuildingStoresSheet(
    stores: List<Store>,
    storeNotes: Map<String, String> = emptyMap(),
    onDismiss: () -> Unit,
    onStoreClick: (Store) -> Unit,
    onToggleBookmark: (String) -> Unit,
    onQuickDirections: ((Store) -> Unit)? = null,
) {
    val maxListHeight = (LocalConfiguration.current.screenHeightDp * 0.55f).dp.coerceIn(240.dp, 460.dp)
    val coroutineScope = rememberCoroutineScope()
    val snackbarHostState = remember { SnackbarHostState() }
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = sheetState,
    ) {
        Box(modifier = Modifier.fillMaxWidth()) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .navigationBarsPadding()
                    .padding(bottom = 20.dp),
            ) {
                Column(modifier = Modifier.padding(horizontal = 20.dp)) {
                    Text(
                        text = "같은 위치 사용처 ${stores.size}곳",
                        style = MaterialTheme.typography.titleMedium,
                    )
                    val baseAddress = stores.firstOrNull()?.address.orEmpty()
                    if (baseAddress.isNotBlank()) {
                        Spacer(modifier = Modifier.height(2.dp))
                        Text(
                            text = baseAddress,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                }
                Spacer(modifier = Modifier.height(12.dp))
                HorizontalDivider()

                LazyColumn(
                    modifier = Modifier
                        .fillMaxWidth()
                        .heightIn(max = maxListHeight),
                ) {
                    items(stores, key = { it.id }) { store ->
                        StoreRowItem(
                            store = store,
                            note = storeNotes[store.id],
                            showRawCategory = true,
                            horizontalPadding = 20.dp,
                            onClick = { onStoreClick(store) },
                            onToggleBookmark = {
                                val wasBookmarked = store.isBookmarked
                                onToggleBookmark(store.id)
                                if (wasBookmarked) {
                                    coroutineScope.launch {
                                        snackbarHostState.currentSnackbarData?.dismiss()
                                        val result = snackbarHostState.showSnackbar(
                                            message = "'${store.name}' 즐겨찾기를 해제했습니다.",
                                            actionLabel = "실행 취소",
                                            duration = SnackbarDuration.Short,
                                        )
                                        if (result == SnackbarResult.ActionPerformed) {
                                            onToggleBookmark(store.id)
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
fun CategoryBadge(category: StoreCategory, modifier: Modifier = Modifier) {
    val isDark = LocalIsDarkTheme.current
    val tintColor = Color(if (isDark) category.darkColorArgb else category.colorArgb)
    val bgAlpha = if (isDark) 0.22f else 0.14f
    val shape = RoundedCornerShape(6.dp)
    Box(
        modifier = modifier
            .clip(shape)
            .background(tintColor.copy(alpha = bgAlpha))
            .then(
                if (isDark) {
                    Modifier.border(
                        border = BorderStroke(0.75.dp, tintColor.copy(alpha = 0.45f)),
                        shape = shape,
                    )
                } else {
                    Modifier
                },
            )
            .padding(horizontal = 8.dp, vertical = 3.dp),
    ) {
        Text(
            text = category.displayName,
            style = MaterialTheme.typography.labelSmall,
            color = tintColor,
            fontWeight = FontWeight.SemiBold,
        )
    }
}
