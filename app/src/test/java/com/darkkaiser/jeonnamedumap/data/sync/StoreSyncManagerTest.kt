package com.darkkaiser.jeonnamedumap.data.sync

import com.darkkaiser.jeonnamedumap.data.local.entity.StoreEntity
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.Json
import okhttp3.OkHttpClient
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okio.Buffer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.util.zip.GZIPOutputStream

@OptIn(ExperimentalCoroutinesApi::class)
class StoreSyncManagerTest {

    private lateinit var server: MockWebServer
    private lateinit var writer: InMemoryLocalStoreWriter
    private lateinit var metaStore: InMemoryMetadataStore
    private val json = Json { ignoreUnknownKeys = true; isLenient = true }
    private val okHttp = OkHttpClient()

    @Before
    fun setUp() {
        server = MockWebServer()
        server.start()
        writer = InMemoryLocalStoreWriter()
        metaStore = InMemoryMetadataStore()
    }

    @After
    fun tearDown() {
        server.shutdown()
    }

    @Test
    fun `시드 로딩 후 서브패스 상대 경로로 원격 신규 버전을 정상 동기화한다`() = runTest {
        val manager = createManager(server.url("/edumap/manifest.json").toString())

        // 1. 초기 시드 로드
        val seedResult = manager.ensureSeedLoaded()
        assertTrue(seedResult is SyncResult.SeedLoaded)
        assertEquals(1, writer.stores.size)

        // 2. 원격 서브패스 manifest + stores.json.gz 응답 준비 (좌표 미정 매장 포함)
        val remoteJson = """
            [
              {
                "id": "r1",
                "sourceSeqNo": 11257,
                "name": "여수드림서점",
                "category": "EDUCATION",
                "rawCategory": "서점",
                "sigungu": "여수시",
                "address": "전남광주통합특별시 여수시 망마로 61",
                "latitude": 34.7568,
                "longitude": 127.6612
              },
              {
                "id": "r2",
                "sourceSeqNo": 11250,
                "name": "예스24티켓",
                "category": "ARTS_EXPERIENCE",
                "rawCategory": "온라인예매",
                "sigungu": "전남 외",
                "address": "온라인 예매처",
                "latitude": null,
                "longitude": null
              }
            ]
        """.trimIndent()
        val gzipBytes = gzip(remoteJson.toByteArray(Charsets.UTF_8))
        val sha256 = StoreSyncManager.sha256Hex(gzipBytes)

        val manifestJson = """
            {
              "schemaVersion": 1,
              "version": "20261204-030000-11257",
              "totalCount": 2,
              "geocodedCount": 1,
              "ungeocodedCount": 1,
              "dataFile": "stores.json.gz",
              "sha256": "$sha256"
            }
        """.trimIndent()

        server.enqueue(MockResponse().setResponseCode(200).setBody(manifestJson))
        server.enqueue(MockResponse().setResponseCode(200).setBody(Buffer().write(gzipBytes)))

        val syncResult = manager.syncFromRemote(force = false)
        assertTrue(syncResult is SyncResult.Updated)
        assertEquals(2, writer.stores.size)
        assertEquals("여수드림서점", writer.stores[0].name)
        assertNull(writer.stores[1].latitude)

        // 서브패스 상대 경로 조합 검증 (/edumap/manifest.json -> /edumap/stores.json.gz)
        assertEquals("/edumap/manifest.json", server.takeRequest().path)
        assertEquals("/edumap/stores.json.gz", server.takeRequest().path)

        // 3. 동일 버전 재동기화 시 다운로드 스킵 검증
        server.enqueue(MockResponse().setResponseCode(200).setBody(manifestJson))
        val upToDate = manager.syncFromRemote(force = false)
        assertTrue(upToDate is SyncResult.UpToDate)
        assertEquals(1, server.requestCount - 2)
    }

    @Test
    fun `SHA-256 불일치나 서버 오류 시 기존 로컬 데이터를 그대로 보존한다`() = runTest {
        val manager = createManager(server.url("/manifest.json").toString())
        manager.ensureSeedLoaded()
        val originalId = writer.stores.first().id

        val gzipBytes = gzip("""[{"id":"bad","name":"손상","sigungu":"여수시","address":"a"}]""".toByteArray())
        val badManifest = """
            {
              "version": "v-bad",
              "dataFile": "stores.json.gz",
              "sha256": "0000000000000000000000000000000000000000000000000000000000000000"
            }
        """.trimIndent()
        server.enqueue(MockResponse().setResponseCode(200).setBody(badManifest))
        server.enqueue(MockResponse().setResponseCode(200).setBody(Buffer().write(gzipBytes)))
        // SHA-256 불일치 시 1회 manifest 재조회에도 동일 불일치 해시가 반환되면 실패로 종료
        server.enqueue(MockResponse().setResponseCode(200).setBody(badManifest))

        val hashFail = manager.syncFromRemote(force = true)
        assertTrue(hashFail is SyncResult.Failed)
        assertEquals(listOf(originalId), writer.stores.map { it.id })

        // SHA-256 누락(빈 문자열) 시에도 번들 다운로드 전 즉시 차단하고 기존 데이터 유지
        val missingShaManifest = """
            {
              "version": "v-no-sha",
              "dataFile": "stores.json.gz",
              "sha256": ""
            }
        """.trimIndent()
        server.enqueue(MockResponse().setResponseCode(200).setBody(missingShaManifest))
        val missingShaFail = manager.syncFromRemote(force = true)
        assertTrue(missingShaFail is SyncResult.Failed)
        assertEquals(listOf(originalId), writer.stores.map { it.id })

        // HTTP 500 오류 시에도 기존 데이터 유지
        server.enqueue(MockResponse().setResponseCode(500))
        val serverFail = manager.syncFromRemote(force = true)
        assertTrue(serverFail is SyncResult.Failed)
        assertEquals(listOf(originalId), writer.stores.map { it.id })
    }

    @Test
    fun `ETag 저장 후 If-None-Match 304 응답을 처리하고 stores 요청에 Accept-Encoding identity를 명시한다`() = runTest {
        val manager = createManager(server.url("/manifest.json").toString())
        manager.ensureSeedLoaded()

        val remoteJson = """
            [
              {
                "id": "r10",
                "sourceSeqNo": 10,
                "name": "순천중앙서점",
                "category": "EDUCATION",
                "rawCategory": "서점",
                "sigungu": "순천시",
                "address": "전남광주통합특별시 순천시 중앙로 10",
                "latitude": 34.9506,
                "longitude": 127.4872
              }
            ]
        """.trimIndent()
        val gzipBytes = gzip(remoteJson.toByteArray(Charsets.UTF_8))
        val sha256 = StoreSyncManager.sha256Hex(gzipBytes)
        val manifestJson = """
            {
              "schemaVersion": 1,
              "version": "20261207-070000-10",
              "totalCount": 1,
              "geocodedCount": 1,
              "ungeocodedCount": 0,
              "dataFile": "stores.json.gz",
              "sha256": "$sha256"
            }
        """.trimIndent()

        // 1. 최초 원격 동기화: ETag 저장 + Accept-Encoding: identity 확인
        server.enqueue(
            MockResponse()
                .setResponseCode(200)
                .addHeader("ETag", "\"etag-v1\"")
                .setBody(manifestJson),
        )
        server.enqueue(MockResponse().setResponseCode(200).setBody(Buffer().write(gzipBytes)))

        val updated = manager.syncFromRemote(force = false)
        assertTrue(updated is SyncResult.Updated)
        assertEquals("\"etag-v1\"", metaStore.readMetadata().manifestEtag)

        val firstManifestReq = server.takeRequest()
        assertNull(firstManifestReq.getHeader("If-None-Match"))
        val dataReq = server.takeRequest()
        assertEquals("no-cache", dataReq.getHeader("Cache-Control"))
        assertEquals("identity", dataReq.getHeader("Accept-Encoding"))

        // 2. 재동기화: If-None-Match 전송 -> 304 Not Modified 시 번들 다운로드 없이 UpToDate + lastSyncedAtMillis 갱신
        currentTimeMillis = 1700003600000L
        server.enqueue(MockResponse().setResponseCode(304).addHeader("ETag", "\"etag-v1\""))
        val notModified = manager.syncFromRemote(force = false)
        assertTrue(notModified is SyncResult.UpToDate)
        assertEquals("20261207-070000-10", (notModified as SyncResult.UpToDate).version)
        assertEquals(1700003600000L, metaStore.readMetadata().lastSyncedAtMillis)

        val secondManifestReq = server.takeRequest()
        assertEquals("\"etag-v1\"", secondManifestReq.getHeader("If-None-Match"))

        // 3. force=true 강제 동기화 시에는 If-None-Match를 생략
        server.enqueue(MockResponse().setResponseCode(200).addHeader("ETag", "\"etag-v2\"").setBody(manifestJson))
        server.enqueue(MockResponse().setResponseCode(200).setBody(Buffer().write(gzipBytes)))
        val forced = manager.syncFromRemote(force = true)
        assertTrue(forced is SyncResult.Updated)
        assertNull(server.takeRequest().getHeader("If-None-Match"))
        assertEquals("identity", server.takeRequest().getHeader("Accept-Encoding"))
        assertEquals("\"etag-v2\"", metaStore.readMetadata().manifestEtag)
    }

    @Test
    fun `지원하지 않는 schemaVersion 수신 시 기존 로컬 데이터를 보호하고 실패를 반환한다`() = runTest {
        val manager = createManager(server.url("/manifest.json").toString())
        manager.ensureSeedLoaded()
        val originalId = writer.stores.first().id

        val futureManifest = """
            {
              "schemaVersion": 2,
              "version": "20270101-000000-1",
              "dataFile": "stores.json.gz",
              "sha256": "abc"
            }
        """.trimIndent()
        server.enqueue(MockResponse().setResponseCode(200).setBody(futureManifest))

        val result = manager.syncFromRemote(force = false)
        assertTrue(result is SyncResult.Failed)
        assertTrue((result as SyncResult.Failed).message.contains("스키마 버전"))
        assertEquals(listOf(originalId), writer.stores.map { it.id })
        assertEquals(1, server.requestCount)
    }

    @Test
    fun `번들 교체 찰나의 SHA-256 불일치 발생 시 manifest 재조회로 자동 복구한다`() = runTest {
        val manager = createManager(server.url("/manifest.json").toString())
        manager.ensureSeedLoaded()

        val v2Json = """
            [
              {
                "id": "v2-store",
                "sourceSeqNo": 200,
                "name": "새버전서점",
                "category": "EDUCATION",
                "rawCategory": "서점",
                "sigungu": "여수시",
                "address": "전남광주통합특별시 여수시 중앙로 200",
                "latitude": 34.7604,
                "longitude": 127.6622
              }
            ]
        """.trimIndent()
        val v2Gzip = gzip(v2Json.toByteArray(Charsets.UTF_8))
        val v2Sha = StoreSyncManager.sha256Hex(v2Gzip)

        val staleV1Manifest = """
            {
              "schemaVersion": 1,
              "version": "20261207-080000-100",
              "dataFile": "stores.json.gz",
              "sha256": "1111111111111111111111111111111111111111111111111111111111111111"
            }
        """.trimIndent()
        val freshV2Manifest = """
            {
              "schemaVersion": 1,
              "version": "20261207-090000-200",
              "dataFile": "stores.json.gz",
              "sha256": "$v2Sha"
            }
        """.trimIndent()

        // 1차 manifest(V1) -> 교체된 stores.json.gz(V2) -> 재조회 manifest(V2, 해시 일치로 재다운로드 없이 즉시 복구)
        server.enqueue(MockResponse().setResponseCode(200).addHeader("ETag", "\"etag-v1\"").setBody(staleV1Manifest))
        server.enqueue(MockResponse().setResponseCode(200).setBody(Buffer().write(v2Gzip)))
        server.enqueue(MockResponse().setResponseCode(200).addHeader("ETag", "\"etag-v2\"").setBody(freshV2Manifest))

        val res = manager.syncFromRemote(force = false)
        assertTrue(res is SyncResult.Updated)
        assertEquals("20261207-090000-200", (res as SyncResult.Updated).version)
        assertEquals(listOf("v2-store"), writer.stores.map { it.id })
        assertEquals("\"etag-v2\"", metaStore.readMetadata().manifestEtag)
        assertEquals(3, server.requestCount)
    }

    @Test
    fun `허용 상한을 초과하는 대용량 번들 응답은 다운로드를 중단하고 기존 데이터를 보존한다`() = runTest {
        val tinyLimitManager = createManager(
            url = server.url("/manifest.json").toString(),
            maxBundleBytes = 32L,
        )
        tinyLimitManager.ensureSeedLoaded()
        val originalId = writer.stores.first().id

        val bigJson = """[{"id":"big","name":"${"가".repeat(200)}","sigungu":"여수시","address":"전남 여수시 중앙로 1"}]"""
        val gzipBytes = gzip(bigJson.toByteArray(Charsets.UTF_8))
        val sha256 = StoreSyncManager.sha256Hex(gzipBytes)
        val manifestJson = """
            {
              "schemaVersion": 1,
              "version": "v-oversize",
              "dataFile": "stores.json.gz",
              "sha256": "$sha256"
            }
        """.trimIndent()

        server.enqueue(MockResponse().setResponseCode(200).setBody(manifestJson))
        server.enqueue(MockResponse().setResponseCode(200).setBody(Buffer().write(gzipBytes)))

        val res = tinyLimitManager.syncFromRemote(force = true)
        assertTrue(res is SyncResult.Failed)
        assertTrue((res as SyncResult.Failed).message.contains("허용 상한"))
        assertEquals(listOf(originalId), writer.stores.map { it.id })
    }

    @Test
    fun `원격 번들 다운로드 시 진행률 콜백이 단계별로 증가하며 완료까지 보고된다`() = runTest {
        val manager = createManager(server.url("/manifest.json").toString())
        val seedStages = mutableListOf<SyncProgress>()
        manager.ensureSeedLoaded { seedStages += it }
        assertTrue(seedStages.any { it.stage == SyncStage.SEEDING })

        val payloadItems = (1..120).joinToString(",") { idx ->
            """{"id":"p$idx","sourceSeqNo":$idx,"name":"테스트서점$idx","category":"EDUCATION","rawCategory":"서점","sigungu":"여수시","address":"전남 여수시 중앙로 $idx","latitude":34.75,"longitude":127.66}"""
        }
        val gzipBytes = gzip("[$payloadItems]".toByteArray(Charsets.UTF_8))
        val sha256 = StoreSyncManager.sha256Hex(gzipBytes)
        val manifestJson = """
            {
              "schemaVersion": 1,
              "version": "20261207-120000-120",
              "totalCount": 120,
              "geocodedCount": 120,
              "ungeocodedCount": 0,
              "dataFile": "stores.json.gz",
              "sha256": "$sha256"
            }
        """.trimIndent()

        server.enqueue(MockResponse().setResponseCode(200).setBody(manifestJson))
        server.enqueue(MockResponse().setResponseCode(200).setBody(Buffer().write(gzipBytes)))

        val events = mutableListOf<SyncProgress>()
        val result = manager.syncFromRemote(force = false) { events += it }

        assertTrue(result is SyncResult.Updated)
        assertTrue(events.any { it.stage == SyncStage.CHECKING_MANIFEST })
        assertTrue(events.any { it.stage == SyncStage.DOWNLOADING && it.totalBytes == gzipBytes.size.toLong() })
        assertTrue(events.any { it.stage == SyncStage.VERIFYING })
        assertTrue(events.any { it.stage == SyncStage.SAVING })
        assertEquals(SyncStage.COMPLETED, events.last().stage)
        assertEquals(1f, events.last().progress, 0.001f)

        // 진행률이 뒤로 가지 않고 단조 증가하는지 검증
        events.zipWithNext().forEach { (prev, next) ->
            assertTrue("progress decreased: ${prev.progress} -> ${next.progress}", next.progress >= prev.progress)
        }
    }

    @Test
    fun `manifest dataFile이 다른 오리진 절대 URL이면 다운로드를 차단하고 실패를 반환한다`() = runTest {
        val manager = createManager(server.url("/manifest.json").toString())
        manager.ensureSeedLoaded()

        val crossOriginManifest = """
            {
              "schemaVersion": 1,
              "version": "v-cross-origin",
              "dataFile": "https://evil.example.com/stores.json.gz",
              "sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
            }
        """.trimIndent()
        server.enqueue(MockResponse().setResponseCode(200).setBody(crossOriginManifest))

        val result = manager.syncFromRemote(force = true)
        assertTrue(result is SyncResult.Failed)
        assertTrue((result as SyncResult.Failed).message.contains("허용되지 않은 데이터 파일 출처"))
        assertEquals(1, server.requestCount)
    }

    private var currentTimeMillis: Long = 1700000000000L

    private fun createManager(
        url: String,
        maxBundleBytes: Long = StoreSyncManager.DEFAULT_MAX_BUNDLE_BYTES,
    ): StoreSyncManager = StoreSyncManager(
        localWriter = writer,
        metadataStore = metaStore,
        seedProvider = object : SeedJsonProvider {
            override suspend fun readSeedJson(): String = """
                [
                  {
                    "id": "seed1",
                    "sourceSeqNo": 1,
                    "name": "시드서점",
                    "category": "EDUCATION",
                    "rawCategory": "서점",
                    "sigungu": "무안군",
                    "address": "전남광주통합특별시 무안군 남악로 1",
                    "latitude": 34.8161,
                    "longitude": 126.4629
                  }
                ]
            """.trimIndent()
        },
        okHttpClient = okHttp,
        json = json,
        manifestUrl = url,
        ioDispatcher = UnconfinedTestDispatcher(),
        clock = { currentTimeMillis },
        maxBundleBytes = maxBundleBytes,
    )

    private fun gzip(bytes: ByteArray): ByteArray {
        val out = ByteArrayOutputStream()
        GZIPOutputStream(out).use { it.write(bytes) }
        return out.toByteArray()
    }

    private class InMemoryLocalStoreWriter : LocalStoreWriter {
        var stores: List<StoreEntity> = emptyList()
        override suspend fun countAll(): Int = stores.size
        override suspend fun replaceAllStores(stores: List<StoreEntity>) {
            this.stores = stores
        }
    }

    private class InMemoryMetadataStore : SyncMetadataStore {
        private val flow = MutableStateFlow(SyncMetadata())
        override val metadataFlow: Flow<SyncMetadata> = flow
        override suspend fun readMetadata(): SyncMetadata = flow.value
        override suspend fun updateMetadata(metadata: SyncMetadata) {
            flow.value = metadata
        }
    }
}
