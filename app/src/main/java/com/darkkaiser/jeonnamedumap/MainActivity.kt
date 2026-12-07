package com.darkkaiser.jeonnamedumap

import android.Manifest
import android.annotation.SuppressLint
import android.content.pm.PackageManager
import android.os.Bundle
import android.os.Looper
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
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
    private var locationUpdatesActive = false
    private var hasRequestedInitialLocationPermission = false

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
        if (granted) {
            startLocationUpdates()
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
                    requestLocationPermissions()
                }
            }

            JeonnamEduMapTheme(darkTheme = darkTheme) {
                MainScreen(
                    viewModel = viewModel,
                    hasLocationPermission = hasLocationPermission,
                    onRequestLocationPermission = ::requestLocationPermissions,
                )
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

    private fun requestLocationPermissions() {
        permissionLauncher.launch(
            arrayOf(
                Manifest.permission.ACCESS_FINE_LOCATION,
                Manifest.permission.ACCESS_COARSE_LOCATION,
            ),
        )
    }
}
