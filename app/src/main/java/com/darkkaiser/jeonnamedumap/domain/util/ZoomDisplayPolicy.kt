package com.darkkaiser.jeonnamedumap.domain.util

import com.darkkaiser.jeonnamedumap.domain.model.MapDisplayMode
import com.darkkaiser.jeonnamedumap.domain.model.SameLocationGroup
import com.darkkaiser.jeonnamedumap.domain.model.Store
import java.util.Locale

object ZoomDisplayPolicy {
    const val SIGUNGU_MAX_ZOOM = 11.0
    const val CLUSTER_MAX_ZOOM = 16.5
    const val INDIVIDUAL_PIN_OVERCROWD_LIMIT = 35

    /**
     * 줌 레벨과 화면 내 좌표 그룹 수에 따라 3단계 표시 모드를 결정한다.
     * - zoom < 11.0: 광역 시·군 개수 배지
     * - 11.0 <= zoom < 16.5: 영역별 개수 원(클러스터) 표시 (사용처 이름 겹침 방지)
     * - zoom >= 16.5: 충분히 확대된 상태에서 개별/건물 묶음 핀 + 이름 표시
     *   (단, 그룹 수가 임계치 초과 시 클러스터 원으로 안전 폴백)
     */
    fun resolveDisplayMode(
        zoom: Double,
        visibleGroupCount: Int,
    ): MapDisplayMode {
        return when {
            zoom < SIGUNGU_MAX_ZOOM -> MapDisplayMode.SIGUNGU_BADGE
            zoom < CLUSTER_MAX_ZOOM -> MapDisplayMode.CLUSTER
            visibleGroupCount > INDIVIDUAL_PIN_OVERCROWD_LIMIT -> MapDisplayMode.CLUSTER
            else -> MapDisplayMode.INDIVIDUAL_PIN
        }
    }

    /**
     * 소수점 5자리(약 1m 반경) 기준으로 같은 건물/동일 좌표에 등록된 사용처들을 묶는다.
     * 좌표가 없는(latitude == null || longitude == null) 사용처는 지도 핀 대상에서 제외한다.
     */
    fun groupByCoordinate(stores: List<Store>): List<SameLocationGroup> {
        val grouped = LinkedHashMap<String, MutableList<Store>>()
        for (store in stores) {
            val lat = store.latitude ?: continue
            val lng = store.longitude ?: continue
            val key = String.format(Locale.US, "%.5f,%.5f", lat, lng)
            grouped.getOrPut(key) { mutableListOf() }.add(store)
        }
        return grouped.map { (key, list) ->
            val first = list.first()
            SameLocationGroup(
                key = key,
                latitude = first.latitude!!,
                longitude = first.longitude!!,
                stores = list,
            )
        }
    }
}
