package com.darkkaiser.jeonnamedumap.domain.util

import java.util.Locale
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.pow
import kotlin.math.sin
import kotlin.math.sqrt

object DistanceCalculator {
    private const val EARTH_RADIUS_METERS = 6_371_000.0

    fun distanceMeters(
        fromLat: Double,
        fromLng: Double,
        toLat: Double,
        toLng: Double,
    ): Double {
        val dLat = Math.toRadians(toLat - fromLat)
        val dLng = Math.toRadians(toLng - fromLng)
        val lat1 = Math.toRadians(fromLat)
        val lat2 = Math.toRadians(toLat)

        val a = sin(dLat / 2).pow(2) +
            cos(lat1) * cos(lat2) * sin(dLng / 2).pow(2)
        val c = 2 * atan2(sqrt(a), sqrt(1 - a))
        return EARTH_RADIUS_METERS * c
    }

    fun distanceMetersOrNull(
        fromLat: Double?,
        fromLng: Double?,
        toLat: Double?,
        toLng: Double?,
    ): Double? {
        if (fromLat == null || fromLng == null || toLat == null || toLng == null) {
            return null
        }
        return distanceMeters(fromLat, fromLng, toLat, toLng)
    }

    fun formatDistance(meters: Double?): String? {
        if (meters == null || meters.isNaN() || meters < 0.0) return null
        return if (meters < 1_000.0) {
            "${meters.toInt()}m"
        } else {
            String.format(Locale.US, "%.1fkm", meters / 1_000.0)
        }
    }
}
