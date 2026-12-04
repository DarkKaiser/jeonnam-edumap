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

        val hashFail = manager.syncFromRemote(force = true)
        assertTrue(hashFail is SyncResult.Failed)
        assertEquals(listOf(originalId), writer.stores.map { it.id })

        // HTTP 500 오류 시에도 기존 데이터 유지
        server.enqueue(MockResponse().setResponseCode(500))
        val serverFail = manager.syncFromRemote(force = true)
        assertTrue(serverFail is SyncResult.Failed)
        assertEquals(listOf(originalId), writer.stores.map { it.id })
    }

    private fun createManager(url: String): StoreSyncManager = StoreSyncManager(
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
        clock = { 1700000000000L },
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
