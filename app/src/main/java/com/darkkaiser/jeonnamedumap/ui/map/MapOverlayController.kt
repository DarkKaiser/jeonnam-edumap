package com.darkkaiser.jeonnamedumap.ui.map

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RectF
import android.graphics.Typeface
import android.util.LruCache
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
import com.kakao.vectormap.label.CompetitionType
import com.kakao.vectormap.label.CompetitionUnit
import com.kakao.vectormap.label.LabelLayer
import com.kakao.vectormap.label.LabelLayerOptions
import com.kakao.vectormap.label.LabelManager
import com.kakao.vectormap.label.LabelOptions
import com.kakao.vectormap.label.LabelStyle
import com.kakao.vectormap.label.LabelStyles
import com.kakao.vectormap.label.LabelTextBuilder
import com.kakao.vectormap.label.LabelTextStyle
import com.kakao.vectormap.label.OrderingType

/**
 * 카카오맵 SDK v2 기반 3단계(시·군 배지 -> 격자 클러스터 -> 개별/동일 건물 묶음 핀) 오버레이 렌더링 컨트롤러.
 * - 업종별 색상 + 내부 심볼 이중 코딩
 * - 즐겨찾기(찜) 매장 황금 뱃지 강조
 * - 스카이뷰 고대비 캡션 및 시스템 글꼴 크기(fontScale) 반영
 */
class MapOverlayController(
    private val context: Context,
    private val onSigunguClicked: (SigunguAggregate) -> Unit,
    private val onStoreClicked: (Store) -> Unit,
    private val onBuildingGroupClicked: (SameLocationGroup) -> Unit,
) {
    private val density = context.resources.displayMetrics.density
    private val effectiveFontScale: Float
        get() = context.resources.configuration.fontScale.coerceIn(1.0f, 1.35f)

    private val sigunguStyleCache = LruCache<String, LabelStyles>(MAX_SIGUNGU_CACHE_SIZE)
    private val clusterStyleCache = LruCache<Int, LabelStyles>(MAX_CLUSTER_CACHE_SIZE)
    private val miniPinStyleCache = HashMap<String, LabelStyles>()
    private val pinStyleCache = HashMap<String, LabelStyles>()
    private val selectedPinStyleCache = HashMap<String, LabelStyles>()
    private val multiPinStyleCache = LruCache<String, LabelStyles>(MAX_MULTI_PIN_CACHE_SIZE)
    private var userLocationStyle: LabelStyles? = null

    private var storesLayer: LabelLayer? = null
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
        clusterItems: List<ClusterItem>? = null,
        isSkyview: Boolean = false,
    ) {
        val signature = buildSignature(
            mode = displayMode,
            zoomBucket = zoom.toInt(),
            sigungus = sigunguCounts,
            stores = storesInBounds,
            groups = coordinateGroups,
            isSkyview = isSkyview,
        )
        if (signature == lastRenderSignature) return
        lastRenderSignature = signature

        val layer = getOrCreateStoresLayer(kakaoMap) ?: return
        layer.removeAll()

        when (displayMode) {
            MapDisplayMode.SIGUNGU_BADGE -> renderSigunguBadges(kakaoMap, layer, sigunguCounts)
            MapDisplayMode.CLUSTER -> renderClusters(kakaoMap, layer, storesInBounds, zoom, clusterItems)
            MapDisplayMode.INDIVIDUAL_PIN -> renderIndividualAndBuildingPins(
                kakaoMap = kakaoMap,
                layer = layer,
                coordinateGroups = coordinateGroups,
                isSkyview = isSkyview,
            )
        }
    }

    private fun getOrCreateStoresLayer(kakaoMap: KakaoMap): LabelLayer? {
        storesLayer?.let { return it }
        val labelManager = kakaoMap.labelManager ?: return null
        val existing = labelManager.getLayer(STORES_LAYER_ID)
        if (existing != null) {
            storesLayer = existing
            return existing
        }
        // 같은 레이어 내 핀/텍스트 겹침을 자동 회피하되, 아이콘(핀)은 최대한 유지하고 겹치는 상호명만 우선 숨긴다.
        val options = LabelLayerOptions.from(STORES_LAYER_ID)
            .setCompetitionType(CompetitionType.Same)
            .setCompetitionUnit(CompetitionUnit.IconFirst)
            .setOrderingType(OrderingType.Rank)
            .setZOrder(LabelManager.DEFAULT_Z_ORDER)
        return labelManager.addLayer(options)?.also { storesLayer = it }
    }

    fun renderUserLocation(
        kakaoMap: KakaoMap,
        userLocation: LatLngPoint?,
    ) {
        val labelManager = kakaoMap.labelManager ?: return
        val layer = userLocationLayer
            ?: labelManager.getLayer(USER_LOCATION_LAYER_ID)
            ?: labelManager.addLayer(
                LabelLayerOptions.from(USER_LOCATION_LAYER_ID)
                    .setCompetitionType(CompetitionType.None)
                    .setZOrder(LabelManager.DEFAULT_Z_ORDER + 2),
            )?.also { userLocationLayer = it }
            ?: return
        userLocationLayer = layer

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
        isSkyview: Boolean = false,
    ) {
        val labelManager = kakaoMap.labelManager ?: return
        val layer = selectedStoreLayer
            ?: labelManager.getLayer(SELECTED_STORE_LAYER_ID)
            ?: labelManager.addLayer(
                LabelLayerOptions.from(SELECTED_STORE_LAYER_ID)
                    .setCompetitionType(CompetitionType.None)
                    .setZOrder(LabelManager.DEFAULT_Z_ORDER + 1),
            )?.also { selectedStoreLayer = it }
            ?: return
        selectedStoreLayer = layer

        layer.removeAll()
        val store = selectedStore ?: return
        val lat = store.latitude ?: return
        val lng = store.longitude ?: return

        val styles = getOrCreateSelectedPinStyle(
            kakaoMap = kakaoMap,
            category = store.category,
            isBookmarked = store.isBookmarked,
            isSkyview = isSkyview,
        ) ?: return
        val options = LabelOptions.from(LatLng.from(lat, lng))
            .setStyles(styles)
            .setTexts(LabelTextBuilder().setTexts(store.name))
            .setTag(store)
            .setRank(90)
        layer.addLabel(options)
    }

    fun clear() {
        sigunguStyleCache.evictAll()
        clusterStyleCache.evictAll()
        miniPinStyleCache.clear()
        pinStyleCache.clear()
        selectedPinStyleCache.clear()
        multiPinStyleCache.evictAll()
        userLocationStyle = null
        storesLayer = null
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
                .setRank(20L + agg.count.coerceAtMost(1000))
            layer.addLabel(options)
        }
    }

    private fun renderClusters(
        kakaoMap: KakaoMap,
        layer: LabelLayer,
        stores: List<Store>,
        zoom: Double,
        precomputedItems: List<ClusterItem>? = null,
    ) {
        val items = precomputedItems ?: StoreClusterer.cluster(stores, zoom)
        for (item in items) {
            when (item) {
                is ClusterItem.Cluster -> {
                    val styles = getOrCreateClusterStyle(kakaoMap, item.count) ?: continue
                    val options = LabelOptions.from(LatLng.from(item.latitude, item.longitude))
                        .setStyles(styles)
                        .setTag(item)
                        .setRank(20L + item.count.coerceAtMost(500))
                    layer.addLabel(options)
                }
                is ClusterItem.Single -> {
                    val store = item.store
                    val lat = store.latitude ?: continue
                    val lng = store.longitude ?: continue
                    // 단일 매장은 숫자 '1' 원 대신 소형 업종 색상 핀으로 표시해 클러스터와 명확히 구분한다.
                    val styles = getOrCreateMiniCategoryPinStyle(
                        kakaoMap = kakaoMap,
                        category = store.category,
                        isBookmarked = store.isBookmarked,
                    ) ?: continue
                    val options = LabelOptions.from(LatLng.from(lat, lng))
                        .setStyles(styles)
                        .setTag(store)
                        .setRank(if (store.isBookmarked) 14L else 12L)
                    layer.addLabel(options)
                }
            }
        }
    }

    private fun renderIndividualAndBuildingPins(
        kakaoMap: KakaoMap,
        layer: LabelLayer,
        coordinateGroups: List<SameLocationGroup>,
        isSkyview: Boolean,
    ) {
        for (group in coordinateGroups) {
            val pos = LatLng.from(group.latitude, group.longitude)
            if (group.isMultiStore) {
                val hasBookmarked = group.stores.any { it.isBookmarked }
                val styles = getOrCreateMultiStorePinStyle(
                    kakaoMap = kakaoMap,
                    count = group.stores.size,
                    hasBookmarked = hasBookmarked,
                    isSkyview = isSkyview,
                ) ?: continue
                val shortPrimary = formatMapCaption(group.primaryStore.name, maxLength = 8)
                val options = LabelOptions.from(pos)
                    .setStyles(styles)
                    .setTexts(
                        LabelTextBuilder().setTexts(
                            "$shortPrimary 외 ${group.stores.size - 1}곳",
                        ),
                    )
                    .setTag(group)
                    .setRank(if (hasBookmarked) 30L else 25L + group.stores.size.coerceAtMost(10))
                layer.addLabel(options)
            } else {
                val store = group.primaryStore
                val styles = getOrCreateCategoryPinStyle(
                    kakaoMap = kakaoMap,
                    category = store.category,
                    isBookmarked = store.isBookmarked,
                    isSkyview = isSkyview,
                ) ?: continue
                val options = LabelOptions.from(pos)
                    .setStyles(styles)
                    .setTexts(LabelTextBuilder().setTexts(formatMapCaption(store.name)))
                    .setTag(store)
                    .setRank(if (store.isBookmarked) 18L else 10L)
                layer.addLabel(options)
            }
        }
    }

    private fun formatMapCaption(name: String, maxLength: Int = MAX_MAP_CAPTION_LENGTH): String {
        val trimmed = name.trim()
        return if (trimmed.length > maxLength) {
            trimmed.take(maxLength - 1) + "…"
        } else {
            trimmed
        }
    }

    private fun captionTextStyle(isSkyview: Boolean): LabelTextStyle {
        val textSizePx = (11.5f * density * effectiveFontScale).toInt().coerceAtLeast(18)
        val strokePx = (2.2f * density).toInt().coerceAtLeast(2)
        return if (isSkyview) {
            LabelTextStyle.from(textSizePx, Color.WHITE, strokePx, Color.parseColor("#0F172A"))
        } else {
            LabelTextStyle.from(textSizePx, Color.parseColor("#111827"), strokePx, Color.WHITE)
        }
    }

    private fun getOrCreateSigunguBadgeStyle(
        kakaoMap: KakaoMap,
        sigungu: String,
        count: Int,
    ): LabelStyles? {
        val scaleBucket = (effectiveFontScale * 10).toInt()
        val cacheKey = "$sigungu:$count:$scaleBucket"
        sigunguStyleCache.get(cacheKey)?.let { return it }

        val label = "$sigungu $count"
        val textPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.WHITE
            textSize = 12.5f * density * effectiveFontScale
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
            ?.also { sigunguStyleCache.put(cacheKey, it) }
    }

    private fun getOrCreateClusterStyle(
        kakaoMap: KakaoMap,
        size: Int,
    ): LabelStyles? {
        val cacheKey = size.coerceAtMost(CLUSTER_OVERFLOW_THRESHOLD)
        clusterStyleCache.get(cacheKey)?.let { return it }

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

        val style = LabelStyle.from(bitmap).setAnchorPoint(0.5f, 0.5f)
        return kakaoMap.labelManager?.addLabelStyles(LabelStyles.from(style))
            ?.also { clusterStyleCache.put(cacheKey, it) }
    }

    private fun getOrCreateMiniCategoryPinStyle(
        kakaoMap: KakaoMap,
        category: StoreCategory,
        isBookmarked: Boolean,
    ): LabelStyles? {
        val key = "${category.code}:$isBookmarked"
        miniPinStyleCache[key]?.let { return it }

        val width = (24f * density).toInt()
        val height = (28f * density).toInt()
        val bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bitmap)
        val cx = width / 2f
        val r = 8.5f * density
        val cy = r + 2.5f * density

        val pinPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = category.colorArgb.toInt() }
        val borderPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = if (isBookmarked) BOOKMARK_GOLD else Color.WHITE
            style = Paint.Style.STROKE
            strokeWidth = (if (isBookmarked) 2.2f else 1.8f) * density
        }
        val pointerPath = Path().apply {
            moveTo(cx - r * 0.52f, cy + r * 0.65f)
            lineTo(cx + r * 0.52f, cy + r * 0.65f)
            lineTo(cx, height - 1.5f * density)
            close()
        }
        canvas.drawPath(pointerPath, pinPaint)
        canvas.drawCircle(cx, cy, r, pinPaint)
        canvas.drawCircle(cx, cy, r, borderPaint)
        drawCategorySymbol(canvas, category, cx, cy, r * 0.52f)
        if (isBookmarked) {
            drawBookmarkStarBadge(canvas, cx + r * 0.72f, cy - r * 0.72f, 4.2f * density)
        }

        val style = LabelStyle.from(bitmap).setAnchorPoint(0.5f, 1.0f)
        return kakaoMap.labelManager?.addLabelStyles(LabelStyles.from(style))
            ?.also { miniPinStyleCache[key] = it }
    }

    private fun getOrCreateCategoryPinStyle(
        kakaoMap: KakaoMap,
        category: StoreCategory,
        isBookmarked: Boolean,
        isSkyview: Boolean,
    ): LabelStyles? {
        val scaleBucket = (effectiveFontScale * 10).toInt()
        val key = "${category.code}:$isBookmarked:$isSkyview:$scaleBucket"
        pinStyleCache[key]?.let { return it }

        val width = (30f * density).toInt()
        val height = (36f * density).toInt()
        val bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bitmap)
        val cx = width / 2f
        val r = 11.5f * density
        val cy = r + 3f * density

        val pinPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = category.colorArgb.toInt()
        }
        val borderPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = if (isBookmarked) BOOKMARK_GOLD else Color.WHITE
            style = Paint.Style.STROKE
            strokeWidth = (if (isBookmarked) 2.3f else 1.8f) * density
        }

        val pointerPath = Path().apply {
            moveTo(cx - r * 0.55f, cy + r * 0.66f)
            lineTo(cx + r * 0.55f, cy + r * 0.66f)
            lineTo(cx, height - 2f * density)
            close()
        }
        canvas.drawPath(pointerPath, pinPaint)
        canvas.drawCircle(cx, cy, r, pinPaint)
        canvas.drawCircle(cx, cy, r, borderPaint)
        drawCategorySymbol(canvas, category, cx, cy, r * 0.55f)
        if (isBookmarked) {
            drawBookmarkStarBadge(canvas, cx + r * 0.74f, cy - r * 0.72f, 4.8f * density)
        }

        val style = LabelStyle.from(bitmap)
            .setAnchorPoint(0.5f, 1.0f)
            .setPadding(2f * density)
            .setTextStyles(captionTextStyle(isSkyview))
        return kakaoMap.labelManager?.addLabelStyles(LabelStyles.from(style))
            ?.also { pinStyleCache[key] = it }
    }

    private fun getOrCreateSelectedPinStyle(
        kakaoMap: KakaoMap,
        category: StoreCategory,
        isBookmarked: Boolean,
        isSkyview: Boolean,
    ): LabelStyles? {
        val scaleBucket = (effectiveFontScale * 10).toInt()
        val key = "${category.code}:$isBookmarked:$isSkyview:$scaleBucket"
        selectedPinStyleCache[key]?.let { return it }

        val width = (50f * density).toInt()
        val height = (54f * density).toInt()
        val bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bitmap)
        val cx = width / 2f
        val r = 15.5f * density
        val cy = r + 7.5f * density
        val baseColor = category.colorArgb.toInt()

        val haloPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.argb(
                84,
                Color.red(baseColor),
                Color.green(baseColor),
                Color.blue(baseColor),
            )
        }
        val pinPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = baseColor }
        val borderPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = if (isBookmarked) BOOKMARK_GOLD else Color.WHITE
            style = Paint.Style.STROKE
            strokeWidth = 3f * density
        }

        // 반투명 강조 링 (Halo)
        canvas.drawCircle(cx, cy, r + 6.5f * density, haloPaint)

        val pointerPath = Path().apply {
            moveTo(cx - r * 0.58f, cy + r * 0.65f)
            lineTo(cx + r * 0.58f, cy + r * 0.65f)
            lineTo(cx, height - 2f * density)
            close()
        }
        canvas.drawPath(pointerPath, pinPaint)
        canvas.drawCircle(cx, cy, r, pinPaint)
        canvas.drawCircle(cx, cy, r, borderPaint)
        drawCategorySymbol(canvas, category, cx, cy, r * 0.55f)
        if (isBookmarked) {
            drawBookmarkStarBadge(canvas, cx + r * 0.72f, cy - r * 0.72f, 5.8f * density)
        }

        val textSizePx = (13f * density * effectiveFontScale).toInt().coerceAtLeast(21)
        val strokePx = (2.6f * density).toInt().coerceAtLeast(3)
        val emphasizedCaption = if (isSkyview) {
            LabelTextStyle.from(textSizePx, Color.WHITE, strokePx, Color.parseColor("#0F172A"))
        } else {
            LabelTextStyle.from(textSizePx, Color.parseColor("#0F172A"), strokePx, Color.WHITE)
        }

        val style = LabelStyle.from(bitmap)
            .setAnchorPoint(0.5f, 1.0f)
            .setTextStyles(emphasizedCaption)
        return kakaoMap.labelManager?.addLabelStyles(LabelStyles.from(style))
            ?.also { selectedPinStyleCache[key] = it }
    }

    private fun getOrCreateMultiStorePinStyle(
        kakaoMap: KakaoMap,
        count: Int,
        hasBookmarked: Boolean,
        isSkyview: Boolean,
    ): LabelStyles? {
        val scaleBucket = (effectiveFontScale * 10).toInt()
        val key = "$count:$hasBookmarked:$isSkyview:$scaleBucket"
        multiPinStyleCache.get(key)?.let { return it }

        val label = "${count}곳"
        val textPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.WHITE
            textSize = 12f * density * effectiveFontScale
            typeface = Typeface.create(Typeface.DEFAULT, Typeface.BOLD)
        }
        val textW = textPaint.measureText(label)
        val width = (textW + 20f * density).toInt().coerceAtLeast((44f * density).toInt())
        val height = (textPaint.textSize + 14f * density).toInt().coerceAtLeast((28f * density).toInt())

        val bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bitmap)
        val rect = RectF(1.5f, 1.5f, width - 1.5f, height - 1.5f)
        val bgPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.parseColor("#0F766E")
        }
        val strokePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = if (hasBookmarked) BOOKMARK_GOLD else Color.WHITE
            style = Paint.Style.STROKE
            strokeWidth = (if (hasBookmarked) 2.5f else 2f) * density
        }
        canvas.drawRoundRect(rect, height / 2f, height / 2f, bgPaint)
        canvas.drawRoundRect(rect, height / 2f, height / 2f, strokePaint)

        val baseline = height / 2f - (textPaint.descent() + textPaint.ascent()) / 2f
        canvas.drawText(label, (width - textW) / 2f, baseline, textPaint)

        val style = LabelStyle.from(bitmap)
            .setAnchorPoint(0.5f, 0.5f)
            .setPadding(2f * density)
            .setTextStyles(captionTextStyle(isSkyview))
        return kakaoMap.labelManager?.addLabelStyles(LabelStyles.from(style))
            ?.also { multiPinStyleCache.put(key, it) }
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

    /**
     * 핀 중앙에 12개 업종별 직관적 벡터 심볼을 그려 색상+형태 이중 코딩을 제공한다.
     */
    private fun drawCategorySymbol(
        canvas: Canvas,
        category: StoreCategory,
        cx: Float,
        cy: Float,
        radius: Float,
    ) {
        val fillPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.WHITE
            style = Paint.Style.FILL
        }
        val strokePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.WHITE
            style = Paint.Style.STROKE
            strokeWidth = (radius * 0.24f).coerceAtLeast(1.4f * density)
            strokeCap = Paint.Cap.ROUND
            strokeJoin = Paint.Join.ROUND
        }

        when (category) {
            StoreCategory.EDUCATION -> {
                // 펼친 책 심볼
                val path = Path().apply {
                    moveTo(cx, cy - radius * 0.55f)
                    lineTo(cx - radius * 0.85f, cy - radius * 0.72f)
                    lineTo(cx - radius * 0.85f, cy + radius * 0.55f)
                    lineTo(cx, cy + radius * 0.72f)
                    lineTo(cx + radius * 0.85f, cy + radius * 0.55f)
                    lineTo(cx + radius * 0.85f, cy - radius * 0.72f)
                    close()
                }
                canvas.drawPath(path, strokePaint)
                canvas.drawLine(cx, cy - radius * 0.55f, cx, cy + radius * 0.72f, strokePaint)
            }
            StoreCategory.CAREER_APTITUDE -> {
                // 별(적성/진로 탐색) 심볼
                val star = buildStarPath(cx, cy, radius * 0.92f, radius * 0.44f)
                canvas.drawPath(star, fillPaint)
            }
            StoreCategory.ARTS_EXPERIENCE -> {
                // 3개 물감 도트(예술 체험)
                canvas.drawCircle(cx - radius * 0.48f, cy + radius * 0.2f, radius * 0.26f, fillPaint)
                canvas.drawCircle(cx, cy - radius * 0.45f, radius * 0.26f, fillPaint)
                canvas.drawCircle(cx + radius * 0.48f, cy + radius * 0.2f, radius * 0.26f, fillPaint)
            }
            StoreCategory.OUTDOOR_EXPERIENCE -> {
                // 나무/산(야외 체험) 삼각형 + 기둥
                val tree = Path().apply {
                    moveTo(cx, cy - radius * 0.9f)
                    lineTo(cx - radius * 0.78f, cy + radius * 0.45f)
                    lineTo(cx + radius * 0.78f, cy + radius * 0.45f)
                    close()
                }
                canvas.drawPath(tree, fillPaint)
                canvas.drawLine(cx, cy + radius * 0.45f, cx, cy + radius * 0.88f, strokePaint)
            }
            StoreCategory.SPORTS_ACTIVITY -> {
                // 덤벨(체육활동)
                canvas.drawLine(cx - radius * 0.72f, cy, cx + radius * 0.72f, cy, strokePaint)
                canvas.drawLine(cx - radius * 0.65f, cy - radius * 0.48f, cx - radius * 0.65f, cy + radius * 0.48f, strokePaint)
                canvas.drawLine(cx + radius * 0.65f, cy - radius * 0.48f, cx + radius * 0.65f, cy + radius * 0.48f, strokePaint)
            }
            StoreCategory.SPORTS_GOODS -> {
                // 공(체육용품)
                canvas.drawCircle(cx, cy, radius * 0.72f, strokePaint)
                canvas.drawLine(cx - radius * 0.65f, cy, cx + radius * 0.65f, cy, strokePaint)
                canvas.drawLine(cx, cy - radius * 0.65f, cx, cy + radius * 0.65f, strokePaint)
            }
            StoreCategory.MUSICAL_INSTRUMENT -> {
                // 8분음표(악기구입)
                canvas.drawCircle(cx - radius * 0.25f, cy + radius * 0.46f, radius * 0.34f, fillPaint)
                canvas.drawLine(cx + radius * 0.05f, cy + radius * 0.42f, cx + radius * 0.05f, cy - radius * 0.78f, strokePaint)
                canvas.drawLine(cx + radius * 0.05f, cy - radius * 0.78f, cx + radius * 0.65f, cy - radius * 0.48f, strokePaint)
            }
            StoreCategory.KIDS_APPAREL -> {
                // 티셔츠(아동복)
                val shirt = Path().apply {
                    moveTo(cx - radius * 0.36f, cy - radius * 0.7f)
                    lineTo(cx + radius * 0.36f, cy - radius * 0.7f)
                    lineTo(cx + radius * 0.85f, cy - radius * 0.2f)
                    lineTo(cx + radius * 0.56f, cy + radius * 0.06f)
                    lineTo(cx + radius * 0.45f, cy - radius * 0.1f)
                    lineTo(cx + radius * 0.45f, cy + radius * 0.72f)
                    lineTo(cx - radius * 0.45f, cy + radius * 0.72f)
                    lineTo(cx - radius * 0.45f, cy - radius * 0.1f)
                    lineTo(cx - radius * 0.56f, cy + radius * 0.06f)
                    lineTo(cx - radius * 0.85f, cy - radius * 0.2f)
                    close()
                }
                canvas.drawPath(shirt, fillPaint)
            }
            StoreCategory.OPTICAL -> {
                // 안경(안경점)
                canvas.drawCircle(cx - radius * 0.48f, cy, radius * 0.35f, strokePaint)
                canvas.drawCircle(cx + radius * 0.48f, cy, radius * 0.35f, strokePaint)
                canvas.drawLine(cx - radius * 0.12f, cy, cx + radius * 0.12f, cy, strokePaint)
            }
            StoreCategory.IT_DEVICES -> {
                // 모니터/기기(정보통신기기)
                val rect = RectF(cx - radius * 0.78f, cy - radius * 0.62f, cx + radius * 0.78f, cy + radius * 0.32f)
                canvas.drawRoundRect(rect, radius * 0.18f, radius * 0.18f, strokePaint)
                canvas.drawLine(cx - radius * 0.36f, cy + radius * 0.68f, cx + radius * 0.36f, cy + radius * 0.68f, strokePaint)
            }
            StoreCategory.ACCOMMODATION -> {
                // 지붕+집(숙박업)
                val house = Path().apply {
                    moveTo(cx, cy - radius * 0.82f)
                    lineTo(cx + radius * 0.8f, cy - radius * 0.1f)
                    lineTo(cx + radius * 0.58f, cy - radius * 0.1f)
                    lineTo(cx + radius * 0.58f, cy + radius * 0.72f)
                    lineTo(cx - radius * 0.58f, cy + radius * 0.72f)
                    lineTo(cx - radius * 0.58f, cy - radius * 0.1f)
                    lineTo(cx - radius * 0.8f, cy - radius * 0.1f)
                    close()
                }
                canvas.drawPath(house, fillPaint)
            }
            StoreCategory.TRANSPORTATION -> {
                // 버스 앞면(교통수단)
                val body = RectF(cx - radius * 0.65f, cy - radius * 0.68f, cx + radius * 0.65f, cy + radius * 0.52f)
                canvas.drawRoundRect(body, radius * 0.22f, radius * 0.22f, strokePaint)
                canvas.drawCircle(cx - radius * 0.3f, cy + radius * 0.18f, radius * 0.14f, fillPaint)
                canvas.drawCircle(cx + radius * 0.3f, cy + radius * 0.18f, radius * 0.14f, fillPaint)
            }
            StoreCategory.OTHER -> {
                canvas.drawCircle(cx, cy, radius * 0.45f, fillPaint)
            }
        }
    }

    private fun drawBookmarkStarBadge(
        canvas: Canvas,
        cx: Float,
        cy: Float,
        radius: Float,
    ) {
        val bg = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = BOOKMARK_GOLD }
        val border = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.WHITE
            style = Paint.Style.STROKE
            strokeWidth = 1.4f * density
        }
        val starPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.parseColor("#78350F") }
        canvas.drawCircle(cx, cy, radius, bg)
        canvas.drawCircle(cx, cy, radius, border)
        canvas.drawPath(buildStarPath(cx, cy, radius * 0.64f, radius * 0.3f), starPaint)
    }

    private fun buildStarPath(cx: Float, cy: Float, outerR: Float, innerR: Float): Path {
        val path = Path()
        for (i in 0 until 10) {
            val angle = Math.toRadians((i * 36.0) - 90.0)
            val r = if (i % 2 == 0) outerR else innerR
            val x = cx + (r * kotlin.math.cos(angle)).toFloat()
            val y = cy + (r * kotlin.math.sin(angle)).toFloat()
            if (i == 0) path.moveTo(x, y) else path.lineTo(x, y)
        }
        path.close()
        return path
    }

    companion object {
        private const val STORES_LAYER_ID = "stores_overlay_layer"
        private const val USER_LOCATION_LAYER_ID = "user_location_layer"
        private const val SELECTED_STORE_LAYER_ID = "selected_store_layer"
        private const val MAX_MAP_CAPTION_LENGTH = 10
        private const val BOOKMARK_GOLD = 0xFFF59E0B.toInt()
        private const val MAX_SIGUNGU_CACHE_SIZE = 128
        private const val MAX_CLUSTER_CACHE_SIZE = 128
        private const val MAX_MULTI_PIN_CACHE_SIZE = 128
        private const val CLUSTER_OVERFLOW_THRESHOLD = 1000

        internal fun buildSignature(
            mode: MapDisplayMode,
            zoomBucket: Int,
            sigungus: List<SigunguAggregate>,
            stores: List<Store>,
            groups: List<SameLocationGroup>,
            isSkyview: Boolean = false,
        ): String {
            return when (mode) {
                MapDisplayMode.SIGUNGU_BADGE ->
                    "S:${sigungus.joinToString("|") { "${it.sigungu}:${it.count}" }}"
                MapDisplayMode.CLUSTER -> {
                    var sum = 0L
                    var xor = 0L
                    for (store in stores) {
                        val bmFlag = if (store.isBookmarked) 1 else 0
                        val itemHash = 31L * (31L * store.id.hashCode() + store.category.ordinal) + bmFlag
                        sum += itemHash
                        xor = xor xor (itemHash * 0x9E3779B97F4A7C15UL.toLong())
                    }
                    "C:$zoomBucket:${stores.size}:$sum:$xor"
                }
                MapDisplayMode.INDIVIDUAL_PIN -> {
                    var sum = 0L
                    var xor = 0L
                    for (group in groups) {
                        val bmCount = group.stores.count { it.isBookmarked }
                        val itemHash =
                            31L * (31L * (31L * group.key.hashCode() + group.stores.size) +
                                group.primaryStore.id.hashCode()) + bmCount
                        sum += itemHash
                        xor = xor xor (itemHash * 0x9E3779B97F4A7C15UL.toLong())
                    }
                    "I:$isSkyview:${groups.size}:$sum:$xor"
                }
            }
        }
    }
}
