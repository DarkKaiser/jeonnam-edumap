package com.darkkaiser.jeonnamedumap.domain.util

import com.darkkaiser.jeonnamedumap.domain.model.MapDisplayMode
import com.darkkaiser.jeonnamedumap.domain.model.Store
import com.darkkaiser.jeonnamedumap.domain.model.StoreCategory
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ZoomDisplayPolicyTest {

    @Test
    fun `줌 레벨에 따라 3단계 표시 모드가 정확히 전환된다`() {
        assertEquals(MapDisplayMode.SIGUNGU_BADGE, ZoomDisplayPolicy.resolveDisplayMode(9.5, 20))
        assertEquals(MapDisplayMode.SIGUNGU_BADGE, ZoomDisplayPolicy.resolveDisplayMode(10.99, 20))
        assertEquals(MapDisplayMode.CLUSTER, ZoomDisplayPolicy.resolveDisplayMode(11.0, 20))
        assertEquals(MapDisplayMode.CLUSTER, ZoomDisplayPolicy.resolveDisplayMode(15.5, 20))
        assertEquals(MapDisplayMode.CLUSTER, ZoomDisplayPolicy.resolveDisplayMode(16.49, 20))
        assertEquals(MapDisplayMode.INDIVIDUAL_PIN, ZoomDisplayPolicy.resolveDisplayMode(16.5, 20))
        assertEquals(
            MapDisplayMode.INDIVIDUAL_PIN,
            ZoomDisplayPolicy.resolveDisplayMode(17.0, ZoomDisplayPolicy.INDIVIDUAL_PIN_OVERCROWD_LIMIT),
        )
    }

    @Test
    fun `개별 핀 줌에서도 그룹 수가 임계치 초과 시 클러스터 모드로 안전 폴백한다`() {
        assertEquals(
            MapDisplayMode.CLUSTER,
            ZoomDisplayPolicy.resolveDisplayMode(17.0, ZoomDisplayPolicy.INDIVIDUAL_PIN_OVERCROWD_LIMIT + 1),
        )
    }

    @Test
    fun `동일 좌표 매장은 하나로 묶고 좌표 미정 매장은 제외한다`() {
        val stores = listOf(
            sampleStore("s1", "서점", 34.816501, 126.463401),
            sampleStore("s2", "피아노학원", 34.816504, 126.463402),
            sampleStore("s3", "단독매장", 34.82000, 126.47000),
            sampleStore("s4", "온라인예매처", null, null),
        )

        val groups = ZoomDisplayPolicy.groupByCoordinate(stores)
        assertEquals(2, groups.size)

        val multi = groups.first { it.isMultiStore }
        assertEquals(2, multi.stores.size)
        assertEquals(listOf("s1", "s2"), multi.stores.map { it.id })

        val single = groups.first { !it.isMultiStore }
        assertFalse(single.isMultiStore)
        assertTrue(single.primaryStore.id == "s3")
    }

    private fun sampleStore(id: String, name: String, lat: Double?, lng: Double?) = Store(
        id = id,
        sourceSeqNo = 1,
        name = name,
        category = StoreCategory.EDUCATION,
        rawCategory = "서점",
        sigungu = "무안군",
        address = "전남광주통합특별시 무안군 남악로 10",
        phone = null,
        latitude = lat,
        longitude = lng,
    )
}
