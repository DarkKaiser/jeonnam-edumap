package com.darkkaiser.jeonnamedumap.ui.map

import android.util.Log
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Map
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableDoubleStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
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
import com.darkkaiser.jeonnamedumap.ui.main.CameraMoveCommand
import com.kakao.vectormap.KakaoMap
import com.kakao.vectormap.KakaoMapReadyCallback
import com.kakao.vectormap.LatLng
import com.kakao.vectormap.MapLifeCycleCallback
import com.kakao.vectormap.MapOverlay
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
    isRoadviewMode: Boolean,
    sigunguCounts: List<SigunguAggregate>,
    storesInBounds: List<Store>,
    coordinateGroups: List<SameLocationGroup>,
    userLocation: LatLngPoint?,
    pendingCameraCommand: CameraMoveCommand?,
    onCameraCommandConsumed: (Long) -> Unit,
    onCameraIdle: (GeoBounds, Double) -> Unit,
    onSigunguBadgeClick: (SigunguAggregate) -> Unit,
    onStorePinClick: (Store) -> Unit,
    onBuildingGroupClick: (SameLocationGroup) -> Unit,
    onRoadviewMapClick: (Double, Double) -> Unit,
    modifier: Modifier = Modifier,
) {
    if (BuildConfig.KAKAO_NATIVE_APP_KEY.isBlank()) {
        MissingMapKeyPlaceholder(modifier = modifier)
        return
    }

    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current

    val currentOnCameraIdle by rememberUpdatedState(onCameraIdle)
    val currentOnSigunguClick by rememberUpdatedState(onSigunguBadgeClick)
    val currentOnStoreClick by rememberUpdatedState(onStorePinClick)
    val currentOnBuildingClick by rememberUpdatedState(onBuildingGroupClick)
    val currentUserLocation by rememberUpdatedState(userLocation)
    val currentMapVisualStyle by rememberUpdatedState(mapVisualStyle)
    val currentIsRoadviewMode by rememberUpdatedState(isRoadviewMode)
    val currentOnRoadviewMapClick by rememberUpdatedState(onRoadviewMapClick)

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

    val mapView = remember { MapView(context) }

    DisposableEffect(lifecycleOwner, mapView) {
        val observer = LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_RESUME -> mapView.resume()
                Lifecycle.Event.ON_PAUSE -> mapView.pause()
                Lifecycle.Event.ON_DESTROY -> overlayController.clear()
                else -> Unit
            }
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose {
            lifecycleOwner.lifecycle.removeObserver(observer)
            overlayController.clear()
        }
    }

    LaunchedEffect(kakaoMapRef, displayMode, currentZoom, sigunguCounts, storesInBounds, coordinateGroups) {
        val map = kakaoMapRef ?: return@LaunchedEffect
        overlayController.render(
            kakaoMap = map,
            displayMode = displayMode,
            zoom = currentZoom,
            sigunguCounts = sigunguCounts,
            storesInBounds = storesInBounds,
            coordinateGroups = coordinateGroups,
        )
    }

    LaunchedEffect(kakaoMapRef, userLocation) {
        val map = kakaoMapRef ?: return@LaunchedEffect
        overlayController.renderUserLocation(map, userLocation)
    }

    LaunchedEffect(kakaoMapRef, mapVisualStyle, isRoadviewMode) {
        val map = kakaoMapRef ?: return@LaunchedEffect
        applyMapVisualStyleAndOverlays(map, mapVisualStyle, isRoadviewMode)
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

    Box(modifier = modifier.fillMaxSize()) {
        AndroidView(
            factory = {
                mapView.apply {
                    start(
                        object : MapLifeCycleCallback() {
                            override fun onMapDestroy() {
                                overlayController.clear()
                                kakaoMapRef = null
                            }

                            override fun onMapError(error: Exception?) {
                                Log.e("KakaoMapContainer", "카카오맵 초기화 오류", error)
                                mapErrorMessage = error?.message ?: "카카오맵 인증 또는 네트워크 오류가 발생했습니다."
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
                                mapErrorMessage = null
                                kakaoMapRef = kakaoMap
                                overlayController.attachClickListener(kakaoMap)
                                applyMapVisualStyleAndOverlays(
                                    kakaoMap = kakaoMap,
                                    style = currentMapVisualStyle,
                                    isRoadviewMode = currentIsRoadviewMode,
                                )

                                kakaoMap.setOnMapViewInfoChangeListener(
                                    object : KakaoMap.OnMapViewInfoChangeListener {
                                        override fun onMapViewInfoChanged(mapViewInfo: MapViewInfo?) {
                                            applyMapOverlays(
                                                kakaoMap = kakaoMap,
                                                style = currentMapVisualStyle,
                                                isRoadviewMode = currentIsRoadviewMode,
                                            )
                                        }

                                        override fun onMapViewInfoChangeFailed() = Unit
                                    },
                                )

                                kakaoMap.setOnMapClickListener { _, latLng, _, _ ->
                                    if (currentIsRoadviewMode) {
                                        currentOnRoadviewMapClick(latLng.latitude, latLng.longitude)
                                    }
                                }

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
                }
            },
            modifier = Modifier.fillMaxSize(),
        )

        mapErrorMessage?.let { errMsg ->
            MapErrorOverlay(message = errMsg)
        }
    }
}

private fun applyMapVisualStyleAndOverlays(
    kakaoMap: KakaoMap,
    style: MapVisualStyle,
    isRoadviewMode: Boolean,
) {
    val targetMapType = when (style) {
        MapVisualStyle.NORMAL -> MapType.NORMAL
        MapVisualStyle.SKYVIEW,
        MapVisualStyle.HYBRID,
        -> MapType.SKYVIEW
    }
    val currentType = kakaoMap.mapViewInfo?.mapType
    if (currentType != targetMapType.value) {
        kakaoMap.changeMapViewInfo(MapViewInfo.from("openmap", targetMapType))
    }
    applyMapOverlays(kakaoMap, style, isRoadviewMode)
}

private fun applyMapOverlays(
    kakaoMap: KakaoMap,
    style: MapVisualStyle,
    isRoadviewMode: Boolean,
) {
    if (style == MapVisualStyle.HYBRID) {
        kakaoMap.showOverlay(MapOverlay.SKYVIEW_HYBRID)
    } else {
        kakaoMap.hideOverlay(MapOverlay.SKYVIEW_HYBRID)
    }
    if (isRoadviewMode) {
        kakaoMap.showOverlay(MapOverlay.ROADVIEW_LINE)
    } else {
        kakaoMap.hideOverlay(MapOverlay.ROADVIEW_LINE)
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
                    text = "카카오맵 네이티브 앱 키(KAKAO_NATIVE_APP_KEY)가 설정되지 않았습니다.",
                    style = MaterialTheme.typography.titleSmall,
                    textAlign = TextAlign.Center,
                )
                Spacer(modifier = Modifier.height(6.dp))
                Text(
                    text = "secrets/android/local.secrets.properties에 KAKAO_NATIVE_APP_KEY를 입력하고 다시 빌드하면 지도가 표시됩니다.\n아래 목록과 상단 검색 기능은 지금도 정상 사용할 수 있습니다.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    textAlign = TextAlign.Center,
                )
            }
        }
    }
}

@Composable
private fun MapErrorOverlay(message: String) {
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
                )
                Spacer(modifier = Modifier.height(10.dp))
                Text(
                    text = "카카오맵을 불러오지 못했습니다",
                    style = MaterialTheme.typography.titleSmall,
                    textAlign = TextAlign.Center,
                )
                Spacer(modifier = Modifier.height(6.dp))
                Text(
                    text = "$message\n\n카카오 디벨로퍼스에서 카카오맵 ON 여부와 Android 패키지명·키 해시 등록을 확인해 주세요.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    textAlign = TextAlign.Center,
                )
            }
        }
    }
}
