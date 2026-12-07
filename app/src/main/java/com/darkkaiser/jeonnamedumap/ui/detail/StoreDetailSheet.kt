package com.darkkaiser.jeonnamedumap.ui.detail

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Bookmark
import androidx.compose.material.icons.outlined.BookmarkBorder
import androidx.compose.material.icons.outlined.ContentCopy
import androidx.compose.material.icons.outlined.Directions
import androidx.compose.material.icons.outlined.LocationOff
import androidx.compose.material.icons.outlined.LocationOn
import androidx.compose.material.icons.outlined.Phone
import androidx.compose.material.icons.outlined.Streetview
import androidx.compose.material.icons.outlined.Tune
import androidx.compose.material.icons.outlined.TravelExplore
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.darkkaiser.jeonnamedumap.domain.model.ExternalMapPreference
import com.darkkaiser.jeonnamedumap.domain.model.Store
import com.darkkaiser.jeonnamedumap.domain.model.StoreCategory
import com.darkkaiser.jeonnamedumap.domain.util.DistanceCalculator

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun StoreDetailSheet(
    store: Store,
    externalMapPreference: ExternalMapPreference = ExternalMapPreference.BOTH,
    onDismiss: () -> Unit,
    onToggleBookmark: (String) -> Unit,
    onOpenMapSettings: (() -> Unit)? = null,
) {
    val context = LocalContext.current
    val distanceLabel = DistanceCalculator.formatDistance(store.distanceMeters)

    ModalBottomSheet(onDismissRequest = onDismiss) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 20.dp)
                .padding(bottom = 28.dp),
        ) {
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

                    if (distanceLabel != null) {
                        Spacer(modifier = Modifier.height(2.dp))
                        Text(
                            text = "현재 위치에서 $distanceLabel · ${store.sigungu}",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.primary,
                            fontWeight = FontWeight.Medium,
                        )
                    } else {
                        Spacer(modifier = Modifier.height(2.dp))
                        Text(
                            text = store.sigungu,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }

                IconButton(onClick = { onToggleBookmark(store.id) }) {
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
                    IconButton(onClick = { ExternalMapIntents.copyAddress(context, store.address) }) {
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
                    onClick = { ExternalMapIntents.dialPhone(context, store.phone) },
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Icon(Icons.Outlined.Phone, contentDescription = null, modifier = Modifier.size(18.dp))
                    Spacer(modifier = Modifier.width(6.dp))
                    Text("전화 걸기 (${store.phone})")
                }
            }

            // 좌표 보유 시 길찾기 액션 (사용자 지도 설정에 따라 네이버/카카오 선택 노출)
            if (store.hasLocation) {
                Spacer(modifier = Modifier.height(14.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = "길찾기",
                        style = MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    if (onOpenMapSettings != null) {
                        TextButton(
                            onClick = onOpenMapSettings,
                            contentPadding = androidx.compose.foundation.layout.PaddingValues(
                                horizontal = 8.dp,
                                vertical = 0.dp,
                            ),
                            modifier = Modifier.height(28.dp),
                        ) {
                            Icon(
                                imageVector = Icons.Outlined.Tune,
                                contentDescription = null,
                                modifier = Modifier.size(14.dp),
                            )
                            Spacer(modifier = Modifier.width(4.dp))
                            Text(
                                text = "지도 설정 (${externalMapPreference.shortLabel})",
                                style = MaterialTheme.typography.labelSmall,
                            )
                        }
                    }
                }
                Spacer(modifier = Modifier.height(6.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    if (externalMapPreference.showNaver) {
                        Button(
                            onClick = { ExternalMapIntents.openNaverDirections(context, store) },
                            modifier = Modifier.weight(1f),
                        ) {
                            Icon(Icons.Outlined.Directions, contentDescription = null, modifier = Modifier.size(18.dp))
                            Spacer(modifier = Modifier.width(6.dp))
                            Text(
                                if (externalMapPreference == ExternalMapPreference.NAVER) {
                                    "네이버지도 길찾기"
                                } else {
                                    "네이버지도"
                                },
                            )
                        }
                    }
                    if (externalMapPreference.showKakao) {
                        if (externalMapPreference == ExternalMapPreference.KAKAO) {
                            Button(
                                onClick = { ExternalMapIntents.openKakaoDirections(context, store) },
                                modifier = Modifier.weight(1f),
                            ) {
                                Icon(Icons.Outlined.Directions, contentDescription = null, modifier = Modifier.size(18.dp))
                                Spacer(modifier = Modifier.width(6.dp))
                                Text("카카오맵 길찾기")
                            }
                        } else {
                            FilledTonalButton(
                                onClick = { ExternalMapIntents.openKakaoDirections(context, store) },
                                modifier = Modifier.weight(1f),
                            ) {
                                Icon(Icons.Outlined.Directions, contentDescription = null, modifier = Modifier.size(18.dp))
                                Spacer(modifier = Modifier.width(6.dp))
                                Text("카카오맵")
                            }
                        }
                    }
                }
                Spacer(modifier = Modifier.height(8.dp))
                OutlinedButton(
                    onClick = {
                        val lat = store.latitude ?: return@OutlinedButton
                        val lng = store.longitude ?: return@OutlinedButton
                        ExternalMapIntents.openKakaoRoadview(context, lat, lng)
                    },
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Icon(
                        imageVector = Icons.Outlined.Streetview,
                        contentDescription = null,
                        modifier = Modifier.size(18.dp),
                    )
                    Spacer(modifier = Modifier.width(6.dp))
                    Text("카카오 로드뷰 보기")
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
                    text = "매장 정보 더보기 (영업시간·전화번호·리뷰)",
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                if (!store.hasLocation && onOpenMapSettings != null) {
                    TextButton(
                        onClick = onOpenMapSettings,
                        contentPadding = androidx.compose.foundation.layout.PaddingValues(
                            horizontal = 8.dp,
                            vertical = 0.dp,
                        ),
                        modifier = Modifier.height(28.dp),
                    ) {
                        Icon(
                            imageVector = Icons.Outlined.Tune,
                            contentDescription = null,
                            modifier = Modifier.size(14.dp),
                        )
                        Spacer(modifier = Modifier.width(4.dp))
                        Text(
                            text = "지도 설정",
                            style = MaterialTheme.typography.labelSmall,
                        )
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
                        modifier = Modifier.weight(1f),
                    ) {
                        Icon(Icons.Outlined.TravelExplore, contentDescription = null, modifier = Modifier.size(17.dp))
                        Spacer(modifier = Modifier.width(5.dp))
                        Text("네이버 검색")
                    }
                }
                if (externalMapPreference.showKakao) {
                    OutlinedButton(
                        onClick = { ExternalMapIntents.openKakaoPlaceSearch(context, store) },
                        modifier = Modifier.weight(1f),
                    ) {
                        Icon(Icons.Outlined.TravelExplore, contentDescription = null, modifier = Modifier.size(17.dp))
                        Spacer(modifier = Modifier.width(5.dp))
                        Text("카카오 검색")
                    }
                }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun BuildingStoresSheet(
    stores: List<Store>,
    onDismiss: () -> Unit,
    onStoreClick: (Store) -> Unit,
    onToggleBookmark: (String) -> Unit,
) {
    ModalBottomSheet(onDismissRequest = onDismiss) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 20.dp)
                .padding(bottom = 24.dp),
        ) {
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
            Spacer(modifier = Modifier.height(12.dp))
            HorizontalDivider()

            LazyColumn(
                modifier = Modifier.fillMaxWidth(),
                verticalArrangement = Arrangement.spacedBy(2.dp),
            ) {
                items(stores, key = { it.id }) { store ->
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { onStoreClick(store) }
                            .padding(vertical = 12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(6.dp),
                            ) {
                                CategoryBadge(category = store.category)
                                Text(
                                    text = store.rawCategory,
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                            }
                            Spacer(modifier = Modifier.height(4.dp))
                            Text(
                                text = store.name,
                                style = MaterialTheme.typography.titleSmall,
                            )
                            Text(
                                text = store.address,
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                        }
                        IconButton(onClick = { onToggleBookmark(store.id) }) {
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
                    HorizontalDivider(color = MaterialTheme.colorScheme.surfaceVariant)
                }
            }
        }
    }
}

@Composable
fun CategoryBadge(category: StoreCategory, modifier: Modifier = Modifier) {
    val isDark = isSystemInDarkTheme()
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
