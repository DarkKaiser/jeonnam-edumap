package com.darkkaiser.jeonnamedumap

import android.Manifest
import android.annotation.SuppressLint
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Bundle
import android.os.Looper
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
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
import androidx.compose.runtime.setValue
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.darkkaiser.jeonnamedumap.domain.model.AppThemeMode
import com.darkkaiser.jeonnamedumap.ui.main.MainMapViewModel
import com.darkkaiser.jeonnamedumap.ui.main.MainScreen
import com.darkkaiser.jeonnamedumap.ui.theme.JeonnamEduMapTheme
import com.google.android.gms.location.FusedLocationProviderClient
import com.google.android.gms.location.LocationCallback
import com.google.android.gms.location.LocationRequest
import com.google.android.gms.location.LocationResult
import com.google.android.gms.location.LocationServices
import com.google.android.gms.location.Priority
import dagger.hilt.android.AndroidEntryPoint

@AndroidEntryPoint
class MainActivity : ComponentActivity() {

    private val viewModel: MainMapViewModel by viewModels()
    private lateinit var fusedLocationClient: FusedLocationProviderClient
    private var hasLocationPermission by mutableStateOf(false)
    private var showLocationSettingsDialog by mutableStateOf(false)
    private var locationUpdatesActive = false
    private var hasRequestedInitialLocationPermission = false
    private var lastPermissionRequestFromUser = false

    private val locationCallback = object : LocationCallback() {
        override fun onLocationResult(result: LocationResult) {
            val location = result.lastLocation ?: return
            viewModel.onUserLocationUpdated(location.latitude, location.longitude)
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
            startLocationUpdates()
        } else if (fromUser && !canShowLocationRationale()) {
            // '다시 묻지 않음(영구 거부)' 상태에서는 앱 설정 이동 안내 다이얼로그를 표시한다.
            showLocationSettingsDialog = true
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()

        fusedLocationClient = LocationServices.getFusedLocationProviderClient(this)
        hasLocationPermission = checkLocationPermission()

        setContent {
            val uiState by viewModel.uiState.collectAsStateWithLifecycle()
            val systemDark = isSystemInDarkTheme()
            val darkTheme = when (uiState.appThemeMode) {
                AppThemeMode.SYSTEM -> systemDark
                AppThemeMode.LIGHT -> false
                AppThemeMode.DARK -> true
            }

            SideEffect {
                val controller = WindowInsetsControllerCompat(window, window.decorView)
                val useLightBarIcons = !uiState.isSplashVisible && !darkTheme
                controller.isAppearanceLightStatusBars = useLightBarIcons
                controller.isAppearanceLightNavigationBars = useLightBarIcons
            }

            LaunchedEffect(uiState.isSplashVisible) {
                if (!uiState.isSplashVisible && !hasLocationPermission && !hasRequestedInitialLocationPermission) {
                    hasRequestedInitialLocationPermission = true
                    requestLocationPermissions(fromUserAction = false)
                }
            }

            JeonnamEduMapTheme(darkTheme = darkTheme) {
                MainScreen(
                    viewModel = viewModel,
                    hasLocationPermission = hasLocationPermission,
                    onRequestLocationPermission = { requestLocationPermissions(fromUserAction = true) },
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
            }
        }
    }

    override fun onStart() {
        super.onStart()
        hasLocationPermission = checkLocationPermission()
        if (hasLocationPermission) {
            startLocationUpdates()
        }
    }

    override fun onStop() {
        super.onStop()
        stopLocationUpdates()
    }

    @SuppressLint("MissingPermission")
    private fun startLocationUpdates() {
        if (!hasLocationPermission || locationUpdatesActive) return
        locationUpdatesActive = true

        fusedLocationClient.lastLocation.addOnSuccessListener { location ->
            if (location != null) {
                viewModel.onUserLocationUpdated(location.latitude, location.longitude)
            }
        }

        val request = LocationRequest.Builder(Priority.PRIORITY_BALANCED_POWER_ACCURACY, 15_000L)
            .setMinUpdateIntervalMillis(5_000L)
            .setMinUpdateDistanceMeters(25f)
            .build()
        fusedLocationClient.requestLocationUpdates(request, locationCallback, Looper.getMainLooper())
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
        if (fromUserAction && hasRequestedInitialLocationPermission && !canShowLocationRationale()) {
            showLocationSettingsDialog = true
            return
        }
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
}
