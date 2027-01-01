package com.darkkaiser.jeonnamedumap.ui.guide

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.OpenInNew
import androidx.compose.material.icons.outlined.CheckCircle
import androidx.compose.material.icons.outlined.ErrorOutline
import androidx.compose.material.icons.outlined.EventAvailable
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material.icons.outlined.Phone
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material.icons.outlined.WarningAmber
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.LocalMinimumInteractiveComponentSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.darkkaiser.jeonnamedumap.data.sync.SyncMetadata
import androidx.compose.runtime.getValue
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.darkkaiser.jeonnamedumap.data.sync.SyncProgress
import kotlinx.coroutines.flow.StateFlow
import com.darkkaiser.jeonnamedumap.domain.model.DatasetStats
import com.darkkaiser.jeonnamedumap.domain.model.StoreCategory
import com.darkkaiser.jeonnamedumap.domain.util.AllowanceDeadlineCalculator
import com.darkkaiser.jeonnamedumap.ui.detail.CategoryBadge
import com.darkkaiser.jeonnamedumap.ui.detail.ExternalMapIntents
import com.darkkaiser.jeonnamedumap.ui.detail.icon
import com.darkkaiser.jeonnamedumap.ui.theme.LocalIsDarkTheme
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun AllowanceGuideSheet(
    datasetStats: DatasetStats,
    syncMetadata: SyncMetadata,
    isSyncing: Boolean,
    syncProgressFlow: StateFlow<SyncProgress>,
    syncStatusMessage: String?,
    isSyncStatusError: Boolean,
    syncFeedbackEventId: Long,
    onRequestSync: () -> Unit,
    onSelectCategory: ((StoreCategory) -> Unit)? = null,
    onDismiss: () -> Unit,
) {
    val context = LocalContext.current
    val syncProgress by syncProgressFlow.collectAsStateWithLifecycle()
    val deadlineInfo = AllowanceDeadlineCalculator.calculate()
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = sheetState,
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 20.dp)
                .navigationBarsPadding()
                .padding(bottom = 24.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(
                    imageVector = Icons.Outlined.Info,
                    contentDescription = null,
                    tint = MaterialTheme.colorScheme.primary,
                )
                Spacer(modifier = Modifier.width(8.dp))
                Text(
                    text = "전남학생교육수당 이용 안내",
                    style = MaterialTheme.typography.titleLarge,
                )
            }
            Spacer(modifier = Modifier.height(6.dp))
            Text(
                text = "전남 꿈 실현 공생카드 사용처를 지도와 목록으로 쉽게 조회할 수 있는 비공식 안내 앱입니다.",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )

            Spacer(modifier = Modifier.height(14.dp))

            // 연간 수당 포인트 사용 마감 D-Day 카드 (매년 12월 15일 기준)
            val deadlineBg = if (deadlineInfo.isUrgent) {
                MaterialTheme.colorScheme.errorContainer.copy(alpha = 0.65f)
            } else {
                MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.65f)
            }
            val deadlineFg = if (deadlineInfo.isUrgent) {
                MaterialTheme.colorScheme.onErrorContainer
            } else {
                MaterialTheme.colorScheme.onPrimaryContainer
            }
            val deadlineBadgeBg = if (deadlineInfo.isUrgent) {
                MaterialTheme.colorScheme.error
            } else {
                MaterialTheme.colorScheme.primary
            }
            val deadlineBadgeFg = if (deadlineInfo.isUrgent) {
                MaterialTheme.colorScheme.onError
            } else {
                MaterialTheme.colorScheme.onPrimary
            }
            Surface(
                shape = RoundedCornerShape(14.dp),
                color = deadlineBg,
                border = BorderStroke(1.dp, deadlineBadgeBg.copy(alpha = 0.35f)),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 14.dp, vertical = 12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Surface(
                        shape = RoundedCornerShape(8.dp),
                        color = deadlineBadgeBg,
                    ) {
                        Text(
                            text = deadlineInfo.badgeText,
                            style = MaterialTheme.typography.labelMedium,
                            color = deadlineBadgeFg,
                            fontWeight = FontWeight.Bold,
                            modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp),
                        )
                    }
                    Spacer(modifier = Modifier.width(10.dp))
                    Column(modifier = Modifier.weight(1f)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Icon(
                                imageVector = Icons.Outlined.EventAvailable,
                                contentDescription = null,
                                tint = deadlineFg,
                                modifier = Modifier.size(15.dp),
                            )
                            Spacer(modifier = Modifier.width(4.dp))
                            Text(
                                text = deadlineInfo.title,
                                style = MaterialTheme.typography.titleSmall,
                                color = deadlineFg,
                            )
                        }
                        Spacer(modifier = Modifier.height(2.dp))
                        Text(
                            text = deadlineInfo.description,
                            style = MaterialTheme.typography.bodySmall,
                            color = deadlineFg.copy(alpha = 0.88f),
                        )
                    }
                }
            }

            Spacer(modifier = Modifier.height(12.dp))

            // 결제 주의사항 카드
            Card(
                colors = CardDefaults.cardColors(
                    containerColor = MaterialTheme.colorScheme.errorContainer.copy(alpha = 0.45f),
                ),
            ) {
                Column(modifier = Modifier.padding(14.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(
                            imageVector = Icons.Outlined.WarningAmber,
                            contentDescription = null,
                            tint = MaterialTheme.colorScheme.error,
                            modifier = Modifier.size(18.dp),
                        )
                        Spacer(modifier = Modifier.width(6.dp))
                        Text(
                            text = "결제 전 꼭 확인하세요",
                            style = MaterialTheme.typography.titleSmall,
                            color = MaterialTheme.colorScheme.error,
                        )
                    }
                    Spacer(modifier = Modifier.height(6.dp))
                    Text(
                        text = "• 지정 사용처가 아닌 일반 식당·마트·입시 교과 학원 등에서 결제하면 수당 포인트가 아닌 보호자 연결 계좌에서 출금됩니다.\n" +
                            "• 매월 지급되는 포인트는 당해 연도 12월 15일까지 사용해야 하며, 미사용 잔액은 자동 소멸됩니다.\n" +
                            "• 실제 결제 가능 여부는 가맹점 사정에 따라 변경될 수 있으니 교육청 안내 목록도 함께 참고하세요.",
                        style = MaterialTheme.typography.bodySmall,
                    )
                }
            }

            Spacer(modifier = Modifier.height(16.dp))
            Text(
                text = "12개 사용 가능 업종",
                style = MaterialTheme.typography.titleSmall,
            )
            if (onSelectCategory != null) {
                Spacer(modifier = Modifier.height(2.dp))
                Text(
                    text = "업종을 누르면 지도에서 바로 찾습니다.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            Spacer(modifier = Modifier.height(10.dp))
            val isDark = LocalIsDarkTheme.current
            CompositionLocalProvider(LocalMinimumInteractiveComponentSize provides Dp.Unspecified) {
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(if (onSelectCategory != null) 8.dp else 6.dp),
                    verticalArrangement = Arrangement.spacedBy(if (onSelectCategory != null) 8.dp else 6.dp),
                ) {
                    StoreCategory.officialCategories.forEach { category ->
                        if (onSelectCategory != null) {
                            val categoryColor = Color(if (isDark) category.darkColorArgb else category.colorArgb)
                            AssistChip(
                                onClick = { onSelectCategory(category) },
                                label = {
                                    Text(
                                        text = category.displayName,
                                        style = MaterialTheme.typography.labelMedium,
                                    )
                                },
                                leadingIcon = {
                                    Icon(
                                        imageVector = category.icon,
                                        contentDescription = null,
                                        tint = categoryColor,
                                        modifier = Modifier.size(16.dp),
                                    )
                                },
                            )
                        } else {
                            CategoryBadge(category = category)
                        }
                    }
                }
            }

            Spacer(modifier = Modifier.height(16.dp))

            // 데이터 출처 및 비공식 앱 고지 카드
            Surface(
                shape = RoundedCornerShape(12.dp),
                color = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.55f),
                border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(14.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    Text(
                        text = "데이터 출처 및 비공식 앱 안내",
                        style = MaterialTheme.typography.titleSmall,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Text(
                        text = "• 본 앱은 전남광주통합특별시교육청을 비롯한 어떠한 정부·공공기관도 대표하지 않으며, 공식 제휴 관계가 없는 비공식 안내 앱입니다.\n" +
                            "• 모든 사용처 정보는 전남광주통합특별시교육청 공식 누리집 공개 목록을 바탕으로 제공합니다.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    Text(
                        text = ExternalMapIntents.OFFICIAL_JGE_URL,
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.primary,
                        textDecoration = TextDecoration.Underline,
                        modifier = Modifier
                            .clip(RoundedCornerShape(4.dp))
                            .clickable {
                                ExternalMapIntents.openWebUrl(
                                    context,
                                    ExternalMapIntents.OFFICIAL_JGE_URL,
                                )
                            }
                            .padding(vertical = 2.dp),
                    )
                    Text(
                        text = "※ 교육청 공식 누리집은 기관 보안 정책에 따라 국내(대한민국) 네트워크에서만 정상 접속될 수 있습니다.",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }

            Spacer(modifier = Modifier.height(12.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                OutlinedButton(
                    onClick = { ExternalMapIntents.openWebUrl(context, ExternalMapIntents.OFFICIAL_JGE_URL) },
                    contentPadding = PaddingValues(horizontal = 10.dp, vertical = 10.dp),
                    modifier = Modifier.weight(1f),
                ) {
                    Icon(Icons.AutoMirrored.Outlined.OpenInNew, contentDescription = null, modifier = Modifier.size(16.dp))
                    Spacer(modifier = Modifier.width(5.dp))
                    Text("공식 출처 보기", maxLines = 2, overflow = TextOverflow.Ellipsis)
                }
                OutlinedButton(
                    onClick = { ExternalMapIntents.dialPhone(context, "061-260-0266") },
                    contentPadding = PaddingValues(horizontal = 10.dp, vertical = 10.dp),
                    modifier = Modifier.weight(1f),
                ) {
                    Icon(Icons.Outlined.Phone, contentDescription = null, modifier = Modifier.size(16.dp))
                    Spacer(modifier = Modifier.width(5.dp))
                    Text("콜센터 문의", maxLines = 2, overflow = TextOverflow.Ellipsis)
                }
            }

            Spacer(modifier = Modifier.height(16.dp))
            HorizontalDivider()
            Spacer(modifier = Modifier.height(14.dp))

            // 데이터 동기화 현황
            Text(
                text = "데이터 동기화 현황",
                style = MaterialTheme.typography.titleSmall,
            )
            Spacer(modifier = Modifier.height(6.dp))
            val syncedTimeText = if (syncMetadata.lastSyncedAtMillis > 0L) {
                SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.KOREA)
                    .format(Date(syncMetadata.lastSyncedAtMillis))
            } else {
                "기록 없음"
            }
            Text(
                text = "총 ${datasetStats.totalCount}곳 (지도 표시 ${datasetStats.geocodedCount}곳 · 위치 미확인 ${datasetStats.ungeocodedCount}곳)\n" +
                    "버전: ${syncMetadata.version.ifBlank { "내장 시드" }} (${syncMetadata.dataSource})\n" +
                    "마지막 확인: $syncedTimeText",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )

            if (isSyncing) {
                Spacer(modifier = Modifier.height(10.dp))
                Text(
                    text = syncProgress.message,
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.primary,
                )
                Spacer(modifier = Modifier.height(6.dp))
                if (syncProgress.isIndeterminate) {
                    LinearProgressIndicator(
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(6.dp)
                            .clip(RoundedCornerShape(999.dp)),
                        strokeCap = StrokeCap.Round,
                    )
                } else {
                    LinearProgressIndicator(
                        progress = { syncProgress.progress.coerceIn(0f, 1f) },
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(6.dp)
                            .clip(RoundedCornerShape(999.dp)),
                        strokeCap = StrokeCap.Round,
                    )
                }
            } else if (!syncStatusMessage.isNullOrBlank()) {
                Spacer(modifier = Modifier.height(10.dp))
                val containerColor = if (isSyncStatusError) {
                    MaterialTheme.colorScheme.errorContainer.copy(alpha = 0.7f)
                } else {
                    MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.7f)
                }
                val contentColor = if (isSyncStatusError) {
                    MaterialTheme.colorScheme.onErrorContainer
                } else {
                    MaterialTheme.colorScheme.onPrimaryContainer
                }
                val borderColor = if (isSyncStatusError) {
                    MaterialTheme.colorScheme.error.copy(alpha = 0.5f)
                } else {
                    MaterialTheme.colorScheme.primary.copy(alpha = 0.45f)
                }
                Surface(
                    shape = RoundedCornerShape(12.dp),
                    color = containerColor,
                    border = BorderStroke(1.dp, borderColor),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Row(
                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Icon(
                            imageVector = if (isSyncStatusError) {
                                Icons.Outlined.ErrorOutline
                            } else {
                                Icons.Outlined.CheckCircle
                            },
                            contentDescription = null,
                            tint = contentColor,
                            modifier = Modifier.size(18.dp),
                        )
                        Spacer(modifier = Modifier.width(8.dp))
                        Text(
                            text = syncStatusMessage,
                            style = MaterialTheme.typography.bodySmall,
                            color = contentColor,
                            fontWeight = FontWeight.SemiBold,
                        )
                    }
                }
            }

            Spacer(modifier = Modifier.height(12.dp))
            Button(
                onClick = onRequestSync,
                enabled = !isSyncing,
                modifier = Modifier.fillMaxWidth(),
            ) {
                if (isSyncing) {
                    CircularProgressIndicator(
                        modifier = Modifier.size(16.dp),
                        strokeWidth = 2.dp,
                        color = MaterialTheme.colorScheme.onPrimary,
                    )
                    Spacer(modifier = Modifier.width(8.dp))
                    Text("최신 데이터 확인 중...")
                } else {
                    Icon(Icons.Outlined.Refresh, contentDescription = null, modifier = Modifier.size(18.dp))
                    Spacer(modifier = Modifier.width(6.dp))
                    Text("최신 사용처 데이터 동기화")
                }
            }
        }
    }
}
