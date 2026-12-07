package com.darkkaiser.jeonnamedumap.domain.util

import com.darkkaiser.jeonnamedumap.domain.model.Store
import kotlin.math.floor
import kotlin.math.pow

sealed interface ClusterItem {
    data class Cluster(
        val id: String,
        val latitude: Double,
        val longitude: Double,
        val count: Int,
        val stores: List<Store>,
    ) : ClusterItem

    data class Single(
        val store: Store,
    ) : ClusterItem
}

/**
 * 카카오맵 SDK v2 중거리 줌(CLUSTER 모드)용 고속 격자(Grid) 클러스터러.
 */
object StoreClusterer {

    fun cluster(
        stores: List<Store>,
        zoom: Double,
    ): List<ClusterItem> {
        val geocoded = stores.filter { it.latitude != null && it.longitude != null }
        if (geocoded.isEmpty()) return emptyList()

        // 줌 레벨별 동적 셀 크기 (zoom=12: ~0.04도, zoom=14: ~0.01도, zoom=16: ~0.0025도, zoom=17: ~0.00125도)
        val cellSize = 0.0025 * 2.0.pow((16.0 - zoom).coerceIn(-1.0, 7.0))
        val buckets = LinkedHashMap<String, MutableList<Store>>()

        for (store in geocoded) {
            val lat = store.latitude!!
            val lng = store.longitude!!
            val row = floor(lat / cellSize).toLong()
            val col = floor(lng / cellSize).toLong()
            val key = "$row:$col"
            buckets.getOrPut(key) { mutableListOf() }.add(store)
        }

        return buckets.entries.map { (key, list) ->
            if (list.size == 1) {
                ClusterItem.Single(list.first())
            } else {
                val avgLat = list.sumOf { it.latitude!! } / list.size
                val avgLng = list.sumOf { it.longitude!! } / list.size
                ClusterItem.Cluster(
                    id = key,
                    latitude = avgLat,
                    longitude = avgLng,
                    count = list.size,
                    stores = list,
                )
            }
        }
    }
}
