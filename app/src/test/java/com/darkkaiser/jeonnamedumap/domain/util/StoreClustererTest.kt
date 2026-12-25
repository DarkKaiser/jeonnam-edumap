package com.darkkaiser.jeonnamedumap.domain.util

import com.darkkaiser.jeonnamedumap.domain.model.Store
import com.darkkaiser.jeonnamedumap.domain.model.StoreCategory
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class StoreClustererTest {

    @Test
    fun `가까운 매장들은 중거리 줌에서 하나의 클러스터로 묶이고 먼 매장은 단독 핀으로 남는다`() {
        val stores = listOf(
            sampleStore("s1", 34.7604, 127.6622),
            sampleStore("s2", 34.7608, 127.6626),
            sampleStore("s3", 34.9506, 127.4872),
            sampleStore("s4", null, null),
        )

        val result = StoreClusterer.cluster(stores, zoom = 12.0)

        assertEquals(2, result.size)
        val cluster = result.filterIsInstance<ClusterItem.Cluster>().single()
        val single = result.filterIsInstance<ClusterItem.Single>().single()
        assertEquals(2, cluster.count)
        assertEquals("s3", single.store.id)
    }

    @Test
    fun `격자 경계 바로 양옆에 위치한 근접 매장도 겹치지 않도록 하나의 클러스터로 병합된다`() {
        // zoom = 16 기준 화면 거리 52dp 임계치(~0.00092도 위도, ~0.00112도 경도)
        // 정수 배수 격자 경계 양쪽에 약 0.0001도(~10m) 떨어져 배치해도 하나로 병합되어야 한다.
        val zoom = 16.0
        val degLngPerDp = 360.0 / (256.0 * Math.pow(2.0, zoom))
        val lngThreshold = degLngPerDp * 52.0
        val latThreshold = lngThreshold * kotlin.math.cos(Math.toRadians(34.8))
        val boundaryLat = kotlin.math.floor(34.8 / latThreshold) * latThreshold
        val boundaryLng = kotlin.math.floor(126.46 / lngThreshold) * lngThreshold

        val stores = listOf(
            sampleStore("left", boundaryLat - 0.00005, boundaryLng - 0.00005),
            sampleStore("right", boundaryLat + 0.00005, boundaryLng + 0.00005),
        )

        val result = StoreClusterer.cluster(stores, zoom = zoom)

        assertEquals(1, result.size)
        val cluster = result.filterIsInstance<ClusterItem.Cluster>().single()
        assertEquals(2, cluster.count)
    }

    @Test
    fun `좌표가 없는 매장만 있으면 빈 리스트를 반환한다`() {
        val stores = listOf(sampleStore("u1", null, null))
        assertTrue(StoreClusterer.cluster(stores, zoom = 13.0).isEmpty())
    }

    private fun sampleStore(id: String, lat: Double?, lng: Double?): Store = Store(
        id = id,
        sourceSeqNo = 1,
        name = "테스트매장-$id",
        category = StoreCategory.EDUCATION,
        rawCategory = "서점",
        sigungu = "여수시",
        address = "전남광주통합특별시 여수시 중앙로 1",
        phone = null,
        latitude = lat,
        longitude = lng,
        isBookmarked = false,
        distanceMeters = null,
    )
}
