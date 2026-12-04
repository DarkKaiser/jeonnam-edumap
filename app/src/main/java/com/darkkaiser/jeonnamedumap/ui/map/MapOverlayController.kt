package com.darkkaiser.jeonnamedumap.ui.map

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import com.darkkaiser.jeonnamedumap.domain.model.MapDisplayMode
import com.darkkaiser.jeonnamedumap.domain.model.SameLocationGroup
import com.darkkaiser.jeonnamedumap.domain.model.SigunguAggregate
import com.darkkaiser.jeonnamedumap.domain.model.Store
import com.darkkaiser.jeonnamedumap.domain.model.StoreCategory
import com.naver.maps.geometry.LatLng
import com.naver.maps.map.CameraAnimation
import com.naver.maps.map.CameraUpdate
import com.naver.maps.map.NaverMap
import com.naver.maps.map.clustering.ClusterMarkerInfo
import com.naver.maps.map.clustering.Clusterer
import com.naver.maps.map.clustering.ClusteringKey
import com.naver.maps.map.clustering.DefaultClusterMarkerUpdater
import com.naver.maps.map.clustering.DefaultLeafMarkerUpdater
import com.naver.maps.map.clustering.LeafMarkerInfo
import com.naver.maps.map.overlay.Marker
import com.naver.maps.map.overlay.OverlayImage

class StoreClusterKey(
    val storeId: String,
    private val latLng: LatLng,
) : ClusteringKey {
    override fun getPosition(): LatLng = latLng

    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (other !is StoreClusterKey) return false
        return storeId == other.storeId
    }

    override fun hashCode(): Int = storeId.hashCode()
}

/**
 * 줌 레벨 3단계(시·군 배지 -> 네이티브 클러스터 -> 개별/동일 건물 묶음 핀) 오버레이 렌더링 컨트롤러.
 */
class MapOverlayController(
    private val context: Context,
    private val onSigunguClicked: (SigunguAggregate) -> Unit,
    private val onStoreClicked: (Store) -> Unit,
    private val onBuildingGroupClicked: (SameLocationGroup) -> Unit,
) {
    private val density = context.resources.displayMetrics.density
    private val activeMarkers = mutableListOf<Marker>()
    private var clusterer: Clusterer<StoreClusterKey>? = null

    private val sigunguBadgeCache = HashMap<String, OverlayImage>()
    private val clusterIconCache = HashMap<Int, OverlayImage>()
    private val pinIconCache = HashMap<StoreCategory, OverlayImage>()
    private val multiPinIconCache = HashMap<Int, OverlayImage>()

    private var lastRenderSignature: String = ""

    fun render(
        naverMap: NaverMap,
        displayMode: MapDisplayMode,
        sigunguCounts: List<SigunguAggregate>,
        storesInBounds: List<Store>,
        coordinateGroups: List<SameLocationGroup>,
    ) {
        val signature = buildSignature(displayMode, sigunguCounts, storesInBounds, coordinateGroups)
        if (signature == lastRenderSignature) return
        lastRenderSignature = signature

        clearOverlays()

        when (displayMode) {
            MapDisplayMode.SIGUNGU_BADGE -> renderSigunguBadges(naverMap, sigunguCounts)
            MapDisplayMode.CLUSTER -> renderCluster(naverMap, storesInBounds)
            MapDisplayMode.INDIVIDUAL_PIN -> renderIndividualAndBuildingPins(naverMap, coordinateGroups)
        }
    }

    fun clear() {
        clearOverlays()
        lastRenderSignature = ""
    }

    private fun clearOverlays() {
        activeMarkers.forEach { it.map = null }
        activeMarkers.clear()
        clusterer?.map = null
        clusterer?.clear()
    }

    private fun renderSigunguBadges(
        naverMap: NaverMap,
        sigunguCounts: List<SigunguAggregate>,
    ) {
        sigunguCounts.forEach { agg ->
            val marker = Marker().apply {
                position = LatLng(agg.centerLat, agg.centerLng)
                icon = getOrCreateSigunguBadge(agg.sigungu, agg.count)
                zIndex = 20
                setOnClickListener {
                    onSigunguClicked(agg)
                    true
                }
                map = naverMap
            }
            activeMarkers += marker
        }
    }

    private fun renderCluster(
        naverMap: NaverMap,
        stores: List<Store>,
    ) {
        val geocoded = stores.filter { it.latitude != null && it.longitude != null }
        if (geocoded.isEmpty()) return

        val manager = clusterer ?: Clusterer.Builder<StoreClusterKey>()
            .minZoom(5)
            .maxZoom(16)
            .screenDistance(68.0)
            .clusterMarkerUpdater(
                object : DefaultClusterMarkerUpdater() {
                    override fun updateClusterMarker(info: ClusterMarkerInfo, marker: Marker) {
                        marker.icon = getOrCreateClusterBadge(info.size)
                        marker.captionText = ""
                        marker.zIndex = 15
                        marker.setOnClickListener {
                            val nextZoom = (naverMap.cameraPosition.zoom + 2.0).coerceAtMost(15.5)
                            naverMap.moveCamera(
                                CameraUpdate.scrollAndZoomTo(info.position, nextZoom)
                                    .animate(CameraAnimation.Easing),
                            )
                            true
                        }
                    }
                },
            )
            .leafMarkerUpdater(
                object : DefaultLeafMarkerUpdater() {
                    override fun updateLeafMarker(info: LeafMarkerInfo, marker: Marker) {
                        val store = info.tag as? Store ?: return
                        marker.icon = getOrCreateCategoryPin(store.category)
                        marker.captionText = store.name
                        marker.captionTextSize = 11f
                        marker.captionHaloColor = Color.WHITE
                        marker.zIndex = 10
                        marker.setOnClickListener {
                            onStoreClicked(store)
                            true
                        }
                    }
                },
            )
            .build()
            .also { clusterer = it }

        val keyTagMap = HashMap<StoreClusterKey, Any?>(geocoded.size)
        for (store in geocoded) {
            val key = StoreClusterKey(
                storeId = store.id,
                latLng = LatLng(store.latitude!!, store.longitude!!),
            )
            keyTagMap[key] = store
        }
        manager.addAll(keyTagMap)
        manager.map = naverMap
    }

    private fun renderIndividualAndBuildingPins(
        naverMap: NaverMap,
        coordinateGroups: List<SameLocationGroup>,
    ) {
        coordinateGroups.forEach { group ->
            val marker = Marker().apply {
                position = LatLng(group.latitude, group.longitude)
                if (group.isMultiStore) {
                    icon = getOrCreateMultiStorePin(group.stores.size)
                    captionText = "${group.primaryStore.name} 외 ${group.stores.size - 1}곳"
                    zIndex = 25
                    setOnClickListener {
                        onBuildingGroupClicked(group)
                        true
                    }
                } else {
                    val store = group.primaryStore
                    icon = getOrCreateCategoryPin(store.category)
                    captionText = store.name
                    zIndex = 10
                    setOnClickListener {
                        onStoreClicked(store)
                        true
                    }
                }
                captionTextSize = 11.5f
                captionHaloColor = Color.WHITE
                isHideCollidedCaptions = true
                map = naverMap
            }
            activeMarkers += marker
        }
    }

    private fun getOrCreateSigunguBadge(sigungu: String, count: Int): OverlayImage {
        val label = "$sigungu $count"
        return sigunguBadgeCache.getOrPut(label) {
            val textPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                color = Color.WHITE
                textSize = 12.5f * density
                typeface = Typeface.create(Typeface.DEFAULT, Typeface.BOLD)
            }
            val textWidth = textPaint.measureText(label)
            val padH = 12f * density
            val padV = 7f * density
            val width = (textWidth + padH * 2).toInt().coerceAtLeast((64 * density).toInt())
            val height = (textPaint.textSize + padV * 2).toInt()

            val bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
            val canvas = Canvas(bitmap)
            val rect = RectF(1f, 1f, width - 1f, height - 1f)

            val bgPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                color = Color.parseColor("#1D4ED8")
                style = Paint.Style.FILL
            }
            val strokePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                color = Color.WHITE
                style = Paint.Style.STROKE
                strokeWidth = 2f * density
            }
            val radius = height / 2f
            canvas.drawRoundRect(rect, radius, radius, bgPaint)
            canvas.drawRoundRect(rect, radius, radius, strokePaint)

            val baseline = height / 2f - (textPaint.descent() + textPaint.ascent()) / 2f
            canvas.drawText(label, (width - textWidth) / 2f, baseline, textPaint)
            OverlayImage.fromBitmap(bitmap)
        }
    }

    private fun getOrCreateClusterBadge(size: Int): OverlayImage {
        return clusterIconCache.getOrPut(size) {
            val diameterDp = when {
                size >= 100 -> 48f
                size >= 20 -> 42f
                else -> 36f
            }
            val bgColor = when {
                size >= 100 -> Color.parseColor("#1E3A8A")
                size >= 20 -> Color.parseColor("#1D4ED8")
                else -> Color.parseColor("#0D9488")
            }
            val px = (diameterDp * density).toInt()
            val bitmap = Bitmap.createBitmap(px, px, Bitmap.Config.ARGB_8888)
            val canvas = Canvas(bitmap)
            val center = px / 2f

            val bgPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = bgColor }
            val borderPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                color = Color.WHITE
                style = Paint.Style.STROKE
                strokeWidth = 2.5f * density
            }
            canvas.drawCircle(center, center, center - 2f * density, bgPaint)
            canvas.drawCircle(center, center, center - 2f * density, borderPaint)

            val label = if (size > 999) "999+" else size.toString()
            val textPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                color = Color.WHITE
                textSize = 13f * density
                typeface = Typeface.create(Typeface.DEFAULT, Typeface.BOLD)
                textAlign = Paint.Align.CENTER
            }
            val baseline = center - (textPaint.descent() + textPaint.ascent()) / 2f
            canvas.drawText(label, center, baseline, textPaint)
            OverlayImage.fromBitmap(bitmap)
        }
    }

    private fun getOrCreateCategoryPin(category: StoreCategory): OverlayImage {
        return pinIconCache.getOrPut(category) {
            val width = (28f * density).toInt()
            val height = (34f * density).toInt()
            val bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
            val canvas = Canvas(bitmap)
            val cx = width / 2f
            val r = 11f * density
            val cy = r + 2f * density

            val pinPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                color = category.colorArgb.toInt()
            }
            val borderPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                color = Color.WHITE
                style = Paint.Style.STROKE
                strokeWidth = 2f * density
            }
            val innerDot = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.WHITE }

            // 하단 포인터 삼각형
            val pointerPath = android.graphics.Path().apply {
                moveTo(cx - r * 0.55f, cy + r * 0.65f)
                lineTo(cx + r * 0.55f, cy + r * 0.65f)
                lineTo(cx, height - 2f * density)
                close()
            }
            canvas.drawPath(pointerPath, pinPaint)
            canvas.drawCircle(cx, cy, r, pinPaint)
            canvas.drawCircle(cx, cy, r, borderPaint)
            canvas.drawCircle(cx, cy, r * 0.36f, innerDot)
            OverlayImage.fromBitmap(bitmap)
        }
    }

    private fun getOrCreateMultiStorePin(count: Int): OverlayImage {
        return multiPinIconCache.getOrPut(count) {
            val label = "${count}곳"
            val textPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                color = Color.WHITE
                textSize = 12f * density
                typeface = Typeface.create(Typeface.DEFAULT, Typeface.BOLD)
            }
            val textW = textPaint.measureText(label)
            val width = (textW + 18f * density).toInt().coerceAtLeast((42f * density).toInt())
            val height = (28f * density).toInt()

            val bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
            val canvas = Canvas(bitmap)
            val rect = RectF(1.5f, 1.5f, width - 1.5f, height - 1.5f)
            val bgPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                color = Color.parseColor("#0F766E")
            }
            val strokePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                color = Color.WHITE
                style = Paint.Style.STROKE
                strokeWidth = 2f * density
            }
            canvas.drawRoundRect(rect, height / 2f, height / 2f, bgPaint)
            canvas.drawRoundRect(rect, height / 2f, height / 2f, strokePaint)

            val baseline = height / 2f - (textPaint.descent() + textPaint.ascent()) / 2f
            canvas.drawText(label, (width - textW) / 2f, baseline, textPaint)
            OverlayImage.fromBitmap(bitmap)
        }
    }

    private fun buildSignature(
        mode: MapDisplayMode,
        sigungus: List<SigunguAggregate>,
        stores: List<Store>,
        groups: List<SameLocationGroup>,
    ): String {
        return when (mode) {
            MapDisplayMode.SIGUNGU_BADGE ->
                "S:${sigungus.joinToString("|") { "${it.sigungu}:${it.count}" }}"
            MapDisplayMode.CLUSTER ->
                "C:${stores.size}:${stores.take(20).joinToString(",") { it.id }}"
            MapDisplayMode.INDIVIDUAL_PIN ->
                "I:${groups.size}:${groups.take(30).joinToString(",") { "${it.key}:${it.stores.size}" }}"
        }
    }
}
