package com.darkkaiser.jeonnamedumap.data.sync

import android.content.Context
import com.darkkaiser.jeonnamedumap.data.local.dao.StoreDao
import com.darkkaiser.jeonnamedumap.data.local.entity.StoreEntity
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.job
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.decodeFromStream
import okhttp3.Call
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import kotlin.coroutines.coroutineContext
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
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
    private val maxBundleBytes: Long = DEFAULT_MAX_BUNDLE_BYTES,
    private val tempDir: File? = null,
) {
    private val syncMutex = Mutex()

    val syncMetadata: Flow<SyncMetadata>
        get() = metadataStore.metadataFlow

    /**
     * 로컬 DB가 비어 있으면 내장 시드 데이터를 즉시 로드해 오프라인 최초 구동을 보장한다.
     */
    suspend fun ensureSeedLoaded(
        onProgress: (SyncProgress) -> Unit = {},
    ): SyncResult = syncMutex.withLock {
        withContext(ioDispatcher) {
        onProgress(
            SyncProgress(
                stage = SyncStage.PREPARING,
                progress = 0.05f,
                message = "로컬 데이터를 확인하는 중...",
            ),
        )
        if (localWriter.countAll() > 0) {
            onProgress(
                SyncProgress(
                    stage = SyncStage.PREPARING,
                    progress = 0.15f,
                    message = "로컬 데이터 확인 완료",
                ),
            )
            return@withContext SyncResult.UpToDate(metadataStore.readMetadata().version)
        }
        return@withContext try {
            onProgress(
                SyncProgress(
                    stage = SyncStage.SEEDING,
                    progress = 0.10f,
                    message = "기본 사용처 데이터를 불러오는 중...",
                ),
            )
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
            onProgress(
                SyncProgress(
                    stage = SyncStage.SEEDING,
                    progress = 0.18f,
                    message = "기본 사용처 ${entities.size}곳 준비 완료",
                ),
            )
            SyncResult.SeedLoaded(entities.size)
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            SyncResult.Failed("초기 시드 데이터 로드 실패: ${e.message ?: e.javaClass.simpleName}")
        }
        }
    }

    /**
     * 원격 라즈베리파이 HTTPS 엔드포인트의 manifest.json을 비교해 신규 버전만 동기화한다.
     * manifest.json URL 기준 상대 경로로 stores.json.gz를 조합해 서브도메인/서브패스 모두 호환한다.
     */
    @OptIn(ExperimentalSerializationApi::class)
    suspend fun syncFromRemote(
        force: Boolean = false,
        onProgress: (SyncProgress) -> Unit = {},
    ): SyncResult = syncMutex.withLock {
        withContext(ioDispatcher) {
        val trimmedUrl = manifestUrl.trim()
        if (trimmedUrl.isEmpty()) {
            onProgress(
                SyncProgress(
                    stage = SyncStage.COMPLETED,
                    progress = 1f,
                    message = "내장 데이터로 시작합니다",
                ),
            )
            return@withContext SyncResult.SkippedNotConfigured
        }

        val manifestHttpUrl = trimmedUrl.toHttpUrlOrNull()
            ?: return@withContext SyncResult.Failed("유효하지 않은 동기화 URL 형식입니다.")

        val tempFiles = mutableListOf<File>()
        return@withContext try {
            val currentMeta = metadataStore.readMetadata()
            val hasLocalData = localWriter.countAll() > 0

            onProgress(
                SyncProgress(
                    stage = SyncStage.CHECKING_MANIFEST,
                    progress = 0.22f,
                    message = "서버에서 최신 데이터를 확인하는 중...",
                ),
            )

            val initialFetch = fetchManifest(
                manifestHttpUrl = manifestHttpUrl,
                ifNoneMatch = if (!force && hasLocalData) currentMeta.manifestEtag else "",
            )
            when (initialFetch) {
                is ManifestFetchResult.NotModified -> {
                    val effectiveEtag = initialFetch.etag.ifBlank { currentMeta.manifestEtag }
                    metadataStore.updateMetadata(
                        currentMeta.copy(
                            lastSyncedAtMillis = clock(),
                            manifestEtag = effectiveEtag,
                        ),
                    )
                    onProgress(
                        SyncProgress(
                            stage = SyncStage.COMPLETED,
                            progress = 1f,
                            message = "최신 사용처 데이터가 준비되었습니다",
                        ),
                    )
                    return@withContext SyncResult.UpToDate(currentMeta.version)
                }

                is ManifestFetchResult.Failure -> {
                    return@withContext SyncResult.Failed(initialFetch.message)
                }

                is ManifestFetchResult.Success -> Unit
            }

            var manifest = initialFetch.manifest
            var responseEtag = initialFetch.etag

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
                onProgress(
                    SyncProgress(
                        stage = SyncStage.COMPLETED,
                        progress = 1f,
                        message = "최신 사용처 데이터가 준비되었습니다",
                    ),
                )
                return@withContext SyncResult.UpToDate(manifest.version)
            }

            val expectedSha = manifest.sha256.trim()
            if (expectedSha.isEmpty()) {
                return@withContext SyncResult.Failed("메타데이터에 무결성 해시(SHA-256)가 누락되었습니다.")
            }

            onProgress(
                SyncProgress(
                    stage = SyncStage.DOWNLOADING,
                    progress = DOWNLOAD_PROGRESS_START,
                    message = "서버에서 사용처 데이터를 다운로드하는 중...",
                ),
            )

            var bundle = downloadBundleToFile(manifestHttpUrl, manifest.dataFile) { readBytes, totalBytes ->
                emitDownloadProgress(readBytes, totalBytes, onProgress)
            }.getOrElse { return@withContext SyncResult.Failed(it.message ?: "데이터 번들 다운로드 실패") }
            tempFiles += bundle.file

            onProgress(
                SyncProgress(
                    stage = SyncStage.VERIFYING,
                    progress = 0.87f,
                    message = "데이터 무결성을 검증하는 중...",
                ),
            )

            if (!bundle.sha256.equals(expectedSha, ignoreCase = true)) {
                // 서버의 원자적 교체(stores.json.gz -> manifest.json) 찰나에 걸린 경우 1회 재조회로 자동 복구한다.
                val retryFetch = fetchManifest(
                    manifestHttpUrl = manifestHttpUrl,
                    ifNoneMatch = "",
                )
                if (retryFetch is ManifestFetchResult.Success) {
                    val retryManifest = retryFetch.manifest
                    val retryExpectedSha = retryManifest.sha256.trim()
                    if (
                        retryManifest.schemaVersion in 1..SUPPORTED_SCHEMA_VERSION &&
                        retryExpectedSha.isNotEmpty()
                    ) {
                        if (bundle.sha256.equals(retryExpectedSha, ignoreCase = true)) {
                            manifest = retryManifest
                            responseEtag = retryFetch.etag
                        } else if (!retryExpectedSha.equals(expectedSha, ignoreCase = true)) {
                            val retryBundle = downloadBundleToFile(manifestHttpUrl, retryManifest.dataFile) { readBytes, totalBytes ->
                                emitDownloadProgress(readBytes, totalBytes, onProgress)
                            }.getOrElse {
                                return@withContext SyncResult.Failed(
                                    it.message ?: "데이터 번들 재다운로드 실패",
                                )
                            }
                            tempFiles += retryBundle.file
                            if (retryBundle.sha256.equals(retryExpectedSha, ignoreCase = true)) {
                                manifest = retryManifest
                                responseEtag = retryFetch.etag
                                bundle = retryBundle
                            }
                        }
                    }
                }
            }

            if (!bundle.sha256.equals(manifest.sha256.trim(), ignoreCase = true)) {
                return@withContext SyncResult.Failed("데이터 무결성(SHA-256) 검증에 실패했습니다.")
            }

            onProgress(
                SyncProgress(
                    stage = SyncStage.VERIFYING,
                    progress = 0.90f,
                    message = "사용처 데이터를 압축 해제하는 중...",
                ),
            )

            val dtos = FileInputStream(bundle.file).use { fis ->
                GZIPInputStream(fis).use { gzStream ->
                    json.decodeFromStream<List<StoreJsonDto>>(gzStream)
                }
            }
            if (dtos.isEmpty()) {
                return@withContext SyncResult.Failed("수신된 사용처 데이터가 비어 있어 기존 데이터를 유지합니다.")
            }

            onProgress(
                SyncProgress(
                    stage = SyncStage.SAVING,
                    progress = 0.94f,
                    message = "사용처 ${dtos.size}곳 정보를 저장하는 중...",
                ),
            )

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
            onProgress(
                SyncProgress(
                    stage = SyncStage.COMPLETED,
                    progress = 1f,
                    message = "최신 사용처 ${entities.size}곳 동기화 완료",
                ),
            )
            SyncResult.Updated(
                version = manifest.version,
                totalCount = entities.size,
                geocodedCount = geocodedCount,
            )
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            coroutineContext.ensureActive()
            SyncResult.Failed("동기화 오류: ${e.message ?: e.javaClass.simpleName}")
        } finally {
            tempFiles.forEach { file ->
                runCatching { file.delete() }
            }
        }
        }
    }

    private sealed interface ManifestFetchResult {
        data class Success(val manifest: RemoteManifestDto, val etag: String) : ManifestFetchResult
        data class NotModified(val etag: String) : ManifestFetchResult
        data class Failure(val message: String) : ManifestFetchResult
    }

    private suspend fun <T> Call.executeCancellable(block: (Response) -> T): T {
        val handle = coroutineContext.job.invokeOnCompletion { cause ->
            if (cause is CancellationException) {
                cancel()
            }
        }
        return try {
            execute().use(block)
        } finally {
            handle.dispose()
        }
    }

    private suspend fun fetchManifest(
        manifestHttpUrl: okhttp3.HttpUrl,
        ifNoneMatch: String,
    ): ManifestFetchResult {
        val reqBuilder = Request.Builder()
            .url(manifestHttpUrl)
            .header("Cache-Control", "no-cache")
        if (ifNoneMatch.isNotBlank()) {
            reqBuilder.header("If-None-Match", ifNoneMatch)
        }
        return okHttpClient.newCall(reqBuilder.build()).executeCancellable { resp ->
            val etag = resp.header("ETag")?.trim().orEmpty()
            if (resp.code == HTTP_NOT_MODIFIED) {
                return@executeCancellable ManifestFetchResult.NotModified(etag)
            }
            if (!resp.isSuccessful) {
                return@executeCancellable ManifestFetchResult.Failure("메타데이터 조회 실패 (HTTP ${resp.code})")
            }
            val body = resp.body?.string()
                ?: return@executeCancellable ManifestFetchResult.Failure("메타데이터 응답이 비어 있습니다.")
            ManifestFetchResult.Success(
                manifest = json.decodeFromString<RemoteManifestDto>(body),
                etag = etag,
            )
        }
    }

    private fun emitDownloadProgress(
        readBytes: Long,
        totalBytes: Long,
        onProgress: (SyncProgress) -> Unit,
    ) {
        if (totalBytes > 0L) {
            val ratio = (readBytes.toDouble() / totalBytes.toDouble()).toFloat().coerceIn(0f, 1f)
            val percent = (ratio * 100f).toInt()
            val mappedProgress = DOWNLOAD_PROGRESS_START + ratio * (DOWNLOAD_PROGRESS_END - DOWNLOAD_PROGRESS_START)
            onProgress(
                SyncProgress(
                    stage = SyncStage.DOWNLOADING,
                    progress = mappedProgress,
                    message = "서버에서 사용처 데이터를 다운로드하는 중... ($percent%)",
                    isIndeterminate = false,
                    downloadedBytes = readBytes,
                    totalBytes = totalBytes,
                ),
            )
        } else {
            val kb = readBytes / 1024L
            onProgress(
                SyncProgress(
                    stage = SyncStage.DOWNLOADING,
                    progress = (DOWNLOAD_PROGRESS_START + DOWNLOAD_PROGRESS_END) / 2f,
                    message = "서버에서 사용처 데이터를 다운로드하는 중... (${kb}KB)",
                    isIndeterminate = true,
                    downloadedBytes = readBytes,
                    totalBytes = -1L,
                ),
            )
        }
    }

    private data class DownloadedBundle(
        val file: File,
        val sha256: String,
    )

    private suspend fun downloadBundleToFile(
        manifestHttpUrl: okhttp3.HttpUrl,
        dataFile: String,
        onDownloadProgress: (readBytes: Long, totalBytes: Long) -> Unit = { _, _ -> },
    ): Result<DownloadedBundle> {
        val dataHttpUrl = manifestHttpUrl.resolve(dataFile)
            ?: return Result.failure(IllegalArgumentException("데이터 파일 상대 경로 해석 실패: $dataFile"))
        if (
            dataHttpUrl.scheme != manifestHttpUrl.scheme ||
            dataHttpUrl.host != manifestHttpUrl.host ||
            dataHttpUrl.port != manifestHttpUrl.port
        ) {
            return Result.failure(
                IllegalArgumentException("허용되지 않은 데이터 파일 출처입니다: ${dataHttpUrl.host}"),
            )
        }
        val dataReq = Request.Builder()
            .url(dataHttpUrl)
            .header("Cache-Control", "no-cache")
            .header("Accept-Encoding", "identity")
            .build()
        return okHttpClient.newCall(dataReq).executeCancellable { resp ->
            if (!resp.isSuccessful) {
                return@executeCancellable Result.failure(IllegalStateException("데이터 번들 다운로드 실패 (HTTP ${resp.code})"))
            }
            val body = resp.body
                ?: return@executeCancellable Result.failure(IllegalStateException("데이터 번들이 비어 있습니다."))
            val declaredLength = body.contentLength()
            if (declaredLength > maxBundleBytes) {
                return@executeCancellable Result.failure(
                    IllegalStateException("데이터 번들 크기가 허용 상한을 초과했습니다 (${declaredLength} bytes)."),
                )
            }
            val bundleFile = File.createTempFile("stores_bundle_", ".json.gz", tempDir)
            val digest = MessageDigest.getInstance("SHA-256")
            val buffer = ByteArray(8192)
            var totalRead = 0L
            var lastReportedPercent = -1
            var lastReportedUnknownBytes = 0L
            var exceededLimit = false
            try {
                FileOutputStream(bundleFile).use { out ->
                    body.byteStream().use { input ->
                        while (true) {
                            val read = input.read(buffer)
                            if (read == -1) break
                            totalRead += read
                            if (totalRead > maxBundleBytes) {
                                exceededLimit = true
                                break
                            }
                            out.write(buffer, 0, read)
                            digest.update(buffer, 0, read)
                            if (declaredLength > 0L) {
                                val percent = ((totalRead * 100L) / declaredLength).toInt().coerceIn(0, 100)
                                if (percent != lastReportedPercent) {
                                    lastReportedPercent = percent
                                    onDownloadProgress(totalRead, declaredLength)
                                }
                            } else if (totalRead - lastReportedUnknownBytes >= 32 * 1024L) {
                                lastReportedUnknownBytes = totalRead
                                onDownloadProgress(totalRead, -1L)
                            }
                        }
                    }
                }
            } catch (e: Exception) {
                runCatching { bundleFile.delete() }
                throw e
            }
            if (exceededLimit) {
                runCatching { bundleFile.delete() }
                return@executeCancellable Result.failure(
                    IllegalStateException("데이터 번들 크기가 허용 상한을 초과했습니다."),
                )
            }
            if (declaredLength > 0L && lastReportedPercent < 100) {
                onDownloadProgress(totalRead, declaredLength)
            } else if (declaredLength <= 0L && totalRead > 0L) {
                onDownloadProgress(totalRead, -1L)
            }
            val shaHex = digest.digest().joinToString("") { "%02x".format(it) }
            Result.success(DownloadedBundle(file = bundleFile, sha256 = shaHex))
        }
    }

    companion object {
        const val SEED_VERSION = "seed-v1"
        const val SUPPORTED_SCHEMA_VERSION = 1
        const val DEFAULT_MAX_BUNDLE_BYTES = 20L * 1024L * 1024L
        private const val HTTP_NOT_MODIFIED = 304
        private const val DOWNLOAD_PROGRESS_START = 0.25f
        private const val DOWNLOAD_PROGRESS_END = 0.85f

        fun sha256Hex(bytes: ByteArray): String {
            val digest = MessageDigest.getInstance("SHA-256").digest(bytes)
            return digest.joinToString("") { "%02x".format(it) }
        }
    }
}
