package com.darkkaiser.jeonnamedumap.data.sync

import android.content.Context
import com.darkkaiser.jeonnamedumap.data.local.dao.StoreDao
import com.darkkaiser.jeonnamedumap.data.local.entity.StoreEntity
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.withContext
import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.decodeFromStream
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.ByteArrayInputStream
import java.security.MessageDigest
import java.util.zip.GZIPInputStream
import javax.inject.Inject

interface LocalStoreWriter {
    suspend fun countAll(): Int
    suspend fun replaceAllStores(stores: List<StoreEntity>)
}

class RoomLocalStoreWriter @Inject constructor(
    private val storeDao: StoreDao,
) : LocalStoreWriter {
    override suspend fun countAll(): Int = storeDao.countAll()
    override suspend fun replaceAllStores(stores: List<StoreEntity>) =
        storeDao.replaceAllStores(stores)
}

interface SeedJsonProvider {
    suspend fun readSeedJson(): String
}

class AssetSeedJsonProvider @Inject constructor(
    @param:ApplicationContext private val context: Context,
) : SeedJsonProvider {
    override suspend fun readSeedJson(): String = withContext(Dispatchers.IO) {
        context.assets.open("seed_stores.json").bufferedReader(Charsets.UTF_8).use { it.readText() }
    }
}

class StoreSyncManager(
    private val localWriter: LocalStoreWriter,
    private val metadataStore: SyncMetadataStore,
    private val seedProvider: SeedJsonProvider,
    private val okHttpClient: OkHttpClient,
    private val json: Json,
    private val manifestUrl: String,
    private val ioDispatcher: CoroutineDispatcher = Dispatchers.IO,
    private val clock: () -> Long = System::currentTimeMillis,
) {
    val syncMetadata: Flow<SyncMetadata>
        get() = metadataStore.metadataFlow

    /**
     * 로컬 DB가 비어 있으면 내장 시드 데이터를 즉시 로드해 오프라인 최초 구동을 보장한다.
     */
    suspend fun ensureSeedLoaded(): SyncResult = withContext(ioDispatcher) {
        if (localWriter.countAll() > 0) {
            return@withContext SyncResult.UpToDate(metadataStore.readMetadata().version)
        }
        return@withContext try {
            val rawJson = seedProvider.readSeedJson()
            val dtos = json.decodeFromString<List<StoreJsonDto>>(rawJson)
            val entities = dtos.map { it.toEntity() }
            localWriter.replaceAllStores(entities)
            val geocodedCount = entities.count { it.latitude != null && it.longitude != null }
            metadataStore.updateMetadata(
                SyncMetadata(
                    version = SEED_VERSION,
                    lastSyncedAtMillis = clock(),
                    dataSource = "SEED",
                    totalCount = entities.size,
                    geocodedCount = geocodedCount,
                ),
            )
            SyncResult.SeedLoaded(entities.size)
        } catch (e: Exception) {
            SyncResult.Failed("초기 시드 데이터 로드 실패: ${e.message ?: e.javaClass.simpleName}")
        }
    }

    /**
     * 원격 라즈베리파이 HTTPS 엔드포인트의 manifest.json을 비교해 신규 버전만 동기화한다.
     * manifest.json URL 기준 상대 경로로 stores.json.gz를 조합해 서브도메인/서브패스 모두 호환한다.
     */
    @OptIn(ExperimentalSerializationApi::class)
    suspend fun syncFromRemote(force: Boolean = false): SyncResult = withContext(ioDispatcher) {
        val trimmedUrl = manifestUrl.trim()
        if (trimmedUrl.isEmpty()) {
            return@withContext SyncResult.SkippedNotConfigured
        }

        val manifestHttpUrl = trimmedUrl.toHttpUrlOrNull()
            ?: return@withContext SyncResult.Failed("유효하지 않은 동기화 URL 형식입니다.")

        return@withContext try {
            val currentMeta = metadataStore.readMetadata()
            val hasLocalData = localWriter.countAll() > 0

            val manifestReqBuilder = Request.Builder()
                .url(manifestHttpUrl)
                .header("Cache-Control", "no-cache")
            if (!force && hasLocalData && currentMeta.manifestEtag.isNotBlank()) {
                manifestReqBuilder.header("If-None-Match", currentMeta.manifestEtag)
            }
            val manifestReq = manifestReqBuilder.build()

            var responseEtag = ""
            val manifestBody = okHttpClient.newCall(manifestReq).execute().use { resp ->
                responseEtag = resp.header("ETag")?.trim().orEmpty()
                if (resp.code == HTTP_NOT_MODIFIED) {
                    val effectiveEtag = responseEtag.ifBlank { currentMeta.manifestEtag }
                    metadataStore.updateMetadata(
                        currentMeta.copy(
                            lastSyncedAtMillis = clock(),
                            manifestEtag = effectiveEtag,
                        ),
                    )
                    return@withContext SyncResult.UpToDate(currentMeta.version)
                }
                if (!resp.isSuccessful) {
                    return@withContext SyncResult.Failed("메타데이터 조회 실패 (HTTP ${resp.code})")
                }
                resp.body?.string()
                    ?: return@withContext SyncResult.Failed("메타데이터 응답이 비어 있습니다.")
            }

            val manifest = json.decodeFromString<RemoteManifestDto>(manifestBody)
            if (manifest.schemaVersion !in 1..SUPPORTED_SCHEMA_VERSION) {
                return@withContext SyncResult.Failed(
                    "지원하지 않는 데이터 스키마 버전(v${manifest.schemaVersion})입니다. 앱을 최신 버전으로 업데이트해 주세요.",
                )
            }
            if (!force && currentMeta.version == manifest.version && hasLocalData) {
                val effectiveEtag = responseEtag.ifBlank { currentMeta.manifestEtag }
                metadataStore.updateMetadata(
                    currentMeta.copy(
                        lastSyncedAtMillis = clock(),
                        manifestEtag = effectiveEtag,
                    ),
                )
                return@withContext SyncResult.UpToDate(manifest.version)
            }

            val dataHttpUrl = manifestHttpUrl.resolve(manifest.dataFile)
                ?: return@withContext SyncResult.Failed("데이터 파일 상대 경로 해석 실패: ${manifest.dataFile}")

            val dataReq = Request.Builder()
                .url(dataHttpUrl)
                .header("Cache-Control", "no-cache")
                .header("Accept-Encoding", "identity")
                .build()

            val gzipBytes = okHttpClient.newCall(dataReq)
                .execute()
                .use { resp ->
                    if (!resp.isSuccessful) {
                        return@withContext SyncResult.Failed("데이터 번들 다운로드 실패 (HTTP ${resp.code})")
                    }
                    resp.body?.bytes()
                        ?: return@withContext SyncResult.Failed("데이터 번들이 비어 있습니다.")
                }

            val expectedSha = manifest.sha256.trim()
            if (expectedSha.isEmpty()) {
                return@withContext SyncResult.Failed("메타데이터에 무결성 해시(SHA-256)가 누락되었습니다.")
            }
            val actualSha = sha256Hex(gzipBytes)
            if (!actualSha.equals(expectedSha, ignoreCase = true)) {
                return@withContext SyncResult.Failed("데이터 무결성(SHA-256) 검증에 실패했습니다.")
            }

            val dtos = GZIPInputStream(ByteArrayInputStream(gzipBytes)).use { gzStream ->
                json.decodeFromStream<List<StoreJsonDto>>(gzStream)
            }
            if (dtos.isEmpty()) {
                return@withContext SyncResult.Failed("수신된 사용처 데이터가 비어 있어 기존 데이터를 유지합니다.")
            }

            val entities = dtos.map { it.toEntity() }
            localWriter.replaceAllStores(entities)
            val geocodedCount = entities.count { it.latitude != null && it.longitude != null }

            metadataStore.updateMetadata(
                SyncMetadata(
                    version = manifest.version,
                    lastSyncedAtMillis = clock(),
                    dataSource = "REMOTE",
                    totalCount = entities.size,
                    geocodedCount = geocodedCount,
                    manifestEtag = responseEtag,
                ),
            )
            SyncResult.Updated(
                version = manifest.version,
                totalCount = entities.size,
                geocodedCount = geocodedCount,
            )
        } catch (e: Exception) {
            SyncResult.Failed("동기화 오류: ${e.message ?: e.javaClass.simpleName}")
        }
    }

    companion object {
        const val SEED_VERSION = "seed-v1"
        const val SUPPORTED_SCHEMA_VERSION = 1
        private const val HTTP_NOT_MODIFIED = 304

        fun sha256Hex(bytes: ByteArray): String {
            val digest = MessageDigest.getInstance("SHA-256").digest(bytes)
            return digest.joinToString("") { "%02x".format(it) }
        }
    }
}
