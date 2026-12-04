package com.darkkaiser.jeonnamedumap.domain.util

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class DistanceCalculatorTest {

    @Test
    fun `여수시와 순천시 중심 간 거리를 현실 범위로 계산한다`() {
        val meters = DistanceCalculator.distanceMeters(
            fromLat = 34.7604,
            fromLng = 127.6622,
            toLat = 34.9506,
            toLng = 127.4872,
        )
        // 약 26.5km 내외
        assertTrue("계산된 거리: $meters", meters in 24_000.0..29_000.0)
    }

    @Test
    fun `좌표가 null이면 null을 안전하게 반환한다`() {
        assertNull(DistanceCalculator.distanceMetersOrNull(34.8, 126.4, null, null))
        assertNull(DistanceCalculator.distanceMetersOrNull(null, null, 34.8, 126.4))
    }

    @Test
    fun `거리 포맷팅이 m와 km 단위로 올바르게 출력된다`() {
        assertEquals("350m", DistanceCalculator.formatDistance(350.4))
        assertEquals("1.4km", DistanceCalculator.formatDistance(1420.0))
        assertNull(DistanceCalculator.formatDistance(null))
        assertNull(DistanceCalculator.formatDistance(-10.0))
    }
}
