package com.darkkaiser.jeonnamedumap.ui.map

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
import com.darkkaiser.jeonnamedumap.domain.model.MapDisplayMode
import com.darkkaiser.jeonnamedumap.domain.model.SameLocationGroup
import com.darkkaiser.jeonnamedumap.domain.model.SigunguAggregate
import com.darkkaiser.jeonnamedumap.domain.model.Store
import com.darkkaiser.jeonnamedumap.ui.main.CameraMoveCommand
import com.naver.maps.geometry.LatLng
import com.naver.maps.map.CameraAnimation
import com.naver.maps.map.CameraPosition
import com.naver.maps.map.CameraUpdate
import com.naver.maps.map.LocationTrackingMode
import com.naver.maps.map.MapView
import com.naver.maps.map.NaverMap
import com.naver.maps.map.util.FusedLocationSource

@Composable
fun NaverMapContainer(
    displayMode: MapDisplayMode,
    sigunguCounts: List<SigunguAggregate>,
    storesInBounds: List<Store>,
    coordinateGroups: List<SameLocationGroup>,
    locationSource: FusedLocationSource?,
    hasLocationPermission: Boolean,
    pendingCameraCommand: CameraMoveCommand?,
    onCameraCommandConsumed: (Long) -> Unit,
    onCameraIdle: (GeoBounds, Double) -> Unit,
    onUserLocationChanged: (Double, Double) -> Unit,
    onSigunguBadgeClick: (SigunguAggregate) -> Unit,
    onStorePinClick: (Store) -> Unit,
    onBuildingGroupClick: (SameLocationGroup) -> Unit,
    modifier: Modifier = Modifier,
) {
    if (BuildConfig.NAVER_MAP_CLIENT_ID.isBlank()) {
        MissingMapKeyPlaceholder(modifier = modifier)
        return
    }

    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current

    val currentOnCameraIdle by rememberUpdatedState(onCameraIdle)
    val currentOnLocationChanged by rememberUpdatedState(onUserLocationChanged)
    val currentOnSigunguClick by rememberUpdatedState(onSigunguBadgeClick)
    val currentOnStoreClick by rememberUpdatedState(onStorePinClick)
    val currentOnBuildingClick by rememberUpdatedState(onBuildingGroupClick)

    var naverMapRef by remember { mutableStateOf<NaverMap?>(null) }

    val overlayController = remember(context) {
        MapOverlayController(
            context = context,
            onSigunguClicked = { currentOnSigunguClick(it) },
            onStoreClicked = { currentOnStoreClick(it) },
            onBuildingGroupClicked = { currentOnBuildingClick(it) },
        )
    }

    val mapView = remember {
        MapView(context).apply {
            onCreate(null)
        }
    }

    DisposableEffect(lifecycleOwner, mapView) {
        val observer = LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_START -> mapView.onStart()
                Lifecycle.Event.ON_RESUME -> mapView.onResume()
                Lifecycle.Event.ON_PAUSE -> mapView.onPause()
                Lifecycle.Event.ON_STOP -> mapView.onStop()
                Lifecycle.Event.ON_DESTROY -> {
                    overlayController.clear()
                    mapView.onDestroy()
                }
                else -> Unit
            }
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose {
            lifecycleOwner.lifecycle.removeObserver(observer)
            overlayController.clear()
        }
    }

    LaunchedEffect(naverMapRef, displayMode, sigunguCounts, storesInBounds, coordinateGroups) {
        val map = naverMapRef ?: return@LaunchedEffect
        overlayController.render(
            naverMap = map,
            displayMode = displayMode,
            sigunguCounts = sigunguCounts,
            storesInBounds = storesInBounds,
            coordinateGroups = coordinateGroups,
        )
    }

    LaunchedEffect(naverMapRef, hasLocationPermission, locationSource) {
        val map = naverMapRef ?: return@LaunchedEffect
        if (hasLocationPermission && locationSource != null) {
            map.locationSource = locationSource
            map.locationTrackingMode = LocationTrackingMode.NoFollow
        }
    }

    LaunchedEffect(naverMapRef, pendingCameraCommand) {
        val map = naverMapRef ?: return@LaunchedEffect
        val cmd = pendingCameraCommand ?: return@LaunchedEffect
        map.moveCamera(
            CameraUpdate.scrollAndZoomTo(LatLng(cmd.latitude, cmd.longitude), cmd.zoom)
                .animate(CameraAnimation.Easing),
        )
        onCameraCommandConsumed(cmd.id)
    }

    AndroidView(
        factory = {
            mapView.apply {
                getMapAsync { map ->
                    naverMapRef = map
                    map.uiSettings.apply {
                        isZoomControlEnabled = false
                        isLocationButtonEnabled = false
                        isCompassEnabled = true
                        isScaleBarEnabled = true
                    }
                    map.minZoom = 7.0
                    map.maxZoom = 19.0
                    map.cameraPosition = CameraPosition(
                        LatLng(JeonnamSigungu.DEFAULT_LAT, JeonnamSigungu.DEFAULT_LNG),
                        JeonnamSigungu.DEFAULT_ZOOM,
                    )

                    if (hasLocationPermission && locationSource != null) {
                        map.locationSource = locationSource
                        map.locationTrackingMode = LocationTrackingMode.NoFollow
                    }

                    map.addOnLocationChangeListener { loc ->
                        currentOnLocationChanged(loc.latitude, loc.longitude)
                    }

                    map.addOnCameraIdleListener {
                        val contentBounds = map.contentBounds
                        val geoBounds = GeoBounds(
                            minLat = contentBounds.southLatitude,
                            maxLat = contentBounds.northLatitude,
                            minLng = contentBounds.westLongitude,
                            maxLng = contentBounds.eastLongitude,
                        )
                        currentOnCameraIdle(geoBounds, map.cameraPosition.zoom)
                    }

                    // 최초 로드 직후 현재 뷰포트 1회 전달
                    val initialBounds = map.contentBounds
                    currentOnCameraIdle(
                        GeoBounds(
                            minLat = initialBounds.southLatitude,
                            maxLat = initialBounds.northLatitude,
                            minLng = initialBounds.westLongitude,
                            maxLng = initialBounds.eastLongitude,
                        ),
                        map.cameraPosition.zoom,
                    )
                }
            }
        },
        modifier = modifier.fillMaxSize(),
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
                    text = "네이버 지도 API 키(NAVER_MAP_CLIENT_ID)가 설정되지 않았습니다.",
                    style = MaterialTheme.typography.titleSmall,
                    textAlign = TextAlign.Center,
                )
                Spacer(modifier = Modifier.height(6.dp))
                Text(
                    text = "프로젝트 루트의 local.properties에 NCP_KEY_ID를 입력하고 다시 빌드하면 지도가 표시됩니다.\n아래 목록과 상단 검색 기능은 지금도 정상 사용할 수 있습니다.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    textAlign = TextAlign.Center,
                )
            }
        }
    }
}
