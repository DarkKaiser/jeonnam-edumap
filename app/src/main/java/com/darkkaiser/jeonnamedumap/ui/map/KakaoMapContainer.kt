package com.darkkaiser.jeonnamedumap.ui.map

import android.os.Handler
import android.os.Looper
import android.util.Log
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.BookmarkBorder
import androidx.compose.material.icons.outlined.Map
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableDoubleStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.darkkaiser.jeonnamedumap.BuildConfig
import com.darkkaiser.jeonnamedumap.domain.model.GeoBounds
import com.darkkaiser.jeonnamedumap.domain.model.JeonnamSigungu
import com.darkkaiser.jeonnamedumap.domain.model.LatLngPoint
import com.darkkaiser.jeonnamedumap.domain.model.MapDisplayMode
import com.darkkaiser.jeonnamedumap.domain.model.MapVisualStyle
import com.darkkaiser.jeonnamedumap.domain.model.SameLocationGroup
import com.darkkaiser.jeonnamedumap.domain.model.SigunguAggregate
import com.darkkaiser.jeonnamedumap.domain.model.Store
import com.darkkaiser.jeonnamedumap.domain.util.ClusterItem
import com.darkkaiser.jeonnamedumap.ui.main.CameraBoundsCommand
import com.darkkaiser.jeonnamedumap.ui.main.CameraMoveCommand
import com.darkkaiser.jeonnamedumap.ui.main.ZoomStepCommand
import com.kakao.vectormap.KakaoMap
import com.kakao.vectormap.KakaoMapReadyCallback
import com.kakao.vectormap.LatLng
import com.kakao.vectormap.MapGravity
import com.kakao.vectormap.MapLifeCycleCallback
import com.kakao.vectormap.MapType
import com.kakao.vectormap.MapView
import com.kakao.vectormap.MapViewInfo
import com.kakao.vectormap.camera.CameraAnimation
import com.kakao.vectormap.camera.CameraUpdateFactory
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow

@Composable
fun KakaoMapContainer(
    displayMode: MapDisplayMode,
    mapVisualStyle: MapVisualStyle,
    sigunguCounts: List<SigunguAggregate>,
    storesInBounds: List<Store>,
    coordinateGroups: List<SameLocationGroup>,
    clusterItems: List<ClusterItem>? = null,
    selectedStore: Store?,
    userLocation: LatLngPoint?,
    pendingCameraCommand: CameraMoveCommand?,
    onCameraCommandConsumed: (Long) -> Unit,
    pendingBoundsCommand: CameraBoundsCommand?,
    onBoundsCommandConsumed: (Long) -> Unit,
    pendingZoomCommand: ZoomStepCommand?,
    onZoomCommandConsumed: (Long) -> Unit,
    onCameraIdle: (GeoBounds, Double) -> Unit,
    onSigunguBadgeClick: (SigunguAggregate) -> Unit,
    onStorePinClick: (Store) -> Unit,
    onBuildingGroupClick: (SameLocationGroup) -> Unit,
    onMapClick: () -> Unit = {},
    onOpenSearch: (() -> Unit)? = null,
    onOpenBookmarks: (() -> Unit)? = null,
    topPaddingPx: Int = 0,
    bottomPaddingPx: Int = 0,
    modifier: Modifier = Modifier,
) {
    if (BuildConfig.KAKAO_NATIVE_APP_KEY.isBlank()) {
        MissingMapKeyPlaceholder(modifier = modifier)
        return
    }

    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current
    val density = LocalDensity.current.density

    val currentOnCameraIdle by rememberUpdatedState(onCameraIdle)
    val currentOnSigunguClick by rememberUpdatedState(onSigunguBadgeClick)
    val currentOnStoreClick by rememberUpdatedState(onStorePinClick)
    val currentOnBuildingClick by rememberUpdatedState(onBuildingGroupClick)
    val currentOnMapClick by rememberUpdatedState(onMapClick)
    val currentUserLocation by rememberUpdatedState(userLocation)
    val currentMapVisualStyle by rememberUpdatedState(mapVisualStyle)
    val currentTopPaddingPx by rememberUpdatedState(topPaddingPx)
    val currentBottomPaddingPx by rememberUpdatedState(bottomPaddingPx)

    var retryNonce by remember { mutableIntStateOf(0) }
    val currentRetryNonce by rememberUpdatedState(retryNonce)
    var kakaoMapRef by remember { mutableStateOf<KakaoMap?>(null) }
    var currentZoom by remember { mutableDoubleStateOf(JeonnamSigungu.DEFAULT_ZOOM) }
    var mapErrorMessage by remember { mutableStateOf<String?>(null) }

    val overlayController = remember(context) {
        MapOverlayController(
            context = context,
            onSigunguClicked = { currentOnSigunguClick(it) },
            onStoreClicked = { currentOnStoreClick(it) },
            onBuildingGroupClicked = { currentOnBuildingClick(it) },
        )
    }

    val mapView = remember(retryNonce) { MapView(context) }
    val mainHandler = remember(retryNonce) { Handler(Looper.getMainLooper()) }
    var isMapStarted by remember(retryNonce) { mutableStateOf(false) }

    DisposableEffect(lifecycleOwner, mapView) {
        val boundNonce = retryNonce
        val observer = LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_RESUME -> if (isMapStarted) mapView.resume()
                Lifecycle.Event.ON_PAUSE -> if (isMapStarted) mapView.pause()
                Lifecycle.Event.ON_DESTROY -> if (boundNonce == currentRetryNonce) {
                    overlayController.clear()
                }
                else -> Unit
            }
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose {
            lifecycleOwner.lifecycle.removeObserver(observer)
            mainHandler.removeCallbacksAndMessages(null)
            if (boundNonce == currentRetryNonce) {
                overlayController.clear()
            }
            runCatching {
                if (isMapStarted) {
                    mapView.pause()
                    mapView.finish()
                }
            }
            isMapStarted = false
        }
    }

    val isSkyview = mapVisualStyle == MapVisualStyle.SKYVIEW

    LaunchedEffect(kakaoMapRef, topPaddingPx, bottomPaddingPx) {
        val map = kakaoMapRef ?: return@LaunchedEffect
        runCatching {
            map.setPadding(0, topPaddingPx.coerceAtLeast(0), 0, bottomPaddingPx.coerceAtLeast(0))
            map.logo?.setPosition(
                MapGravity.BOTTOM or MapGravity.CENTER_HORIZONTAL,
                0f,
                6f * density,
            )
        }
    }

    LaunchedEffect(kakaoMapRef, displayMode, currentZoom, sigunguCounts, storesInBounds, coordinateGroups, clusterItems, isSkyview) {
        val map = kakaoMapRef ?: return@LaunchedEffect
        overlayController.render(
            kakaoMap = map,
            displayMode = displayMode,
            zoom = currentZoom,
            sigunguCounts = sigunguCounts,
            storesInBounds = storesInBounds,
            coordinateGroups = coordinateGroups,
            clusterItems = clusterItems,
            isSkyview = isSkyview,
        )
    }

    LaunchedEffect(kakaoMapRef, userLocation) {
        val map = kakaoMapRef ?: return@LaunchedEffect
        overlayController.renderUserLocation(map, userLocation)
    }

    LaunchedEffect(kakaoMapRef, selectedStore, isSkyview) {
        val map = kakaoMapRef ?: return@LaunchedEffect
        overlayController.renderSelectedStore(map, selectedStore, isSkyview = isSkyview)
    }

    LaunchedEffect(kakaoMapRef, mapVisualStyle) {
        val map = kakaoMapRef ?: return@LaunchedEffect
        applyMapVisualStyle(map, mapVisualStyle)
    }

    LaunchedEffect(kakaoMapRef, pendingCameraCommand) {
        val map = kakaoMapRef ?: return@LaunchedEffect
        val cmd = pendingCameraCommand ?: return@LaunchedEffect
        val targetZoom = cmd.zoom.toInt().coerceIn(7, 19)
        map.moveCamera(
            CameraUpdateFactory.newCenterPosition(
                LatLng.from(cmd.latitude, cmd.longitude),
                targetZoom,
            ),
            CameraAnimation.from(400),
        )
        onCameraCommandConsumed(cmd.id)
    }

    LaunchedEffect(kakaoMapRef, pendingBoundsCommand) {
        val map = kakaoMapRef ?: return@LaunchedEffect
        val cmd = pendingBoundsCommand ?: return@LaunchedEffect
        val points = cmd.points.map { LatLng.from(it.latitude, it.longitude) }.toTypedArray()
        if (points.size == 1) {
            map.moveCamera(
                CameraUpdateFactory.newCenterPosition(points.first(), 16),
                CameraAnimation.from(400),
            )
        } else if (points.size > 1) {
            val fitPadding = (48f * density).toInt()
            runCatching {
                map.moveCamera(
                    CameraUpdateFactory.fitMapPoints(points, fitPadding, 17),
                    CameraAnimation.from(450),
                )
            }
        }
        onBoundsCommandConsumed(cmd.id)
    }

    LaunchedEffect(kakaoMapRef, pendingZoomCommand) {
        val map = kakaoMapRef ?: return@LaunchedEffect
        val cmd = pendingZoomCommand ?: return@LaunchedEffect
        val targetZoom = (map.zoomLevel + cmd.delta).coerceIn(7, 19)
        map.moveCamera(
            CameraUpdateFactory.zoomTo(targetZoom),
            CameraAnimation.from(250),
        )
        onZoomCommandConsumed(cmd.id)
    }

    Box(modifier = modifier.fillMaxSize()) {
        key(retryNonce) {
            val boundNonce = retryNonce
            AndroidView(
                factory = {
                    mapView.apply {
                        start(
                            object : MapLifeCycleCallback() {
                                override fun onMapDestroy() {
                                    mainHandler.post {
                                        if (boundNonce == currentRetryNonce) {
                                            overlayController.clear()
                                            kakaoMapRef = null
                                        }
                                    }
                                }

                                override fun onMapError(error: Exception?) {
                                    Log.e("KakaoMapContainer", "카카오맵 초기화 오류", error)
                                    val errorText = error?.message ?: "지도를 불러오는 중 네트워크 오류가 발생했습니다."
                                    mainHandler.post {
                                        if (boundNonce == currentRetryNonce) {
                                            mapErrorMessage = errorText
                                        }
                                    }
                                }
                            },
                            object : KakaoMapReadyCallback() {
                                override fun getPosition(): LatLng {
                                    val loc = currentUserLocation
                                    return if (loc != null) {
                                        LatLng.from(loc.latitude, loc.longitude)
                                    } else {
                                        LatLng.from(
                                            JeonnamSigungu.DEFAULT_LAT,
                                            JeonnamSigungu.DEFAULT_LNG,
                                        )
                                    }
                                }

                                override fun getZoomLevel(): Int {
                                    return if (currentUserLocation != null) {
                                        15
                                    } else {
                                        JeonnamSigungu.DEFAULT_ZOOM.toInt()
                                    }
                                }

                                override fun onMapReady(kakaoMap: KakaoMap) {
                                    if (boundNonce != currentRetryNonce) return
                                    mapErrorMessage = null
                                    kakaoMapRef = kakaoMap
                                    runCatching {
                                        kakaoMap.setPadding(
                                            0,
                                            currentTopPaddingPx.coerceAtLeast(0),
                                            0,
                                            currentBottomPaddingPx.coerceAtLeast(0),
                                        )
                                        kakaoMap.logo?.setPosition(
                                            MapGravity.BOTTOM or MapGravity.CENTER_HORIZONTAL,
                                            0f,
                                            6f * density,
                                        )
                                    }
                                    overlayController.attachClickListener(kakaoMap)
                                    kakaoMap.setOnMapClickListener { _, _, _, _ ->
                                        currentOnMapClick()
                                    }
                                    applyMapVisualStyle(kakaoMap, currentMapVisualStyle)

                                    kakaoMap.setOnCameraMoveEndListener { map, cameraPosition, _ ->
                                        val zoom = cameraPosition.zoomLevel.toDouble()
                                        currentZoom = zoom
                                        val bounds = extractViewportBounds(
                                            kakaoMap = map,
                                            centerLat = cameraPosition.position.latitude,
                                            centerLng = cameraPosition.position.longitude,
                                            zoom = zoom,
                                        )
                                        currentOnCameraIdle(bounds, zoom)
                                    }

                                    // 최초 로드 직후 현재 뷰포트 1회 전달
                                    val initialZoom = kakaoMap.zoomLevel.toDouble()
                                    currentZoom = initialZoom
                                    val initialPos = kakaoMap.cameraPosition?.position
                                        ?: LatLng.from(JeonnamSigungu.DEFAULT_LAT, JeonnamSigungu.DEFAULT_LNG)
                                    val initialBounds = extractViewportBounds(
                                        kakaoMap = kakaoMap,
                                        centerLat = initialPos.latitude,
                                        centerLng = initialPos.longitude,
                                        zoom = initialZoom,
                                    )
                                    currentOnCameraIdle(initialBounds, initialZoom)
                                }
                            },
                        )
                        isMapStarted = true
                        if (lifecycleOwner.lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) {
                            resume()
                        }
                    }
                },
                modifier = Modifier.fillMaxSize(),
            )
        }

        mapErrorMessage?.let { errMsg ->
            MapErrorOverlay(
                message = errMsg,
                onRetry = {
                    mapErrorMessage = null
                    kakaoMapRef = null
                    overlayController.clear()
                    retryNonce++
                },
                onOpenSearch = onOpenSearch,
                onOpenBookmarks = onOpenBookmarks,
            )
        }
    }
}

private fun applyMapVisualStyle(
    kakaoMap: KakaoMap,
    style: MapVisualStyle,
) {
    val targetMapType = when (style) {
        MapVisualStyle.NORMAL -> MapType.NORMAL
        MapVisualStyle.SKYVIEW -> MapType.SKYVIEW
    }
    val currentType = kakaoMap.mapViewInfo?.mapType
    if (currentType != targetMapType.value) {
        kakaoMap.changeMapViewInfo(MapViewInfo.from("openmap", targetMapType))
    }
}

private fun extractViewportBounds(
    kakaoMap: KakaoMap,
    centerLat: Double,
    centerLng: Double,
    zoom: Double,
): GeoBounds {
    val viewport = kakaoMap.viewport
    val width = viewport.width()
    val height = viewport.height()
    if (width > 0 && height > 0) {
        val topLeft = kakaoMap.fromScreenPoint(0, 0)
        val bottomRight = kakaoMap.fromScreenPoint(width, height)
        if (topLeft != null && bottomRight != null) {
            return GeoBounds(
                minLat = min(topLeft.latitude, bottomRight.latitude),
                maxLat = max(topLeft.latitude, bottomRight.latitude),
                minLng = min(topLeft.longitude, bottomRight.longitude),
                maxLng = max(topLeft.longitude, bottomRight.longitude),
            )
        }
    }

    // 레이아웃 완료 전 폴백: 현재 줌 기준 추정 뷰포트 반경
    val halfSpan = 0.015 * 2.0.pow((14.0 - zoom).coerceIn(-4.0, 6.0))
    return GeoBounds(
        minLat = centerLat - halfSpan,
        maxLat = centerLat + halfSpan,
        minLng = centerLng - halfSpan,
        maxLng = centerLng + halfSpan,
    )
}

@Composable
private fun MissingMapKeyPlaceholder(modifier: Modifier = Modifier) {
    Box(
        modifier = modifier
            .fillMaxSize()
            .background(MaterialTheme.colorScheme.surfaceVariant)
            .padding(24.dp),
        contentAlignment = Alignment.Center,
    ) {
        Card(
            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
        ) {
            Column(
                modifier = Modifier.padding(20.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.Center,
            ) {
                Icon(
                    imageVector = Icons.Outlined.Map,
                    contentDescription = null,
                    tint = MaterialTheme.colorScheme.primary,
                )
                Spacer(modifier = Modifier.height(10.dp))
                Text(
                    text = "지도를 표시할 준비가 되지 않았습니다.",
                    style = MaterialTheme.typography.titleSmall,
                    textAlign = TextAlign.Center,
                )
                Spacer(modifier = Modifier.height(6.dp))
                Text(
                    text = if (BuildConfig.DEBUG) {
                        "secrets/android/local.secrets.properties에 KAKAO_NATIVE_APP_KEY를 입력하고 다시 빌드하면 지도가 표시됩니다.\n아래 목록과 상단 검색 기능은 지금도 정상 사용할 수 있습니다."
                    } else {
                        "아래 목록과 상단 검색 기능으로 사용처를 바로 조회할 수 있습니다."
                    },
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    textAlign = TextAlign.Center,
                )
            }
        }
    }
}

@Composable
private fun MapErrorOverlay(
    message: String,
    onRetry: () -> Unit,
    onOpenSearch: (() -> Unit)? = null,
    onOpenBookmarks: (() -> Unit)? = null,
) {
    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.92f))
            .padding(24.dp),
        contentAlignment = Alignment.Center,
    ) {
        Card(
            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
        ) {
            Column(
                modifier = Modifier.padding(20.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Icon(
                    imageVector = Icons.Outlined.Map,
                    contentDescription = null,
                    tint = MaterialTheme.colorScheme.error,
                    modifier = Modifier.size(32.dp),
                )
                Spacer(modifier = Modifier.height(10.dp))
                Text(
                    text = "지도를 불러오지 못했습니다",
                    style = MaterialTheme.typography.titleSmall,
                    textAlign = TextAlign.Center,
                )
                Spacer(modifier = Modifier.height(6.dp))
                Text(
                    text = if (BuildConfig.DEBUG) {
                        "네트워크 연결을 확인한 뒤 다시 시도해 주세요.\n\n[디버그] $message"
                    } else {
                        "네트워크 연결 상태를 확인한 뒤 다시 시도해 주세요.\n오프라인 상태에서도 상단 검색과 저장된 목록은 이용할 수 있습니다."
                    },
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    textAlign = TextAlign.Center,
                )
                Spacer(modifier = Modifier.height(14.dp))
                Button(
                    onClick = onRetry,
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Icon(
                        imageVector = Icons.Outlined.Refresh,
                        contentDescription = null,
                        modifier = Modifier.size(18.dp),
                    )
                    Spacer(modifier = Modifier.width(6.dp))
                    Text("다시 시도")
                }
                if (onOpenSearch != null) {
                    Spacer(modifier = Modifier.height(8.dp))
                    FilledTonalButton(
                        onClick = onOpenSearch,
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Icon(
                            imageVector = Icons.Outlined.Search,
                            contentDescription = null,
                            modifier = Modifier.size(18.dp),
                        )
                        Spacer(modifier = Modifier.width(6.dp))
                        Text("사용처 검색")
                    }
                }
                if (onOpenBookmarks != null) {
                    Spacer(modifier = Modifier.height(8.dp))
                    OutlinedButton(
                        onClick = onOpenBookmarks,
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Icon(
                            imageVector = Icons.Outlined.BookmarkBorder,
                            contentDescription = null,
                            modifier = Modifier.size(18.dp),
                        )
                        Spacer(modifier = Modifier.width(6.dp))
                        Text("즐겨찾기 보기")
                    }
                }
            }
        }
    }
}
