package com.darkkaiser.jeonnamedumap.domain.util

import com.darkkaiser.jeonnamedumap.domain.model.Store
import kotlin.math.cos
import kotlin.math.floor
import kotlin.math.hypot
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
 * 카카오맵 SDK v2 중거리 줌(CLUSTER 모드)용 화면 거리 기반 공간 해시 클러스터러.
 * 단순 격자 경계 양옆에 있는 근접 매장·클러스터가 겹쳐 보이지 않도록
 * 인접 3×3 셀을 탐색해 화면상 최소 간격([MERGE_DISTANCE_DP]) 이내 항목을 병합한다.
 */
object StoreClusterer {
    private const val MERGE_DISTANCE_DP = 52.0
    private val COS_JEONNAM_LAT = cos(Math.toRadians(34.8))

    private class MutableCluster(
        val id: String,
        val row: Long,
        val col: Long,
        var sumLat: Double,
        var sumLng: Double,
        val stores: MutableList<Store>,
    ) {
        val avgLat: Double get() = sumLat / stores.size
        val avgLng: Double get() = sumLng / stores.size
    }

    fun cluster(
        stores: List<Store>,
        zoom: Double,
    ): List<ClusterItem> {
        val geocoded = stores.filter { it.latitude != null && it.longitude != null }
        if (geocoded.isEmpty()) return emptyList()

        val clampedZoom = zoom.coerceIn(7.0, 19.0)
        val degLngPerDp = 360.0 / (256.0 * 2.0.pow(clampedZoom))
        val lngThreshold = degLngPerDp * MERGE_DISTANCE_DP
        val latThreshold = lngThreshold * COS_JEONNAM_LAT

        // 1단계: 화면 거리 단위의 공간 해시 버킷으로 1차 집약
        val cellCoords = LinkedHashMap<Pair<Long, Long>, MutableList<Store>>()
        for (store in geocoded) {
            val lat = store.latitude!!
            val lng = store.longitude!!
            val row = floor(lat / latThreshold).toLong()
            val col = floor(lng / lngThreshold).toLong()
            cellCoords.getOrPut(row to col) { mutableListOf() }.add(store)
        }

        val initialClusters = cellCoords.entries
            .map { (coord, list) ->
                val (row, col) = coord
                MutableCluster(
                    id = "$row:$col",
                    row = row,
                    col = col,
                    sumLat = list.sumOf { it.latitude!! },
                    sumLng = list.sumOf { it.longitude!! },
                    stores = list,
                )
            }
            // 큰 밀집 버킷을 먼저 중심점으로 확정해 경계 겹침 흡수 시 체이닝을 방지한다.
            .sortedWith(
                compareByDescending<MutableCluster> { it.stores.size }
                    .thenBy { it.row }
                    .thenBy { it.col },
            )

        // 2단계: 인접 3×3 셀 내 이미 확정된 클러스터와 화면 거리가 MERGE_DISTANCE_DP 미만이면 병합
        val accepted = ArrayList<MutableCluster>(initialClusters.size)
        val acceptedByCell = HashMap<Pair<Long, Long>, MutableList<MutableCluster>>()

        for (candidate in initialClusters) {
            var nearestTarget: MutableCluster? = null
            var nearestNormDist = 1.0

            val cLat = candidate.avgLat
            val cLng = candidate.avgLng

            for (dr in -1L..1L) {
                for (dc in -1L..1L) {
                    val neighbors = acceptedByCell[(candidate.row + dr) to (candidate.col + dc)] ?: continue
                    for (neighbor in neighbors) {
                        val dLat = (cLat - neighbor.avgLat) / latThreshold
                        val dLng = (cLng - neighbor.avgLng) / lngThreshold
                        val normDist = hypot(dLat, dLng)
                        if (normDist < nearestNormDist) {
                            nearestNormDist = normDist
                            nearestTarget = neighbor
                        }
                    }
                }
            }

            if (nearestTarget != null) {
                nearestTarget.sumLat += candidate.sumLat
                nearestTarget.sumLng += candidate.sumLng
                nearestTarget.stores.addAll(candidate.stores)
            } else {
                accepted.add(candidate)
                acceptedByCell.getOrPut(candidate.row to candidate.col) { mutableListOf() }.add(candidate)
            }
        }

        return accepted.map { cluster ->
            if (cluster.stores.size == 1) {
                ClusterItem.Single(cluster.stores.first())
            } else {
                ClusterItem.Cluster(
                    id = cluster.id,
                    latitude = cluster.avgLat,
                    longitude = cluster.avgLng,
                    count = cluster.stores.size,
                    stores = cluster.stores,
                )
            }
        }
    }
}
