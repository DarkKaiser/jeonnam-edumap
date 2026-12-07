package com.darkkaiser.jeonnamedumap.ui.map

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import com.darkkaiser.jeonnamedumap.domain.model.LatLngPoint
import com.darkkaiser.jeonnamedumap.domain.model.MapDisplayMode
import com.darkkaiser.jeonnamedumap.domain.model.SameLocationGroup
import com.darkkaiser.jeonnamedumap.domain.model.SigunguAggregate
import com.darkkaiser.jeonnamedumap.domain.model.Store
import com.darkkaiser.jeonnamedumap.domain.model.StoreCategory
import com.darkkaiser.jeonnamedumap.domain.util.ClusterItem
import com.darkkaiser.jeonnamedumap.domain.util.StoreClusterer
import com.kakao.vectormap.KakaoMap
import com.kakao.vectormap.LatLng
import com.kakao.vectormap.camera.CameraAnimation
import com.kakao.vectormap.camera.CameraUpdateFactory
import com.kakao.vectormap.label.LabelLayer
import com.kakao.vectormap.label.LabelLayerOptions
import com.kakao.vectormap.label.LabelOptions
import com.kakao.vectormap.label.LabelStyle
import com.kakao.vectormap.label.LabelStyles
import com.kakao.vectormap.label.LabelTextBuilder
import com.kakao.vectormap.label.LabelTextStyle

/**
 * 카카오맵 SDK v2 기반 3단계(시·군 배지 -> 격자 클러스터 -> 개별/동일 건물 묶음 핀) 오버레이 렌더링 컨트롤러.
 */
class MapOverlayController(
    private val context: Context,
    private val onSigunguClicked: (SigunguAggregate) -> Unit,
    private val onStoreClicked: (Store) -> Unit,
    private val onBuildingGroupClicked: (SameLocationGroup) -> Unit,
) {
    private val density = context.resources.displayMetrics.density

    private val sigunguStyleCache = HashMap<String, LabelStyles>()
    private val clusterStyleCache = HashMap<Int, LabelStyles>()
    private val pinStyleCache = HashMap<StoreCategory, LabelStyles>()
    private val selectedPinStyleCache = HashMap<StoreCategory, LabelStyles>()
    private val multiPinStyleCache = HashMap<Int, LabelStyles>()
    private var userLocationStyle: LabelStyles? = null

    private var userLocationLayer: LabelLayer? = null
    private var selectedStoreLayer: LabelLayer? = null
    private var lastRenderSignature: String = ""

    fun attachClickListener(kakaoMap: KakaoMap) {
        kakaoMap.setOnLabelClickListener { map, _, label ->
            when (val tag = label.tag) {
                is SigunguAggregate -> {
                    onSigunguClicked(tag)
                    true
                }
                is ClusterItem.Cluster -> {
                    val nextZoom = (map.zoomLevel + 2).coerceAtMost(18)
                    map.moveCamera(
                        CameraUpdateFactory.newCenterPosition(
                            LatLng.from(tag.latitude, tag.longitude),
                            nextZoom,
                        ),
                        CameraAnimation.from(350),
                    )
                    true
                }
                is Store -> {
                    onStoreClicked(tag)
                    true
                }
                is SameLocationGroup -> {
                    onBuildingGroupClicked(tag)
                    true
                }
                else -> false
            }
        }
    }

    fun render(
        kakaoMap: KakaoMap,
        displayMode: MapDisplayMode,
        zoom: Double,
        sigunguCounts: List<SigunguAggregate>,
        storesInBounds: List<Store>,
        coordinateGroups: List<SameLocationGroup>,
    ) {
        val signature = buildSignature(
            displayMode,
            zoom.toInt(),
            sigunguCounts,
            storesInBounds,
            coordinateGroups,
        )
        if (signature == lastRenderSignature) return
        lastRenderSignature = signature

        val layer = kakaoMap.labelManager?.layer ?: return
        layer.removeAll()

        when (displayMode) {
            MapDisplayMode.SIGUNGU_BADGE -> renderSigunguBadges(kakaoMap, layer, sigunguCounts)
            MapDisplayMode.CLUSTER -> renderClusters(kakaoMap, layer, storesInBounds, zoom)
            MapDisplayMode.INDIVIDUAL_PIN -> renderIndividualAndBuildingPins(kakaoMap, layer, coordinateGroups)
        }
    }

    fun renderUserLocation(
        kakaoMap: KakaoMap,
        userLocation: LatLngPoint?,
    ) {
        val labelManager = kakaoMap.labelManager ?: return
        val layer = userLocationLayer ?: labelManager.addLayer(
            LabelLayerOptions.from(USER_LOCATION_LAYER_ID),
        )?.also { userLocationLayer = it } ?: return

        layer.removeAll()
        if (userLocation == null) return

        val styles = getOrCreateUserLocationStyle(kakaoMap) ?: return
        val options = LabelOptions.from(LatLng.from(userLocation.latitude, userLocation.longitude))
            .setStyles(styles)
            .setRank(100)
        layer.addLabel(options)
    }

    fun renderSelectedStore(
        kakaoMap: KakaoMap,
        selectedStore: Store?,
    ) {
        val labelManager = kakaoMap.labelManager ?: return
        val layer = selectedStoreLayer ?: labelManager.addLayer(
            LabelLayerOptions.from(SELECTED_STORE_LAYER_ID),
        )?.also { selectedStoreLayer = it } ?: return

        layer.removeAll()
        val store = selectedStore ?: return
        val lat = store.latitude ?: return
        val lng = store.longitude ?: return

        val styles = getOrCreateSelectedPinStyle(kakaoMap, store.category) ?: return
        val options = LabelOptions.from(LatLng.from(lat, lng))
            .setStyles(styles)
            .setTexts(LabelTextBuilder().setTexts(store.name))
            .setTag(store)
            .setRank(90)
        layer.addLabel(options)
    }

    fun clear() {
        sigunguStyleCache.clear()
        clusterStyleCache.clear()
        pinStyleCache.clear()
        selectedPinStyleCache.clear()
        multiPinStyleCache.clear()
        userLocationStyle = null
        userLocationLayer = null
        selectedStoreLayer = null
        lastRenderSignature = ""
    }

    private fun renderSigunguBadges(
        kakaoMap: KakaoMap,
        layer: LabelLayer,
        sigunguCounts: List<SigunguAggregate>,
    ) {
        for (agg in sigunguCounts) {
            val styles = getOrCreateSigunguBadgeStyle(kakaoMap, agg.sigungu, agg.count) ?: continue
            val options = LabelOptions.from(LatLng.from(agg.centerLat, agg.centerLng))
                .setStyles(styles)
                .setTag(agg)
                .setRank(20)
            layer.addLabel(options)
        }
    }

    private fun renderClusters(
        kakaoMap: KakaoMap,
        layer: LabelLayer,
        stores: List<Store>,
        zoom: Double,
    ) {
        val items = StoreClusterer.cluster(stores, zoom)
        for (item in items) {
            when (item) {
                is ClusterItem.Cluster -> {
                    val styles = getOrCreateClusterStyle(kakaoMap, item.count) ?: continue
                    val options = LabelOptions.from(LatLng.from(item.latitude, item.longitude))
                        .setStyles(styles)
                        .setTag(item)
                        .setRank(15)
                    layer.addLabel(options)
                }
                is ClusterItem.Single -> {
                    val store = item.store
                    val lat = store.latitude ?: continue
                    val lng = store.longitude ?: continue
                    // 충분히 확대되기 전(클러스터 모드)에는 사용처 이름 겹침을 막기 위해 원 안에 개수(1)만 표시한다.
                    val styles = getOrCreateClusterStyle(kakaoMap, 1) ?: continue
                    val options = LabelOptions.from(LatLng.from(lat, lng))
                        .setStyles(styles)
                        .setTag(store)
                        .setRank(12)
                    layer.addLabel(options)
                }
            }
        }
    }

    private fun renderIndividualAndBuildingPins(
        kakaoMap: KakaoMap,
        layer: LabelLayer,
        coordinateGroups: List<SameLocationGroup>,
    ) {
        for (group in coordinateGroups) {
            val pos = LatLng.from(group.latitude, group.longitude)
            if (group.isMultiStore) {
                val styles = getOrCreateMultiStorePinStyle(kakaoMap, group.stores.size) ?: continue
                val options = LabelOptions.from(pos)
                    .setStyles(styles)
                    .setTexts(
                        LabelTextBuilder().setTexts(
                            "${group.primaryStore.name} 외 ${group.stores.size - 1}곳",
                        ),
                    )
                    .setTag(group)
                    .setRank(25)
                layer.addLabel(options)
            } else {
                val store = group.primaryStore
                val styles = getOrCreateCategoryPinStyle(kakaoMap, store.category) ?: continue
                val options = LabelOptions.from(pos)
                    .setStyles(styles)
                    .setTexts(LabelTextBuilder().setTexts(store.name))
                    .setTag(store)
                    .setRank(10)
                layer.addLabel(options)
            }
        }
    }

    private fun captionTextStyle(): LabelTextStyle {
        val textSizePx = (11.5f * density).toInt().coerceAtLeast(18)
        val strokePx = (2f * density).toInt().coerceAtLeast(2)
        return LabelTextStyle.from(textSizePx, Color.parseColor("#111827"), strokePx, Color.WHITE)
    }

    private fun getOrCreateSigunguBadgeStyle(
        kakaoMap: KakaoMap,
        sigungu: String,
        count: Int,
    ): LabelStyles? {
        val label = "$sigungu $count"
        sigunguStyleCache[label]?.let { return it }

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

        val style = LabelStyle.from(bitmap).setAnchorPoint(0.5f, 0.5f)
        return kakaoMap.labelManager?.addLabelStyles(LabelStyles.from(style))
            ?.also { sigunguStyleCache[label] = it }
    }

    private fun getOrCreateClusterStyle(
        kakaoMap: KakaoMap,
        size: Int,
    ): LabelStyles? {
        clusterStyleCache[size]?.let { return it }

        val diameterDp = when {
            size >= 100 -> 48f
            size >= 20 -> 42f
            size >= 2 -> 36f
            else -> 30f
        }
        val bgColor = when {
            size >= 100 -> Color.parseColor("#1E3A8A")
            size >= 20 -> Color.parseColor("#1D4ED8")
            size >= 2 -> Color.parseColor("#0D9488")
            else -> Color.parseColor("#059669")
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

        val style = LabelStyle.from(bitmap).setAnchorPoint(0.5f, 0.5f)
        return kakaoMap.labelManager?.addLabelStyles(LabelStyles.from(style))
            ?.also { clusterStyleCache[size] = it }
    }

    private fun getOrCreateCategoryPinStyle(
        kakaoMap: KakaoMap,
        category: StoreCategory,
    ): LabelStyles? {
        pinStyleCache[category]?.let { return it }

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

        val style = LabelStyle.from(bitmap)
            .setAnchorPoint(0.5f, 1.0f)
            .setTextStyles(captionTextStyle())
        return kakaoMap.labelManager?.addLabelStyles(LabelStyles.from(style))
            ?.also { pinStyleCache[category] = it }
    }

    private fun getOrCreateSelectedPinStyle(
        kakaoMap: KakaoMap,
        category: StoreCategory,
    ): LabelStyles? {
        selectedPinStyleCache[category]?.let { return it }

        val width = (46f * density).toInt()
        val height = (50f * density).toInt()
        val bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bitmap)
        val cx = width / 2f
        val r = 14.5f * density
        val cy = r + 7f * density
        val baseColor = category.colorArgb.toInt()

        val haloPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.argb(
                72,
                Color.red(baseColor),
                Color.green(baseColor),
                Color.blue(baseColor),
            )
        }
        val pinPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = baseColor }
        val borderPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.WHITE
            style = Paint.Style.STROKE
            strokeWidth = 2.8f * density
        }
        val innerDot = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.WHITE }

        // 반투명 강조 링 (Halo)
        canvas.drawCircle(cx, cy, r + 6.5f * density, haloPaint)

        val pointerPath = android.graphics.Path().apply {
            moveTo(cx - r * 0.58f, cy + r * 0.65f)
            lineTo(cx + r * 0.58f, cy + r * 0.65f)
            lineTo(cx, height - 2f * density)
            close()
        }
        canvas.drawPath(pointerPath, pinPaint)
        canvas.drawCircle(cx, cy, r, pinPaint)
        canvas.drawCircle(cx, cy, r, borderPaint)
        canvas.drawCircle(cx, cy, r * 0.40f, innerDot)

        val textSizePx = (13f * density).toInt().coerceAtLeast(21)
        val strokePx = (2.5f * density).toInt().coerceAtLeast(3)
        val emphasizedCaption = LabelTextStyle.from(textSizePx, Color.parseColor("#0F172A"), strokePx, Color.WHITE)

        val style = LabelStyle.from(bitmap)
            .setAnchorPoint(0.5f, 1.0f)
            .setTextStyles(emphasizedCaption)
        return kakaoMap.labelManager?.addLabelStyles(LabelStyles.from(style))
            ?.also { selectedPinStyleCache[category] = it }
    }

    private fun getOrCreateMultiStorePinStyle(
        kakaoMap: KakaoMap,
        count: Int,
    ): LabelStyles? {
        multiPinStyleCache[count]?.let { return it }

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

        val style = LabelStyle.from(bitmap)
            .setAnchorPoint(0.5f, 0.5f)
            .setTextStyles(captionTextStyle())
        return kakaoMap.labelManager?.addLabelStyles(LabelStyles.from(style))
            ?.also { multiPinStyleCache[count] = it }
    }

    private fun getOrCreateUserLocationStyle(kakaoMap: KakaoMap): LabelStyles? {
        userLocationStyle?.let { return it }

        val px = (24f * density).toInt()
        val bitmap = Bitmap.createBitmap(px, px, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bitmap)
        val center = px / 2f

        val haloPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.argb(64, 37, 99, 235)
        }
        val borderPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.WHITE
        }
        val dotPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.parseColor("#2563EB")
        }
        canvas.drawCircle(center, center, center, haloPaint)
        canvas.drawCircle(center, center, 7.5f * density, borderPaint)
        canvas.drawCircle(center, center, 5.5f * density, dotPaint)

        val style = LabelStyle.from(bitmap).setAnchorPoint(0.5f, 0.5f)
        return kakaoMap.labelManager?.addLabelStyles(LabelStyles.from(style))
            ?.also { userLocationStyle = it }
    }

    companion object {
        private const val USER_LOCATION_LAYER_ID = "user_location_layer"
        private const val SELECTED_STORE_LAYER_ID = "selected_store_layer"

        internal fun buildSignature(
            mode: MapDisplayMode,
            zoomBucket: Int,
            sigungus: List<SigunguAggregate>,
            stores: List<Store>,
            groups: List<SameLocationGroup>,
        ): String {
            return when (mode) {
                MapDisplayMode.SIGUNGU_BADGE ->
                    "S:${sigungus.joinToString("|") { "${it.sigungu}:${it.count}" }}"
                MapDisplayMode.CLUSTER -> {
                    var h1 = 17L
                    var h2 = 31L
                    for (store in stores) {
                        val itemHash = 31L * store.id.hashCode() + store.category.ordinal
                        h1 = h1 * 131L + itemHash
                        h2 = (h2 * 137L) xor (itemHash + 0x9E3779B97F4A7C15UL.toLong())
                    }
                    "C:$zoomBucket:${stores.size}:$h1:$h2"
                }
                MapDisplayMode.INDIVIDUAL_PIN -> {
                    var h1 = 17L
                    var h2 = 31L
                    for (group in groups) {
                        val itemHash =
                            31L * (31L * group.key.hashCode() + group.stores.size) +
                                group.primaryStore.id.hashCode()
                        h1 = h1 * 131L + itemHash
                        h2 = (h2 * 137L) xor (itemHash + 0x9E3779B97F4A7C15UL.toLong())
                    }
                    "I:${groups.size}:$h1:$h2"
                }
            }
        }
    }
}
