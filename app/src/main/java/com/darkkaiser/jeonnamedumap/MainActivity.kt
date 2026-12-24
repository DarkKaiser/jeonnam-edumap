package com.darkkaiser.jeonnamedumap

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.location.LocationManager
import android.net.Uri
import android.os.Bundle
import android.os.Looper
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.IntentSenderRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import androidx.core.location.LocationManagerCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.darkkaiser.jeonnamedumap.domain.model.AppThemeMode
import com.darkkaiser.jeonnamedumap.domain.model.LatLngPoint
import com.darkkaiser.jeonnamedumap.domain.model.MapVisualStyle
import com.darkkaiser.jeonnamedumap.ui.main.LocationUiStatus
import com.darkkaiser.jeonnamedumap.ui.main.MainMapViewModel
import com.darkkaiser.jeonnamedumap.ui.main.MainScreen
import com.darkkaiser.jeonnamedumap.ui.main.MainUiState
import com.darkkaiser.jeonnamedumap.ui.theme.JeonnamEduMapTheme
import com.google.android.gms.common.api.ResolvableApiException
import com.google.android.gms.location.FusedLocationProviderClient
import com.google.android.gms.location.LocationCallback
import com.google.android.gms.location.LocationRequest
import com.google.android.gms.location.LocationResult
import com.google.android.gms.location.LocationServices
import com.google.android.gms.location.LocationSettingsRequest
import com.google.android.gms.location.Priority
import com.google.android.gms.tasks.CancellationTokenSource
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map

private data class ActivityUiState(
    val isSplashVisible: Boolean = true,
    val appThemeMode: AppThemeMode = AppThemeMode.SYSTEM,
    val mapVisualStyle: MapVisualStyle = MapVisualStyle.NORMAL,
    val isSearchActive: Boolean = false,
    val userLocation: LatLngPoint? = null,
)

private fun MainUiState.toActivityUiState(): ActivityUiState = ActivityUiState(
    isSplashVisible = isSplashVisible,
    appThemeMode = appThemeMode,
    mapVisualStyle = mapVisualStyle,
    isSearchActive = isSearchActive,
    userLocation = userLocation,
)

@AndroidEntryPoint
class MainActivity : ComponentActivity() {

    private val viewModel: MainMapViewModel by viewModels()
    private lateinit var fusedLocationClient: FusedLocationProviderClient
    private var hasLocationPermission by mutableStateOf(false)
    private var isLocationServiceEnabled by mutableStateOf(true)
    private var isLocatingCurrentPosition by mutableStateOf(false)
    private var locationFeedbackMessage by mutableStateOf<String?>(null)
    private var locationFeedbackEventId by mutableStateOf(0L)
    private var showLocationSettingsDialog by mutableStateOf(false)
    private var showGpsEnableFallbackDialog by mutableStateOf(false)
    private var locationUpdatesActive = false
    private var hasRequestedInitialLocationPermission = false
    private var lastPermissionRequestFromUser = false
    private var moveToUserOnNextFix = false
    private var currentLocationCancellation: CancellationTokenSource? = null

    private val locationCallback = object : LocationCallback() {
        override fun onLocationResult(result: LocationResult) {
            val location = result.lastLocation ?: return
            currentLocationCancellation?.cancel()
            currentLocationCancellation = null
            isLocatingCurrentPosition = false
            isLocationServiceEnabled = true
            val shouldMove = moveToUserOnNextFix
            moveToUserOnNextFix = false
            viewModel.onUserLocationUpdated(location.latitude, location.longitude)
            if (shouldMove) {
                viewModel.requestCameraMove(location.latitude, location.longitude, 15.0)
            }
        }
    }

    private val permissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions(),
    ) { grants ->
        val granted = grants[Manifest.permission.ACCESS_FINE_LOCATION] == true ||
            grants[Manifest.permission.ACCESS_COARSE_LOCATION] == true
        hasLocationPermission = granted
        val fromUser = lastPermissionRequestFromUser
        lastPermissionRequestFromUser = false
        if (granted) {
            showLocationSettingsDialog = false
            isLocationServiceEnabled = checkLocationServiceEnabled()
            startLocationUpdates()
            if (fromUser) {
                requestImmediateUserLocation(moveCamera = true)
            }
        } else if (fromUser && !canShowLocationRationale()) {
            // '다시 묻지 않음(영구 거부)' 상태에서는 앱 설정 이동 안내 다이얼로그를 표시한다.
            showLocationSettingsDialog = true
        }
    }

    private val locationSettingsLauncher = registerForActivityResult(
        ActivityResultContracts.StartIntentSenderForResult(),
    ) {
        isLocationServiceEnabled = checkLocationServiceEnabled()
        if (isLocationServiceEnabled && hasLocationPermission) {
            startLocationUpdates()
            fetchImmediateLocation(moveCamera = true)
        } else {
            isLocatingCurrentPosition = false
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()

        hasRequestedInitialLocationPermission =
            savedInstanceState?.getBoolean(KEY_INITIAL_PERMISSION_REQUESTED, false) ?: false
        lastPermissionRequestFromUser =
            savedInstanceState?.getBoolean(KEY_LAST_PERMISSION_FROM_USER, false) ?: false
        moveToUserOnNextFix =
            savedInstanceState?.getBoolean(KEY_MOVE_TO_USER_ON_NEXT_FIX, false) ?: false

        fusedLocationClient = LocationServices.getFusedLocationProviderClient(this)
        hasLocationPermission = checkLocationPermission()
        isLocationServiceEnabled = checkLocationServiceEnabled()

        setContent {
            val initialActivityState = remember(viewModel) {
                viewModel.uiState.value.toActivityUiState()
            }
            val activityUiState by remember(viewModel) {
                viewModel.uiState
                    .map { it.toActivityUiState() }
                    .distinctUntilChanged()
            }.collectAsStateWithLifecycle(initialValue = initialActivityState)
            val systemDark = isSystemInDarkTheme()
            val darkTheme = when (activityUiState.appThemeMode) {
                AppThemeMode.SYSTEM -> systemDark
                AppThemeMode.LIGHT -> false
                AppThemeMode.DARK -> true
            }

            SideEffect {
                val controller = WindowInsetsControllerCompat(window, window.decorView)
                val isSkyview = activityUiState.mapVisualStyle == MapVisualStyle.SKYVIEW && !activityUiState.isSearchActive
                val useLightStatusIcons = !activityUiState.isSplashVisible && !darkTheme && !isSkyview
                val useLightNavIcons = !activityUiState.isSplashVisible && !darkTheme
                controller.isAppearanceLightStatusBars = useLightStatusIcons
                controller.isAppearanceLightNavigationBars = useLightNavIcons
            }

            LaunchedEffect(activityUiState.isSplashVisible) {
                if (!activityUiState.isSplashVisible && !hasLocationPermission && !hasRequestedInitialLocationPermission) {
                    hasRequestedInitialLocationPermission = true
                    requestLocationPermissions(fromUserAction = false)
                }
            }

            val locationStatus = when {
                !hasLocationPermission -> LocationUiStatus.PERMISSION_REQUIRED
                !isLocationServiceEnabled -> LocationUiStatus.GPS_DISABLED
                isLocatingCurrentPosition -> LocationUiStatus.LOCATING
                activityUiState.userLocation != null -> LocationUiStatus.READY
                else -> LocationUiStatus.IDLE
            }

            JeonnamEduMapTheme(darkTheme = darkTheme) {
                MainScreen(
                    viewModel = viewModel,
                    locationStatus = locationStatus,
                    locationFeedbackMessage = locationFeedbackMessage,
                    locationFeedbackEventId = locationFeedbackEventId,
                    onLocationFeedbackConsumed = { locationFeedbackMessage = null },
                    onMyLocationAction = { handleMyLocationButtonClick(activityUiState.userLocation) },
                )

                if (showLocationSettingsDialog) {
                    AlertDialog(
                        onDismissRequest = { showLocationSettingsDialog = false },
                        title = { Text("위치 권한이 필요합니다") },
                        text = {
                            Text(
                                "현재 위치로 이동하거나 가까운 사용처를 찾으려면 앱 설정에서 위치 권한을 허용해 주세요.",
                            )
                        },
                        confirmButton = {
                            TextButton(
                                onClick = {
                                    showLocationSettingsDialog = false
                                    openAppLocationSettings()
                                },
                            ) {
                                Text("앱 설정 열기")
                            }
                        },
                        dismissButton = {
                            TextButton(onClick = { showLocationSettingsDialog = false }) {
                                Text("닫기")
                            }
                        },
                    )
                }

                if (showGpsEnableFallbackDialog) {
                    AlertDialog(
                        onDismissRequest = { showGpsEnableFallbackDialog = false },
                        title = { Text("위치 서비스(GPS)가 꺼져 있습니다") },
                        text = {
                            Text(
                                "현재 위치를 확인하려면 기기의 위치 서비스(GPS)를 켜 주세요.",
                            )
                        },
                        confirmButton = {
                            TextButton(
                                onClick = {
                                    showGpsEnableFallbackDialog = false
                                    openSystemLocationSettings()
                                },
                            ) {
                                Text("위치 설정 열기")
                            }
                        },
                        dismissButton = {
                            TextButton(onClick = { showGpsEnableFallbackDialog = false }) {
                                Text("닫기")
                            }
                        },
                    )
                }
            }
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putBoolean(KEY_INITIAL_PERMISSION_REQUESTED, hasRequestedInitialLocationPermission)
        outState.putBoolean(KEY_LAST_PERMISSION_FROM_USER, lastPermissionRequestFromUser)
        outState.putBoolean(KEY_MOVE_TO_USER_ON_NEXT_FIX, moveToUserOnNextFix)
    }

    override fun onStart() {
        super.onStart()
        hasLocationPermission = checkLocationPermission()
        isLocationServiceEnabled = checkLocationServiceEnabled()
        if (hasLocationPermission) {
            startLocationUpdates()
        }
    }

    override fun onStop() {
        super.onStop()
        currentLocationCancellation?.cancel()
        currentLocationCancellation = null
        isLocatingCurrentPosition = false
        if (!isChangingConfigurations) {
            moveToUserOnNextFix = false
        }
        stopLocationUpdates()
    }

    private fun handleMyLocationButtonClick(currentUserLoc: com.darkkaiser.jeonnamedumap.domain.model.LatLngPoint?) {
        hasLocationPermission = checkLocationPermission()
        if (!hasLocationPermission) {
            requestLocationPermissions(fromUserAction = true)
            return
        }

        if (currentUserLoc != null && checkLocationServiceEnabled()) {
            viewModel.requestCameraMove(currentUserLoc.latitude, currentUserLoc.longitude, 15.0)
            return
        }

        // 권한은 이미 허용된 상태: GPS 활성화 여부를 검사해 켜기 유도 또는 즉시 측위 실행
        requestImmediateUserLocation(moveCamera = true)
    }

    private fun requestImmediateUserLocation(moveCamera: Boolean) {
        val locationRequest = buildLocationRequest()
        val settingsRequest = LocationSettingsRequest.Builder()
            .addLocationRequest(locationRequest)
            .setAlwaysShow(true)
            .build()

        isLocatingCurrentPosition = true
        LocationServices.getSettingsClient(this)
            .checkLocationSettings(settingsRequest)
            .addOnSuccessListener(this) {
                isLocationServiceEnabled = true
                startLocationUpdates()
                fetchImmediateLocation(moveCamera = moveCamera)
            }
            .addOnFailureListener(this) { exception ->
                isLocationServiceEnabled = checkLocationServiceEnabled()
                if (exception is ResolvableApiException) {
                    runCatching {
                        locationSettingsLauncher.launch(
                            IntentSenderRequest.Builder(exception.resolution).build(),
                        )
                    }.onFailure {
                        isLocatingCurrentPosition = false
                        showGpsEnableFallbackDialog = true
                    }
                } else {
                    isLocatingCurrentPosition = false
                    if (!isLocationServiceEnabled) {
                        showGpsEnableFallbackDialog = true
                    }
                }
            }
    }

    @SuppressLint("MissingPermission")
    private fun fetchImmediateLocation(moveCamera: Boolean) {
        if (!hasLocationPermission) return
        moveToUserOnNextFix = moveCamera
        isLocatingCurrentPosition = true
        currentLocationCancellation?.cancel()
        val cts = CancellationTokenSource()
        currentLocationCancellation = cts

        fusedLocationClient.getCurrentLocation(Priority.PRIORITY_HIGH_ACCURACY, cts.token)
            .addOnSuccessListener(this) { location ->
                if (currentLocationCancellation !== cts) return@addOnSuccessListener
                currentLocationCancellation = null
                if (location != null) {
                    isLocatingCurrentPosition = false
                    isLocationServiceEnabled = true
                    val shouldMove = moveToUserOnNextFix
                    moveToUserOnNextFix = false
                    viewModel.onUserLocationUpdated(location.latitude, location.longitude)
                    if (shouldMove) {
                        viewModel.requestCameraMove(location.latitude, location.longitude, 15.0)
                    }
                } else {
                    isLocatingCurrentPosition = false
                    val wasWaitingForMove = moveToUserOnNextFix
                    moveToUserOnNextFix = false
                    if (wasWaitingForMove) {
                        emitLocationFeedback("현재 위치를 확인하지 못했습니다. 실내에서는 위치 수신이 지연될 수 있어요.")
                    }
                }
            }
            .addOnFailureListener(this) {
                if (currentLocationCancellation !== cts) return@addOnFailureListener
                currentLocationCancellation = null
                isLocatingCurrentPosition = false
                val wasWaitingForMove = moveToUserOnNextFix
                moveToUserOnNextFix = false
                if (wasWaitingForMove) {
                    emitLocationFeedback("현재 위치를 가져오지 못했습니다. 잠시 후 다시 시도해 주세요.")
                }
            }
            .addOnCanceledListener(this) {
                if (currentLocationCancellation !== cts) return@addOnCanceledListener
                currentLocationCancellation = null
                isLocatingCurrentPosition = false
                moveToUserOnNextFix = false
            }
    }

    private fun emitLocationFeedback(message: String) {
        locationFeedbackMessage = message
        locationFeedbackEventId = System.nanoTime()
    }

    private fun buildLocationRequest(): LocationRequest {
        return LocationRequest.Builder(Priority.PRIORITY_BALANCED_POWER_ACCURACY, 15_000L)
            .setMinUpdateIntervalMillis(5_000L)
            .setMinUpdateDistanceMeters(25f)
            .build()
    }

    @SuppressLint("MissingPermission")
    private fun startLocationUpdates() {
        if (!hasLocationPermission || locationUpdatesActive) return
        locationUpdatesActive = true

        fusedLocationClient.lastLocation.addOnSuccessListener(this) { location ->
            if (location != null) {
                if (!moveToUserOnNextFix) {
                    isLocatingCurrentPosition = false
                }
                viewModel.onUserLocationUpdated(location.latitude, location.longitude)
            }
        }

        fusedLocationClient.requestLocationUpdates(
            buildLocationRequest(),
            locationCallback,
            Looper.getMainLooper(),
        )
    }

    private fun stopLocationUpdates() {
        if (!locationUpdatesActive) return
        locationUpdatesActive = false
        fusedLocationClient.removeLocationUpdates(locationCallback)
    }

    private fun checkLocationPermission(): Boolean {
        val fine = ContextCompat.checkSelfPermission(
            this,
            Manifest.permission.ACCESS_FINE_LOCATION,
        ) == PackageManager.PERMISSION_GRANTED
        val coarse = ContextCompat.checkSelfPermission(
            this,
            Manifest.permission.ACCESS_COARSE_LOCATION,
        ) == PackageManager.PERMISSION_GRANTED
        return fine || coarse
    }

    private fun checkLocationServiceEnabled(): Boolean {
        val lm = getSystemService(Context.LOCATION_SERVICE) as? LocationManager ?: return true
        return LocationManagerCompat.isLocationEnabled(lm)
    }

    private fun canShowLocationRationale(): Boolean {
        return ActivityCompat.shouldShowRequestPermissionRationale(
            this,
            Manifest.permission.ACCESS_FINE_LOCATION,
        ) || ActivityCompat.shouldShowRequestPermissionRationale(
            this,
            Manifest.permission.ACCESS_COARSE_LOCATION,
        )
    }

    private fun requestLocationPermissions(fromUserAction: Boolean) {
        hasRequestedInitialLocationPermission = true
        lastPermissionRequestFromUser = fromUserAction
        permissionLauncher.launch(
            arrayOf(
                Manifest.permission.ACCESS_FINE_LOCATION,
                Manifest.permission.ACCESS_COARSE_LOCATION,
            ),
        )
    }

    private fun openAppLocationSettings() {
        val intent = Intent(
            Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
            Uri.fromParts("package", packageName, null),
        )
        runCatching { startActivity(intent) }
    }

    private fun openSystemLocationSettings() {
        val intent = Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS)
        runCatching { startActivity(intent) }
    }

    companion object {
        private const val KEY_INITIAL_PERMISSION_REQUESTED = "key_initial_permission_requested"
        private const val KEY_LAST_PERMISSION_FROM_USER = "key_last_permission_from_user"
        private const val KEY_MOVE_TO_USER_ON_NEXT_FIX = "key_move_to_user_on_next_fix"
    }
}
