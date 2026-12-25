package com.darkkaiser.jeonnamedumap.ui.main

import androidx.lifecycle.SavedStateHandle
import com.darkkaiser.jeonnamedumap.data.preferences.AppPreferencesStore
import com.darkkaiser.jeonnamedumap.data.sync.LocalStoreWriter
import com.darkkaiser.jeonnamedumap.data.sync.SeedJsonProvider
import com.darkkaiser.jeonnamedumap.data.sync.StoreSyncManager
import com.darkkaiser.jeonnamedumap.data.sync.SyncMetadata
import com.darkkaiser.jeonnamedumap.data.sync.SyncMetadataStore
import com.darkkaiser.jeonnamedumap.data.local.entity.StoreEntity
import com.darkkaiser.jeonnamedumap.domain.model.AppThemeMode
import com.darkkaiser.jeonnamedumap.domain.model.DatasetStats
import com.darkkaiser.jeonnamedumap.domain.model.ExternalMapPreference
import com.darkkaiser.jeonnamedumap.domain.model.GeoBounds
import com.darkkaiser.jeonnamedumap.domain.model.JeonnamSigungu
import com.darkkaiser.jeonnamedumap.domain.model.MapDisplayMode
import com.darkkaiser.jeonnamedumap.domain.model.MapVisualStyle
import com.darkkaiser.jeonnamedumap.domain.model.SameLocationGroup
import com.darkkaiser.jeonnamedumap.domain.model.SigunguAggregate
import com.darkkaiser.jeonnamedumap.domain.model.SortOption
import com.darkkaiser.jeonnamedumap.domain.model.Store
import com.darkkaiser.jeonnamedumap.domain.model.StoreCategory
import com.darkkaiser.jeonnamedumap.domain.model.TravelMode
import com.darkkaiser.jeonnamedumap.domain.repository.StoreRepository
import com.darkkaiser.jeonnamedumap.ui.map.MapOverlayController
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.collect
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import kotlinx.serialization.json.Json
import okhttp3.OkHttpClient
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class MainMapViewModelTest {

    private val testDispatcher = StandardTestDispatcher()
    private lateinit var fakeRepo: FakeStoreRepository
    private lateinit var fakePreferences: InMemoryAppPreferencesStore
    private lateinit var viewModel: MainMapViewModel

    @Before
    fun setUp() {
        Dispatchers.setMain(testDispatcher)
        fakeRepo = FakeStoreRepository(
            listOf(
                Store("s1", 10, "남악서점", StoreCategory.EDUCATION, "서점", "무안군", "전남광주통합특별시 무안군 남악3로 82", null, 34.8165, 126.4634),
                Store("s2", 9, "남악피아노", StoreCategory.CAREER_APTITUDE, "학원", "무안군", "전남광주통합특별시 무안군 남악3로 82", null, 34.8165, 126.4634),
                Store("s3", 8, "여수스포츠", StoreCategory.SPORTS_GOODS, "스포츠용품점", "여수시", "전남광주통합특별시 여수시 망마로 61", null, 34.7568, 127.6612),
                Store("s4", 7, "예스24티켓", StoreCategory.ARTS_EXPERIENCE, "온라인예매", JeonnamSigungu.OUTSIDE_JEONNAM, "온라인 예매처", null, null, null),
            ),
        )
        val syncManager = StoreSyncManager(
            localWriter = object : LocalStoreWriter {
                override suspend fun countAll(): Int = 4
                override suspend fun replaceAllStores(stores: List<StoreEntity>) = Unit
            },
            metadataStore = object : SyncMetadataStore {
                private val flow = MutableStateFlow(SyncMetadata(version = "test"))
                override val metadataFlow: Flow<SyncMetadata> = flow
                override suspend fun readMetadata(): SyncMetadata = flow.value
                override suspend fun updateMetadata(metadata: SyncMetadata) {
                    flow.value = metadata
                }
            },
            seedProvider = object : SeedJsonProvider {
                override suspend fun readSeedJson(): String = "[]"
            },
            okHttpClient = OkHttpClient(),
            json = Json,
            manifestUrl = "",
            ioDispatcher = testDispatcher,
        )
        fakePreferences = InMemoryAppPreferencesStore()
        viewModel = MainMapViewModel(fakeRepo, syncManager, fakePreferences, testDispatcher, SavedStateHandle())
    }

    @After
    fun tearDown() {
        Dispatchers.resetMain()
    }

    @Test
    fun `카메라 축소 시 debounce 후 시군 배지 모드로 전환되고 동일 좌표 묶음이 정상 생성된다`() = runTest {
        val collector = backgroundScope.launch { viewModel.uiState.collect() }

        // 1. 충분히 확대된 상태(17.0) -> 동일 건물 2곳 묶음 검증
        viewModel.onCameraIdle(GeoBounds.JEONNAM_DEFAULT, 17.0)
        advanceTimeBy(MainMapViewModel.CAMERA_DEBOUNCE_MS + 50)
        advanceUntilIdle()

        val zoomedState = viewModel.uiState.value
        assertEquals(MapDisplayMode.INDIVIDUAL_PIN, zoomedState.displayMode)
        assertEquals(3, zoomedState.storesInBounds.size) // 좌표 보유 3건만 지도 내 노출
        assertEquals(2, zoomedState.coordinateGroups.size) // 동일 좌표 2곳 묶음 + 여수 1곳

        val multiGroup = zoomedState.coordinateGroups.first { it.isMultiStore }
        viewModel.onBuildingGroupSelected(multiGroup)
        advanceUntilIdle()
        assertEquals(2, viewModel.uiState.value.selectedBuildingStores.size)

        // 2. 중간 확대 상태(15.5) -> 이름 겹침 방지를 위해 클러스터 원 모드 유지
        viewModel.onCameraIdle(GeoBounds.JEONNAM_DEFAULT, 15.5)
        advanceTimeBy(MainMapViewModel.CAMERA_DEBOUNCE_MS + 50)
        advanceUntilIdle()
        assertEquals(MapDisplayMode.CLUSTER, viewModel.uiState.value.displayMode)

        // 3. 축소 상태(9.5) -> 시·군 배지 모드 자동 전환
        viewModel.onCameraIdle(GeoBounds.JEONNAM_DEFAULT, 9.5)
        advanceTimeBy(MainMapViewModel.CAMERA_DEBOUNCE_MS + 50)
        advanceUntilIdle()
        assertEquals(MapDisplayMode.SIGUNGU_BADGE, viewModel.uiState.value.displayMode)
        assertEquals(2, viewModel.uiState.value.sigunguCounts.size)

        collector.cancel()
    }

    @Test
    fun `공식 12개 업종과 전남 외 필터 및 좌표 미정 매장 전체 검색이 정상 동작한다`() = runTest {
        val collector = backgroundScope.launch { viewModel.uiState.collect() }
        advanceTimeBy(300)
        advanceUntilIdle()

        // 전체 검색 결과에는 좌표 미정 매장(예스24티켓)도 포함된다
        assertEquals(4, viewModel.uiState.value.searchResults.size)

        // '전남 외' 지역 필터 적용 시 검색 모드가 열리고 해당 매장만 필터링된다
        viewModel.onSigunguSelected(JeonnamSigungu.OUTSIDE_JEONNAM)
        advanceUntilIdle()
        assertTrue(viewModel.uiState.value.isSearchActive)
        assertEquals(listOf("예스24티켓"), viewModel.uiState.value.searchResults.map { it.name })

        // 업종 다중 선택 필터(체육용품 + 교육활동) 및 전체 해제
        viewModel.onSigunguSelected(null)
        viewModel.onCategoryToggled(StoreCategory.SPORTS_GOODS)
        advanceUntilIdle()
        assertEquals(listOf("여수스포츠"), viewModel.uiState.value.searchResults.map { it.name })

        viewModel.onCategoryToggled(StoreCategory.EDUCATION)
        advanceUntilIdle()
        assertEquals(
            setOf(StoreCategory.SPORTS_GOODS, StoreCategory.EDUCATION),
            viewModel.uiState.value.filter.selectedCategories,
        )
        assertEquals(
            setOf("여수스포츠", "남악서점"),
            viewModel.uiState.value.searchResults.map { it.name }.toSet(),
        )

        // 단일 업종 해제 및 전체 해제
        viewModel.onCategoryToggled(StoreCategory.SPORTS_GOODS)
        advanceUntilIdle()
        assertEquals(listOf("남악서점"), viewModel.uiState.value.searchResults.map { it.name })

        // 거리순 정렬 vs 이름순 정렬 토글
        viewModel.clearCategories()
        viewModel.onUserLocationUpdated(34.7568, 127.6612) // 여수 위치
        advanceUntilIdle()
        assertEquals(SortOption.DISTANCE, viewModel.uiState.value.filter.sortOption)
        assertEquals("여수스포츠", viewModel.uiState.value.storesInBounds.first().name)

        viewModel.toggleSortOption()
        advanceUntilIdle()
        assertEquals(SortOption.NAME, viewModel.uiState.value.filter.sortOption)
        assertEquals("남악서점", viewModel.uiState.value.storesInBounds.first().name)

        collector.cancel()
    }

    @Test
    fun `전체 검색 거리순 정렬 시 DB 선절단 단계에서 사용자 위치 기준 가까운 매장이 우선 포함된다`() = runTest {
        // 가나다순으로 200위 밖('하늘문구')이지만 사용자 위치(여수)와 가장 가까운 매장 구성
        val manyStores = (1..205).map { idx ->
            Store(
                id = "m$idx",
                sourceSeqNo = idx,
                name = "가나다서점%03d".format(idx),
                category = StoreCategory.EDUCATION,
                rawCategory = "서점",
                sigungu = "목포시",
                address = "전남광주통합특별시 목포시 원산로 $idx",
                phone = null,
                latitude = 34.8118,
                longitude = 126.3922,
            )
        } + Store(
            id = "near_yeosu",
            sourceSeqNo = 999,
            name = "하늘문구",
            category = StoreCategory.EDUCATION,
            rawCategory = "문구",
            sigungu = "여수시",
            address = "전남광주통합특별시 여수시 망마로 61",
            phone = null,
            latitude = 34.7568,
            longitude = 127.6612,
        )

        val localRepo = FakeStoreRepository(manyStores)
        val localSyncManager = StoreSyncManager(
            localWriter = object : LocalStoreWriter {
                override suspend fun countAll(): Int = manyStores.size
                override suspend fun replaceAllStores(stores: List<StoreEntity>) = Unit
            },
            metadataStore = object : SyncMetadataStore {
                private val flow = MutableStateFlow(SyncMetadata(version = "test"))
                override val metadataFlow: Flow<SyncMetadata> = flow
                override suspend fun readMetadata(): SyncMetadata = flow.value
                override suspend fun updateMetadata(metadata: SyncMetadata) {
                    flow.value = metadata
                }
            },
            seedProvider = object : SeedJsonProvider {
                override suspend fun readSeedJson(): String = "[]"
            },
            okHttpClient = OkHttpClient(),
            json = Json,
            manifestUrl = "",
            ioDispatcher = testDispatcher,
        )
        val localVm = MainMapViewModel(localRepo, localSyncManager, InMemoryAppPreferencesStore(), testDispatcher, SavedStateHandle())
        val collector = backgroundScope.launch { localVm.uiState.collect() }

        // 사용자 위치를 여수로 설정 -> 기본 정렬(DISTANCE)에서 '하늘문구'가 LIMIT 200 내 최상단에 포함되어야 함
        localVm.onUserLocationUpdated(34.7568, 127.6612)
        advanceUntilIdle()
        assertEquals(200, localVm.uiState.value.searchResults.size)
        assertEquals("하늘문구", localVm.uiState.value.searchResults.first().name)

        // 이름순으로 전환하면 가나다순 200건만 반환되어 '하늘문구'는 200건 밖으로 밀림
        localVm.toggleSortOption()
        advanceUntilIdle()
        assertEquals("가나다서점001", localVm.uiState.value.searchResults.first().name)
        assertTrue(localVm.uiState.value.searchResults.none { it.id == "near_yeosu" })

        collector.cancel()
    }

    @Test
    fun `MapOverlayController 시그니처는 20번째와 30번째 이후 매장 변경도 누락 없이 감지한다`() {
        val baseStores = (1..35).map { idx ->
            Store(
                id = "st_$idx",
                sourceSeqNo = idx,
                name = "매장$idx",
                category = StoreCategory.EDUCATION,
                rawCategory = "서점",
                sigungu = "여수시",
                address = "전남광주통합특별시 여수시 중앙로 $idx",
                phone = null,
                latitude = 34.75 + idx * 0.001,
                longitude = 127.65 + idx * 0.001,
            )
        }
        val modifiedTailStores = baseStores.dropLast(1) + baseStores.last().copy(id = "st_999")

        val sigCluster1 = MapOverlayController.buildSignature(
            MapDisplayMode.CLUSTER,
            13,
            emptyList(),
            baseStores,
            emptyList(),
        )
        val sigCluster2 = MapOverlayController.buildSignature(
            MapDisplayMode.CLUSTER,
            13,
            emptyList(),
            modifiedTailStores,
            emptyList(),
        )
        assertNotEquals(sigCluster1, sigCluster2)

        val baseGroups = baseStores.map { s ->
            SameLocationGroup("${s.latitude},${s.longitude}", s.latitude!!, s.longitude!!, listOf(s))
        }
        val modifiedTailGroups = modifiedTailStores.map { s ->
            SameLocationGroup("${s.latitude},${s.longitude}", s.latitude!!, s.longitude!!, listOf(s))
        }
        val sigPin1 = MapOverlayController.buildSignature(
            MapDisplayMode.INDIVIDUAL_PIN,
            15,
            emptyList(),
            baseStores,
            baseGroups,
        )
        val sigPin2 = MapOverlayController.buildSignature(
            MapDisplayMode.INDIVIDUAL_PIN,
            15,
            emptyList(),
            modifiedTailStores,
            modifiedTailGroups,
        )
        assertNotEquals(sigPin1, sigPin2)
    }

    @Test
    fun `자동 동기화 진행 중 수동 새로고침 요청 시 완료 결과 피드백 메시지를 표시한다`() = runTest {
        val collector = backgroundScope.launch { viewModel.uiState.collect() }

        // init()의 자동 동기화(force=false)가 진행 중일 때 사용자가 수동 새로고침(force=true) 호출
        viewModel.triggerRemoteSync(force = false)
        viewModel.triggerRemoteSync(force = true)
        advanceUntilIdle()

        assertNotNull(viewModel.uiState.value.syncStatusMessage)
        assertTrue(viewModel.uiState.value.syncStatusMessage!!.contains("원격 동기화 URL"))

        collector.cancel()
    }

    @Test
    fun `초기 로딩 완료 후 스플래시가 종료되고 외부 지도 설정 및 앱 정보 시트가 정상 동작한다`() = runTest {
        val collector = backgroundScope.launch { viewModel.uiState.collect() }

        // 초기에는 스플래시 화면이 표시된다
        assertTrue(viewModel.uiState.value.isSplashVisible)
        assertEquals(ExternalMapPreference.BOTH, viewModel.uiState.value.externalMapPreference)

        // 동기화가 빠르게 끝나도 최소 대기시간(SPLASH_MIN_DURATION_MS) 전에는 스플래시가 유지된다
        advanceTimeBy(MainMapViewModel.SPLASH_FINISH_DELAY_MS + 100)
        assertTrue(viewModel.uiState.value.isSplashVisible)

        // 최소 대기시간 경과 후 메인 화면으로 전환
        advanceTimeBy(MainMapViewModel.SPLASH_MIN_DURATION_MS)
        advanceUntilIdle()
        assertFalse(viewModel.uiState.value.isSplashVisible)
        assertEquals(1f, viewModel.syncProgress.value.progress, 0.001f)

        // 외부 지도 설정 변경 검증
        viewModel.setExternalMapPreference(ExternalMapPreference.NAVER)
        advanceUntilIdle()
        assertEquals(ExternalMapPreference.NAVER, viewModel.uiState.value.externalMapPreference)
        assertTrue(viewModel.uiState.value.externalMapPreference.showNaver)
        assertFalse(viewModel.uiState.value.externalMapPreference.showKakao)

        viewModel.setExternalMapPreference(ExternalMapPreference.KAKAO)
        advanceUntilIdle()
        assertEquals(ExternalMapPreference.KAKAO, viewModel.uiState.value.externalMapPreference)
        assertFalse(viewModel.uiState.value.externalMapPreference.showNaver)
        assertTrue(viewModel.uiState.value.externalMapPreference.showKakao)

        // 앱 정보 시트 열기/닫기 검증
        viewModel.setShowAppInfoSheet(true)
        advanceUntilIdle()
        assertTrue(viewModel.uiState.value.showAppInfoSheet)
        viewModel.setShowAppInfoSheet(false)
        advanceUntilIdle()
        assertFalse(viewModel.uiState.value.showAppInfoSheet)

        collector.cancel()
    }

    @Test
    fun `최초 위치 수신 시 내 위치 기준으로 지도가 자동 이동하고 이후 갱신에서는 중복 이동하지 않는다`() = runTest {
        val collector = backgroundScope.launch { viewModel.uiState.collect() }
        advanceTimeBy(MainMapViewModel.SPLASH_FINISH_DELAY_MS + 100)
        advanceUntilIdle()

        // 최초 위치 수신 -> 자동 카메라 이동 예약
        viewModel.onUserLocationUpdated(34.7604, 127.6622)
        advanceUntilIdle()
        val firstCmd = viewModel.uiState.value.pendingCameraCommand
        assertNotNull(firstCmd)
        assertEquals(34.7604, firstCmd!!.latitude, 0.0001)
        assertEquals(127.6622, firstCmd.longitude, 0.0001)
        assertEquals(MainMapViewModel.INITIAL_USER_LOCATION_ZOOM, firstCmd.zoom, 0.001)

        // 카메라 명령 소비 후 두 번째 위치 수신 시에는 강제 이동하지 않음
        viewModel.consumeCameraCommand(firstCmd.id)
        viewModel.onUserLocationUpdated(34.9506, 127.4872)
        advanceUntilIdle()
        assertEquals(null, viewModel.uiState.value.pendingCameraCommand)

        collector.cancel()
    }

    @Test
    fun `수동 동기화 재요청 시마다 새 피드백 이벤트 ID와 상태 메시지가 발행된다`() = runTest {
        val collector = backgroundScope.launch { viewModel.uiState.collect() }
        advanceTimeBy(MainMapViewModel.SPLASH_FINISH_DELAY_MS + 100)
        advanceUntilIdle()

        viewModel.triggerRemoteSync(force = false, notifyUser = true)
        advanceUntilIdle()
        val firstEventId = viewModel.uiState.value.syncFeedbackEventId
        assertTrue(firstEventId > 0L)
        assertNotNull(viewModel.uiState.value.syncStatusMessage)

        viewModel.triggerRemoteSync(force = false, notifyUser = true)
        advanceUntilIdle()
        val secondEventId = viewModel.uiState.value.syncFeedbackEventId
        assertTrue(secondEventId > firstEventId)
        assertNotNull(viewModel.uiState.value.syncStatusMessage)

        collector.cancel()
    }

    @Test
    fun `지도뷰와 스카이뷰 전환 상태가 정상 반영된다`() = runTest {
        val collector = backgroundScope.launch { viewModel.uiState.collect() }

        assertEquals(MapVisualStyle.NORMAL, viewModel.uiState.value.mapVisualStyle)

        viewModel.setMapVisualStyle(MapVisualStyle.SKYVIEW)
        advanceUntilIdle()
        assertEquals(MapVisualStyle.SKYVIEW, viewModel.uiState.value.mapVisualStyle)

        viewModel.setMapVisualStyle(MapVisualStyle.NORMAL)
        advanceUntilIdle()
        assertEquals(MapVisualStyle.NORMAL, viewModel.uiState.value.mapVisualStyle)

        collector.cancel()
    }

    @Test
    fun `필터 일괄 초기화, 테마 모드 전환, 전체 즐겨찾기 목록 및 줌 명령이 정상 동작한다`() = runTest {
        val collector = backgroundScope.launch { viewModel.uiState.collect() }
        advanceTimeBy(MainMapViewModel.SPLASH_MIN_DURATION_MS + 100)
        advanceUntilIdle()

        // 1. 여러 필터 적용 후 원탭 초기화 (위치 미확인 전용 필터 포함)
        viewModel.onQueryChanged("서점")
        viewModel.onCategoryToggled(StoreCategory.EDUCATION)
        viewModel.onSigunguSelected("무안군")
        viewModel.toggleOnlyBookmarked()
        viewModel.openSearchWithUngeocodedOnly()
        advanceUntilIdle()
        assertTrue(viewModel.uiState.value.filter.hasActiveFilters)
        assertTrue(viewModel.uiState.value.searchUngeocodedOnly)
        assertTrue(viewModel.uiState.value.openSearchUngeocodedOnly)

        viewModel.clearAllFilters()
        advanceUntilIdle()
        assertFalse(viewModel.uiState.value.filter.hasActiveFilters)
        assertEquals("", viewModel.uiState.value.filter.query)
        assertTrue(viewModel.uiState.value.filter.selectedCategories.isEmpty())
        assertFalse(viewModel.uiState.value.searchUngeocodedOnly)
        assertFalse(viewModel.uiState.value.openSearchUngeocodedOnly)

        // 2. 전남 전체 즐겨찾기 목록 관찰 및 시트 토글
        viewModel.toggleBookmark("s1")
        viewModel.toggleBookmark("s4")
        viewModel.setShowBookmarksSheet(true)
        advanceUntilIdle()
        assertTrue(viewModel.uiState.value.showBookmarksSheet)
        assertEquals(setOf("s1", "s4"), viewModel.uiState.value.bookmarkedStores.map { it.id }.toSet())

        // 3. 테마 모드 전환
        assertEquals(AppThemeMode.SYSTEM, viewModel.uiState.value.appThemeMode)
        viewModel.setAppThemeMode(AppThemeMode.DARK)
        advanceUntilIdle()
        assertEquals(AppThemeMode.DARK, viewModel.uiState.value.appThemeMode)
        viewModel.setAppThemeMode(AppThemeMode.LIGHT)
        advanceUntilIdle()
        assertEquals(AppThemeMode.LIGHT, viewModel.uiState.value.appThemeMode)

        // 4. 한 손 줌 인/아웃 명령 발행 및 소비
        viewModel.requestZoomIn()
        advanceUntilIdle()
        val zoomInCmd = viewModel.uiState.value.pendingZoomCommand
        assertNotNull(zoomInCmd)
        assertEquals(1, zoomInCmd!!.delta)
        viewModel.consumeZoomCommand(zoomInCmd.id)
        advanceUntilIdle()
        assertEquals(null, viewModel.uiState.value.pendingZoomCommand)

        viewModel.requestZoomOut()
        advanceUntilIdle()
        assertEquals(-1, viewModel.uiState.value.pendingZoomCommand?.delta)

        collector.cancel()
    }

    @Test
    fun `선택 매장의 개인 메모 저장·삭제, 같은 건물 사용처 연동 및 시군별 건수가 정상 동작한다`() = runTest {
        val collector = backgroundScope.launch { viewModel.uiState.collect() }
        advanceTimeBy(MainMapViewModel.SPLASH_MIN_DURATION_MS + 100)
        advanceUntilIdle()

        // 1. 시·군별 전체 등록 건수 및 지역 기준 업종별 건수 검증
        assertEquals(2, viewModel.uiState.value.allSigunguCounts["무안군"])
        assertEquals(1, viewModel.uiState.value.allSigunguCounts["여수시"])
        assertEquals(1, viewModel.uiState.value.allSigunguCounts[JeonnamSigungu.OUTSIDE_JEONNAM])
        assertEquals(1, viewModel.uiState.value.categoryCounts[StoreCategory.EDUCATION])
        assertEquals(1, viewModel.uiState.value.categoryCounts[StoreCategory.SPORTS_GOODS])

        viewModel.onSigunguSelected("무안군")
        advanceUntilIdle()
        assertEquals(1, viewModel.uiState.value.categoryCounts[StoreCategory.EDUCATION])
        assertEquals(1, viewModel.uiState.value.categoryCounts[StoreCategory.CAREER_APTITUDE])
        assertEquals(null, viewModel.uiState.value.categoryCounts[StoreCategory.SPORTS_GOODS])
        viewModel.onSigunguSelected(null)
        advanceUntilIdle()

        // 2. 동일 건물(무안군 남악3로 82) 매장 선택 시 같은 건물 2곳 자동 조회
        val namakBookstore = viewModel.uiState.value.searchResults.first { it.id == "s1" }
        viewModel.onStoreSelected(namakBookstore, moveCamera = false)
        advanceUntilIdle()
        assertEquals(setOf("s1", "s2"), viewModel.uiState.value.selectedStoreSameBuildingStores.map { it.id }.toSet())

        // 3. 개인 메모 저장 및 공백 입력 시 삭제 검증 (전체 메모 맵 + 메모한 매장 목록 연동)
        viewModel.saveStoreNote("s1", "둘째 문제집 구매처")
        advanceUntilIdle()
        assertEquals("둘째 문제집 구매처", viewModel.uiState.value.selectedStoreNote)
        assertEquals("둘째 문제집 구매처", viewModel.uiState.value.storeNotes["s1"])
        assertEquals(listOf("s1"), viewModel.uiState.value.notedStores.map { it.id })

        viewModel.saveStoreNote("s1", "   ")
        advanceUntilIdle()
        assertEquals("", viewModel.uiState.value.selectedStoreNote)
        assertTrue(viewModel.uiState.value.storeNotes.isEmpty())
        assertTrue(viewModel.uiState.value.notedStores.isEmpty())

        // 4. 상세 시트에서 같은 건물 사용처 시트로 전환
        viewModel.openSameBuildingStores(viewModel.uiState.value.selectedStoreSameBuildingStores)
        advanceUntilIdle()
        assertEquals(null, viewModel.uiState.value.selectedStore)
        assertEquals(2, viewModel.uiState.value.selectedBuildingStores.size)

        collector.cancel()
    }

    @Test
    fun `지도 핀 프리뷰 카드, 이동수단 설정, 검색 결과 지도 맞춤, 최근 본 사용처 및 북마크 시그니처가 정상 동작한다`() = runTest {
        val collector = backgroundScope.launch { viewModel.uiState.collect() }
        advanceTimeBy(MainMapViewModel.SPLASH_MIN_DURATION_MS + 100)
        advanceUntilIdle()

        // 1. 지도 핀 1차 탭 -> 프리뷰 카드만 열리고 상세 시트는 닫혀 있으며 최근 본 사용처에 기록됨
        val namak = viewModel.uiState.value.searchResults.first { it.id == "s1" }
        viewModel.onStorePinSelected(namak, moveCamera = true)
        advanceUntilIdle()
        assertEquals("s1", viewModel.uiState.value.previewStore?.id)
        assertEquals(null, viewModel.uiState.value.detailStore)
        assertEquals(listOf("s1"), viewModel.uiState.value.recentViewedStores.map { it.id })
        assertTrue((viewModel.uiState.value.pendingCameraCommand?.zoom ?: 0.0) >= 17.0)

        // 프리뷰 -> 상세 열기 -> 닫기 시 프리뷰로 복귀, 프리뷰 닫기 시 완전 해제
        viewModel.openSelectedStoreDetail()
        advanceUntilIdle()
        assertEquals("s1", viewModel.uiState.value.detailStore?.id)
        assertEquals(null, viewModel.uiState.value.previewStore)

        viewModel.dismissStoreDetail()
        advanceUntilIdle()
        assertEquals("s1", viewModel.uiState.value.previewStore?.id)
        assertEquals(null, viewModel.uiState.value.detailStore)

        viewModel.dismissStorePreview()
        advanceUntilIdle()
        assertEquals(null, viewModel.uiState.value.selectedStore)

        // 2. 길찾기 이동수단 변경 (기본 CAR -> WALK -> PUBLIC_TRANSIT)
        assertEquals(TravelMode.CAR, viewModel.uiState.value.travelMode)
        viewModel.setTravelMode(TravelMode.WALK)
        advanceUntilIdle()
        assertEquals(TravelMode.WALK, viewModel.uiState.value.travelMode)

        // 3. 검색 결과 지도 맞춤(Fit Bounds) 명령 발행 및 소비
        viewModel.setSearchActive(true)
        viewModel.fitCameraToSearchResults()
        advanceUntilIdle()
        assertFalse(viewModel.uiState.value.isSearchActive)
        val boundsCmd = viewModel.uiState.value.pendingBoundsCommand
        assertNotNull(boundsCmd)
        assertEquals(3, boundsCmd!!.points.size) // 좌표 보유 3곳
        viewModel.consumeBoundsCommand(boundsCmd.id)
        advanceUntilIdle()
        assertEquals(null, viewModel.uiState.value.pendingBoundsCommand)

        // 4. 최근 검색어 삭제 후 실행 취소(복원) 검증
        viewModel.onSearchSubmit("서점")
        viewModel.onSearchSubmit("피아노")
        advanceUntilIdle()
        val beforeClear = viewModel.uiState.value.recentSearches
        assertEquals(listOf("피아노", "서점"), beforeClear)
        viewModel.clearRecentSearches()
        advanceUntilIdle()
        assertTrue(viewModel.uiState.value.recentSearches.isEmpty())
        viewModel.restoreRecentSearches(beforeClear)
        advanceUntilIdle()
        assertEquals(listOf("피아노", "서점"), viewModel.uiState.value.recentSearches)

        // 5. MapOverlayController 시그니처가 북마크 여부 및 스카이뷰 변경을 감지
        val storeA = Store("a", 1, "테스트", StoreCategory.EDUCATION, "서점", "여수시", "주소", null, 34.7, 127.6, isBookmarked = false)
        val storeABookmarked = storeA.copy(isBookmarked = true)
        val g1 = listOf(SameLocationGroup("k", 34.7, 127.6, listOf(storeA)))
        val g2 = listOf(SameLocationGroup("k", 34.7, 127.6, listOf(storeABookmarked)))
        assertNotEquals(
            MapOverlayController.buildSignature(MapDisplayMode.INDIVIDUAL_PIN, 17, emptyList(), listOf(storeA), g1, false),
            MapOverlayController.buildSignature(MapDisplayMode.INDIVIDUAL_PIN, 17, emptyList(), listOf(storeABookmarked), g2, false),
        )
        assertNotEquals(
            MapOverlayController.buildSignature(MapDisplayMode.INDIVIDUAL_PIN, 17, emptyList(), listOf(storeA), g1, false),
            MapOverlayController.buildSignature(MapDisplayMode.INDIVIDUAL_PIN, 17, emptyList(), listOf(storeA), g1, true),
        )

        collector.cancel()
    }

    @Test
    fun `프리뷰 이전·다음 탐색 스냅샷 유지, 상세 복귀, fitCamera 필터 해제 및 안내 업종 연동이 정상 동작한다`() = runTest {
        val collector = backgroundScope.launch { viewModel.uiState.collect() }
        advanceTimeBy(MainMapViewModel.SPLASH_MIN_DURATION_MS + 100)
        advanceUntilIdle()

        // 1. 프리뷰 카드 스냅샷 고정 검증
        viewModel.onCameraIdle(GeoBounds.JEONNAM_DEFAULT, 17.0)
        advanceTimeBy(MainMapViewModel.CAMERA_DEBOUNCE_MS + 50)
        advanceUntilIdle()
        val firstStore = viewModel.uiState.value.storesInBounds.first()
        viewModel.onStorePinSelected(firstStore, moveCamera = false)
        advanceUntilIdle()
        val initialSnapshotIds = viewModel.uiState.value.previewNavigationStores.map { it.id }
        assertEquals(3, initialSnapshotIds.size)

        // 뷰포트가 좁아져 storesInBounds가 바뀌어도 다음/이전 이동은 고정 스냅샷 기준으로 동작한다
        viewModel.onCameraIdle(GeoBounds(34.7, 34.8, 127.6, 127.7), 17.0)
        advanceTimeBy(MainMapViewModel.CAMERA_DEBOUNCE_MS + 50)
        advanceUntilIdle()
        viewModel.navigatePreviewStore(1)
        advanceUntilIdle()
        assertEquals(initialSnapshotIds[1], viewModel.uiState.value.previewStore?.id)
        assertEquals(initialSnapshotIds, viewModel.uiState.value.previewNavigationStores.map { it.id })

        // 2. 검색 -> 상세 -> 닫기 시 검색 화면 유지(복귀)
        viewModel.setSearchActive(true)
        viewModel.onStoreSelected(firstStore, moveCamera = false, returnTarget = DetailReturnTarget.SEARCH)
        advanceUntilIdle()
        assertTrue(viewModel.uiState.value.isSearchActive)
        assertEquals(firstStore.id, viewModel.uiState.value.detailStore?.id)
        viewModel.dismissStoreDetail()
        advanceUntilIdle()
        assertTrue(viewModel.uiState.value.isSearchActive)
        assertEquals(null, viewModel.uiState.value.detailStore)

        // 3. 검색 -> 상세 -> 지도에서 위치 보기
        viewModel.onStoreSelected(firstStore, moveCamera = false, returnTarget = DetailReturnTarget.SEARCH)
        advanceUntilIdle()
        viewModel.openSelectedStoreOnMap()
        advanceUntilIdle()
        assertFalse(viewModel.uiState.value.isSearchActive)
        assertEquals(firstStore.id, viewModel.uiState.value.previewStore?.id)
        assertNotNull(viewModel.uiState.value.pendingCameraCommand)

        // 4. 동일 건물 목록 -> 상세 -> 닫기 시 동일 건물 시트 복귀
        val multiGroup = SameLocationGroup("k", 34.8165, 126.4634, fakeRepo.allStores.take(2))
        viewModel.onBuildingGroupSelected(multiGroup)
        advanceUntilIdle()
        assertEquals(2, viewModel.uiState.value.selectedBuildingStores.size)
        viewModel.onStoreSelected(firstStore, moveCamera = false, returnTarget = DetailReturnTarget.BUILDING)
        advanceUntilIdle()
        assertTrue(viewModel.uiState.value.selectedBuildingStores.isEmpty())
        viewModel.dismissStoreDetail()
        advanceUntilIdle()
        assertEquals(2, viewModel.uiState.value.selectedBuildingStores.size)

        // 5. 즐겨찾기 시트 -> 상세 -> 닫기 시 즐겨찾기 시트 복귀
        viewModel.setShowBookmarksSheet(true)
        viewModel.onStoreSelected(firstStore, moveCamera = true, returnTarget = DetailReturnTarget.BOOKMARKS)
        advanceUntilIdle()
        assertFalse(viewModel.uiState.value.showBookmarksSheet)
        viewModel.dismissStoreDetail()
        advanceUntilIdle()
        assertTrue(viewModel.uiState.value.showBookmarksSheet)

        // 6. 메모/최근 탭에서 fitCameraToStores 실행 시 충돌 필터 해제 및 true 반환
        viewModel.onQueryChanged("없는검색어")
        viewModel.onSigunguSelected("여수시")
        advanceUntilIdle()
        val cleared = viewModel.fitCameraToStores(listOf(firstStore), applyBookmarkedFilter = false)
        advanceUntilIdle()
        assertTrue(cleared)
        assertEquals("", viewModel.uiState.value.filter.query)
        assertEquals(null, viewModel.uiState.value.filter.selectedSigungu)

        // 7. 이용 안내 업종 원탭 필터 & 위치 미확인 검색 바로가기 & 시작 지역 설정
        viewModel.setShowGuideSheet(true)
        viewModel.selectCategoryFromGuide(StoreCategory.OPTICAL)
        advanceUntilIdle()
        assertFalse(viewModel.uiState.value.showGuideSheet)
        assertEquals(setOf(StoreCategory.OPTICAL), viewModel.uiState.value.filter.selectedCategories)

        viewModel.openSearchWithUngeocodedOnly()
        advanceUntilIdle()
        assertTrue(viewModel.uiState.value.isSearchActive)
        assertTrue(viewModel.uiState.value.openSearchUngeocodedOnly)
        viewModel.consumeSearchUngeocodedOnly()
        advanceUntilIdle()
        assertFalse(viewModel.uiState.value.openSearchUngeocodedOnly)

        viewModel.setDefaultSigungu("순천시")
        advanceUntilIdle()
        assertEquals("순천시", viewModel.uiState.value.defaultSigungu)

        collector.cancel()
    }

    @Test
    fun `200건 초과 데이터에서도 위치 미확인 사용처 건수와 전용 조회가 누락되지 않는다`() = runTest {
        val manyStores = (1..205).map { idx ->
            Store(
                id = "g$idx",
                sourceSeqNo = idx,
                name = "좌표매장%03d".format(idx),
                category = StoreCategory.EDUCATION,
                rawCategory = "서점",
                sigungu = "순천시",
                address = "전남광주통합특별시 순천시 중앙로 $idx",
                phone = null,
                latitude = 34.9506,
                longitude = 127.4872,
            )
        } + Store(
            id = "u1",
            sourceSeqNo = 301,
            name = "미확인매장1",
            category = StoreCategory.EDUCATION,
            rawCategory = "서점",
            sigungu = "순천시",
            address = "전남광주통합특별시 순천시 미상길 1",
            phone = null,
            latitude = null,
            longitude = null,
        ) + Store(
            id = "u2",
            sourceSeqNo = 302,
            name = "미확인매장2",
            category = StoreCategory.EDUCATION,
            rawCategory = "서점",
            sigungu = "순천시",
            address = "전남광주통합특별시 순천시 미상길 2",
            phone = null,
            latitude = null,
            longitude = null,
        )

        val localRepo = FakeStoreRepository(manyStores)
        val localSyncManager = StoreSyncManager(
            localWriter = object : LocalStoreWriter {
                override suspend fun countAll(): Int = manyStores.size
                override suspend fun replaceAllStores(stores: List<StoreEntity>) = Unit
            },
            metadataStore = object : SyncMetadataStore {
                private val flow = MutableStateFlow(SyncMetadata(version = "test"))
                override val metadataFlow: Flow<SyncMetadata> = flow
                override suspend fun readMetadata(): SyncMetadata = flow.value
                override suspend fun updateMetadata(metadata: SyncMetadata) {
                    flow.value = metadata
                }
            },
            seedProvider = object : SeedJsonProvider {
                override suspend fun readSeedJson(): String = "[]"
            },
            okHttpClient = OkHttpClient(),
            json = Json,
            manifestUrl = "",
            ioDispatcher = testDispatcher,
        )
        val localVm = MainMapViewModel(localRepo, localSyncManager, InMemoryAppPreferencesStore(), testDispatcher, SavedStateHandle())
        val collector = backgroundScope.launch { localVm.uiState.collect() }

        advanceUntilIdle()
        // 일반 검색 결과는 200건으로 제한되지만 미확인 건수는 2건으로 정확히 집계됨
        assertEquals(200, localVm.uiState.value.searchResults.size)
        assertEquals(2, localVm.uiState.value.ungeocodedMatchingCount)

        // '위치 미확인만' 열기 시 DB에서 미확인 매장 2건이 모두 조회됨
        localVm.openSearchWithUngeocodedOnly()
        advanceUntilIdle()
        assertTrue(localVm.uiState.value.searchUngeocodedOnly)
        assertEquals(setOf("u1", "u2"), localVm.uiState.value.searchResults.map { it.id }.toSet())

        // 검색 닫기 시 미확인 전용 필터 해제
        localVm.setSearchActive(false)
        advanceUntilIdle()
        assertFalse(localVm.uiState.value.searchUngeocodedOnly)
        assertEquals(200, localVm.uiState.value.searchResults.size)

        collector.cancel()
    }

    @Test
    fun `시작 지역이 설정되어 있으면 최초 GPS 위치 수신보다 시작 지역 카메라 이동을 우선한다`() = runTest {
        val prefs = InMemoryAppPreferencesStore()
        prefs.setDefaultSigungu("순천시")
        val syncManager = StoreSyncManager(
            localWriter = object : LocalStoreWriter {
                override suspend fun countAll(): Int = 4
                override suspend fun replaceAllStores(stores: List<StoreEntity>) = Unit
            },
            metadataStore = object : SyncMetadataStore {
                private val flow = MutableStateFlow(SyncMetadata(version = "test"))
                override val metadataFlow: Flow<SyncMetadata> = flow
                override suspend fun readMetadata(): SyncMetadata = flow.value
                override suspend fun updateMetadata(metadata: SyncMetadata) {
                    flow.value = metadata
                }
            },
            seedProvider = object : SeedJsonProvider {
                override suspend fun readSeedJson(): String = "[]"
            },
            okHttpClient = OkHttpClient(),
            json = Json,
            manifestUrl = "",
            ioDispatcher = testDispatcher,
        )
        val localVm = MainMapViewModel(fakeRepo, syncManager, prefs, testDispatcher, SavedStateHandle())
        val collector = backgroundScope.launch { localVm.uiState.collect() }

        // DataStore 조회 전에 GPS lastLocation이 먼저 들어온 상황을 시뮬레이션
        localVm.onUserLocationUpdated(34.7604, 127.6622) // 여수 좌표
        advanceUntilIdle()

        val suncheon = JeonnamSigungu.findByName("순천시")!!
        val cmd = localVm.uiState.value.pendingCameraCommand
        assertNotNull(cmd)
        assertEquals(suncheon.centerLat!!, cmd!!.latitude, 0.0001)
        assertEquals(suncheon.centerLng!!, cmd.longitude, 0.0001)
        assertEquals(suncheon.defaultZoom, cmd.zoom, 0.001)

        // 이후 추가 GPS 갱신이 와도 시작 지역에서 덮어쓰지 않음
        localVm.consumeCameraCommand(cmd.id)
        localVm.onUserLocationUpdated(34.8118, 126.3922) // 목포 좌표
        advanceUntilIdle()
        assertEquals(null, localVm.uiState.value.pendingCameraCommand)

        collector.cancel()
    }

    private class InMemoryAppPreferencesStore : AppPreferencesStore {
        private val mapFlow = MutableStateFlow(ExternalMapPreference.BOTH)
        private val themeFlow = MutableStateFlow(AppThemeMode.SYSTEM)
        private val mapStyleFlow = MutableStateFlow(MapVisualStyle.NORMAL)
        private val travelFlow = MutableStateFlow(TravelMode.CAR)
        private val recentViewedFlow = MutableStateFlow<List<String>>(emptyList())
        private val defaultSigunguStateFlow = MutableStateFlow<String?>(null)
        override val externalMapPreferenceFlow: Flow<ExternalMapPreference> = mapFlow
        override val appThemeModeFlow: Flow<AppThemeMode> = themeFlow
        override val mapVisualStyleFlow: Flow<MapVisualStyle> = mapStyleFlow
        override val travelModeFlow: Flow<TravelMode> = travelFlow
        override val recentViewedStoreIdsFlow: Flow<List<String>> = recentViewedFlow
        override val defaultSigunguFlow: Flow<String?> = defaultSigunguStateFlow
        override suspend fun setExternalMapPreference(preference: ExternalMapPreference) {
            mapFlow.value = preference
        }
        override suspend fun setAppThemeMode(mode: AppThemeMode) {
            themeFlow.value = mode
        }
        override suspend fun setMapVisualStyle(style: MapVisualStyle) {
            mapStyleFlow.value = style
        }
        override suspend fun setTravelMode(mode: TravelMode) {
            travelFlow.value = mode
        }
        override suspend fun setDefaultSigungu(sigungu: String?) {
            defaultSigunguStateFlow.value = sigungu
        }
        override suspend fun recordRecentViewedStore(storeId: String) {
            recentViewedFlow.value = (listOf(storeId) + recentViewedFlow.value.filterNot { it == storeId }).take(10)
        }
        override suspend fun restoreRecentViewedStores(storeIds: List<String>) {
            recentViewedFlow.value = storeIds.map { it.trim() }.filter { it.isNotEmpty() }.distinct().take(10)
        }
        override suspend fun clearRecentViewedStores() {
            recentViewedFlow.value = emptyList()
        }
    }

    private class FakeStoreRepository(val allStores: List<Store>) : StoreRepository {
        private val bookmarks = MutableStateFlow<Set<String>>(emptySet())
        private val recents = MutableStateFlow<List<String>>(emptyList())
        private val notes = MutableStateFlow<Map<String, String>>(emptyMap())

        override fun observeStoresInBounds(
            bounds: GeoBounds,
            query: String,
            categories: Set<StoreCategory>,
            sigungu: String?,
            onlyBookmarked: Boolean,
        ): Flow<List<Store>> = bookmarks.map { bm ->
            allStores.filter { s ->
                val lat = s.latitude ?: return@filter false
                val lng = s.longitude ?: return@filter false
                lat in bounds.minLat..bounds.maxLat &&
                    lng in bounds.minLng..bounds.maxLng &&
                    matches(s, query, categories, sigungu, onlyBookmarked, bm)
            }.map { it.copy(isBookmarked = it.id in bm) }
        }

        override fun observeSigunguCounts(
            bounds: GeoBounds,
            query: String,
            categories: Set<StoreCategory>,
            sigungu: String?,
            onlyBookmarked: Boolean,
        ): Flow<List<SigunguAggregate>> = observeStoresInBounds(
            bounds,
            query,
            categories,
            sigungu,
            onlyBookmarked,
        ).map { list ->
            list.groupBy { it.sigungu }.mapNotNull { (sg, items) ->
                val region = JeonnamSigungu.findByName(sg) ?: return@mapNotNull null
                val lat = region.centerLat ?: return@mapNotNull null
                val lng = region.centerLng ?: return@mapNotNull null
                SigunguAggregate(sg, items.size, lat, lng)
            }
        }

        override fun searchAllStores(
            query: String,
            categories: Set<StoreCategory>,
            sigungu: String?,
            onlyBookmarked: Boolean,
            limit: Int,
            sortByDistance: Boolean,
            userLat: Double?,
            userLng: Double?,
            onlyUngeocoded: Boolean,
        ): Flow<List<Store>> = bookmarks.map { bm ->
            val filtered = allStores
                .filter {
                    matches(it, query, categories, sigungu, onlyBookmarked, bm) &&
                        (!onlyUngeocoded || !it.hasLocation)
                }
                .map { it.copy(isBookmarked = it.id in bm) }
            val ordered = if (sortByDistance && userLat != null && userLng != null) {
                val cosLat = kotlin.math.cos(Math.toRadians(userLat))
                val cosLatSq = cosLat * cosLat
                filtered.sortedWith(
                    compareBy<Store>(
                        { if (it.hasLocation) 0 else 1 },
                        { s ->
                            val lat = s.latitude
                            val lng = s.longitude
                            if (lat == null || lng == null) {
                                Double.MAX_VALUE
                            } else {
                                val dLat = lat - userLat
                                val dLng = lng - userLng
                                (dLat * dLat) + (dLng * dLng * cosLatSq)
                            }
                        },
                        { it.name },
                    ),
                )
            } else {
                filtered.sortedWith(
                    compareBy<Store>(
                        { if (it.hasLocation) 0 else 1 },
                        { it.name },
                    ),
                )
            }
            ordered.take(limit)
        }

        override fun observeUngeocodedCount(
            query: String,
            categories: Set<StoreCategory>,
            sigungu: String?,
            onlyBookmarked: Boolean,
        ): Flow<Int> = bookmarks.map { bm ->
            allStores.count {
                !it.hasLocation && matches(it, query, categories, sigungu, onlyBookmarked, bm)
            }
        }

        override fun observeDatasetStats(): Flow<DatasetStats> = MutableStateFlow(
            DatasetStats(
                totalCount = allStores.size,
                geocodedCount = allStores.count { it.hasLocation },
                ungeocodedCount = allStores.count { !it.hasLocation },
            ),
        )

        override fun observeAllSigunguCounts(): Flow<Map<String, Int>> = MutableStateFlow(
            allStores.groupingBy { it.sigungu }.eachCount(),
        )

        override fun observeCategoryCounts(sigungu: String?): Flow<Map<StoreCategory, Int>> = MutableStateFlow(
            allStores
                .filter { sigungu == null || it.sigungu == sigungu }
                .groupingBy { it.category }
                .eachCount(),
        )

        override fun observeSameBuildingStores(latitude: Double, longitude: Double): Flow<List<Store>> =
            bookmarks.map { bm ->
                allStores.filter { s ->
                    val lat = s.latitude ?: return@filter false
                    val lng = s.longitude ?: return@filter false
                    kotlin.math.abs(lat - latitude) <= 0.00001 && kotlin.math.abs(lng - longitude) <= 0.00001
                }.map { it.copy(isBookmarked = it.id in bm) }
            }

        override fun observeBookmarkedIds(): Flow<Set<String>> = bookmarks

        override suspend fun toggleBookmark(storeId: String) {
            bookmarks.value = if (storeId in bookmarks.value) {
                bookmarks.value - storeId
            } else {
                bookmarks.value + storeId
            }
        }

        override fun observeStoreNote(storeId: String): Flow<String> = notes.map { it[storeId].orEmpty() }

        override fun observeAllStoreNotes(): Flow<Map<String, String>> = notes

        override fun observeNotedStores(): Flow<List<Store>> = notes.map { noteMap ->
            allStores.filter { it.id in noteMap.keys }
        }

        override fun observeStoresByIds(ids: List<String>): Flow<List<Store>> = bookmarks.map { bm ->
            val byId = allStores.associateBy { it.id }
            ids.mapNotNull { id -> byId[id]?.copy(isBookmarked = id in bm) }
        }

        override suspend fun saveStoreNote(storeId: String, note: String) {
            val trimmed = note.trim()
            notes.value = if (trimmed.isEmpty()) {
                notes.value - storeId
            } else {
                notes.value + (storeId to trimmed)
            }
        }

        override fun observeRecentSearches(): Flow<List<String>> = recents
        override suspend fun saveRecentSearch(query: String) {
            recents.value = (listOf(query) + recents.value).distinct().take(15)
        }

        override suspend fun deleteRecentSearch(query: String) {
            recents.value = recents.value - query
        }

        override suspend fun clearRecentSearches() {
            recents.value = emptyList()
        }

        private fun matches(
            store: Store,
            query: String,
            categories: Set<StoreCategory>,
            sigungu: String?,
            onlyBookmarked: Boolean,
            bm: Set<String>,
        ): Boolean {
            if (query.isNotBlank() && !store.name.contains(query, true) && !store.address.contains(query, true)) {
                return false
            }
            if (categories.isNotEmpty() && store.category !in categories) return false
            if (sigungu != null && store.sigungu != sigungu) return false
            if (onlyBookmarked && store.id !in bm) return false
            return true
        }
    }
}
