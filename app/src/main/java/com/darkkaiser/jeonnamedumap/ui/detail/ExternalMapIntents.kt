package com.darkkaiser.jeonnamedumap.ui.detail

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.widget.Toast
import com.darkkaiser.jeonnamedumap.domain.model.ExternalMapPreference
import com.darkkaiser.jeonnamedumap.domain.model.Store
import com.darkkaiser.jeonnamedumap.domain.model.TravelMode

object ExternalMapIntents {
    const val OFFICIAL_JGE_HOME_URL = "https://www.jge.go.kr"
    const val OFFICIAL_JGE_URL =
        "https://www.jge.go.kr/jgeedualw/na/ntt/selectNttList.do?mi=2401&bbsId=1062"

    /**
     * 주소를 클립보드에 복사한다.
     * Android 13(API 33) 이상에서는 시스템 클립보드 확인 UI가 자동 표시되므로 중복 토스트를 방지한다.
     */
    fun copyAddress(
        context: Context,
        address: String,
        onCopiedFeedback: ((String) -> Unit)? = null,
    ) {
        val clipboard = context.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager
        clipboard?.setPrimaryClip(ClipData.newPlainText("사용처 주소", address))
        if (Build.VERSION.SDK_INT <= Build.VERSION_CODES.S_V2) {
            if (onCopiedFeedback != null) {
                onCopiedFeedback("주소가 복사되었습니다.")
            } else {
                Toast.makeText(context, "주소가 복사되었습니다.", Toast.LENGTH_SHORT).show()
            }
        }
    }

    fun dialPhone(context: Context, phone: String) {
        val intent = Intent(Intent.ACTION_DIAL, Uri.parse("tel:${Uri.encode(phone)}"))
        runCatching { context.startActivity(intent) }
    }

    private const val NAVER_MAP_PACKAGE = "com.nhn.android.nmap"
    private const val KAKAO_MAP_PACKAGE = "net.daum.android.map"

    fun isNaverMapInstalled(context: Context): Boolean {
        return isPackageInstalled(context, NAVER_MAP_PACKAGE)
    }

    fun isKakaoMapInstalled(context: Context): Boolean {
        return isPackageInstalled(context, KAKAO_MAP_PACKAGE)
    }

    /**
     * 원탭 길찾기 실행 시 즉시 실행할 지도 앱을 반환한다.
     * '모두 표시(BOTH)' 설정에서 두 앱 모두 설치되어 있거나 모두 미설치된 경우 null을 반환해 선택 다이얼로그를 유도한다.
     */
    fun resolveQuickDirectionsApp(
        context: Context,
        preference: ExternalMapPreference,
    ): ExternalMapPreference? {
        return when (preference) {
            ExternalMapPreference.NAVER -> ExternalMapPreference.NAVER
            ExternalMapPreference.KAKAO -> ExternalMapPreference.KAKAO
            ExternalMapPreference.BOTH -> {
                val naverInstalled = isNaverMapInstalled(context)
                val kakaoInstalled = isKakaoMapInstalled(context)
                when {
                    naverInstalled && !kakaoInstalled -> ExternalMapPreference.NAVER
                    kakaoInstalled && !naverInstalled -> ExternalMapPreference.KAKAO
                    else -> null
                }
            }
        }
    }

    private fun isPackageInstalled(context: Context, packageName: String): Boolean {
        return runCatching {
            context.packageManager.getPackageInfo(packageName, 0)
            true
        }.getOrDefault(false)
    }

    fun openDirectionsWithPreference(
        context: Context,
        store: Store,
        preference: ExternalMapPreference,
        travelMode: TravelMode = TravelMode.CAR,
    ) {
        when (resolveQuickDirectionsApp(context, preference)) {
            ExternalMapPreference.KAKAO -> openKakaoDirections(context, store, travelMode)
            ExternalMapPreference.NAVER,
            ExternalMapPreference.BOTH,
            null,
            -> openNaverDirections(context, store, travelMode)
        }
    }

    fun openNaverDirections(
        context: Context,
        store: Store,
        travelMode: TravelMode = TravelMode.CAR,
    ) {
        val lat = store.latitude ?: return
        val lng = store.longitude ?: return
        val encodedName = encode(store.name)
        val appUri = Uri.parse(
            "nmap://route/${travelMode.naverPath}?dlat=$lat&dlng=$lng&dname=$encodedName&appname=${context.packageName}",
        )
        val webUri = Uri.parse("https://map.naver.com/p/search/$encodedName")
        launchWithFallback(context, appUri, webUri)
    }

    fun openKakaoDirections(
        context: Context,
        store: Store,
        travelMode: TravelMode = TravelMode.CAR,
    ) {
        val lat = store.latitude ?: return
        val lng = store.longitude ?: return
        val safeName = store.name.replace(",", " ").replace(Regex("\\s+"), " ").trim()
        val encodedName = encode(safeName)
        val appUri = Uri.parse("kakaomap://route?ep=$lat,$lng&by=${travelMode.kakaoBy}")
        val webUri = Uri.parse("https://map.kakao.com/link/to/$encodedName,$lat,$lng")
        launchWithFallback(context, appUri, webUri)
    }

    fun openNaverPlaceSearch(context: Context, store: Store) {
        val keyword = encode(placeSearchKeyword(store))
        val appUri = Uri.parse("nmap://search?query=$keyword&appname=${context.packageName}")
        val webUri = Uri.parse("https://map.naver.com/p/search/$keyword")
        launchWithFallback(context, appUri, webUri)
    }

    fun openKakaoPlaceSearch(context: Context, store: Store) {
        val keyword = encode(placeSearchKeyword(store))
        val appUri = Uri.parse("kakaomap://search?q=$keyword")
        val webUri = Uri.parse("https://map.kakao.com/link/search/$keyword")
        launchWithFallback(context, appUri, webUri)
    }

    fun openWebUrl(context: Context, url: String) {
        runCatching {
            context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
        }
    }

    fun shareStore(context: Context, store: Store) {
        val mapLink = if (store.latitude != null && store.longitude != null) {
            val safeName = store.name.replace(",", " ").replace(Regex("\\s+"), " ").trim()
            "https://map.kakao.com/link/map/${encode(safeName)},${store.latitude},${store.longitude}"
        } else {
            "https://map.kakao.com/link/search/${encode(placeSearchKeyword(store))}"
        }
        val shareText = buildString {
            appendLine("[전남학생교육수당 사용처]")
            appendLine("상호명: ${store.name}")
            appendLine("업종: ${store.category.displayName}")
            if (store.address.isNotBlank()) {
                appendLine("주소: ${store.address}")
            } else {
                appendLine("지역: ${store.sigungu}")
            }
            if (!store.phone.isNullOrBlank()) {
                appendLine("전화: ${store.phone}")
            }
            append("지도 보기: $mapLink")
        }
        val intent = Intent(Intent.ACTION_SEND).apply {
            type = "text/plain"
            putExtra(Intent.EXTRA_SUBJECT, store.name)
            putExtra(Intent.EXTRA_TEXT, shareText)
        }
        runCatching {
            context.startActivity(Intent.createChooser(intent, "사용처 정보 공유"))
        }
    }

    fun shareStoreList(
        context: Context,
        title: String,
        stores: List<Store>,
        storeNotes: Map<String, String> = emptyMap(),
    ) {
        if (stores.isEmpty()) return
        val shareText = buildString {
            appendLine("[전남학생교육수당 사용처] $title (${stores.size}곳)")
            appendLine()
            stores.forEachIndexed { index, store ->
                val note = storeNotes[store.id]?.trim().orEmpty()
                append("${index + 1}. ${store.name} (${store.category.displayName})")
                if (store.address.isNotBlank()) {
                    appendLine()
                    append("   ${store.address}")
                } else {
                    appendLine()
                    append("   ${store.sigungu}")
                }
                if (!store.phone.isNullOrBlank()) {
                    append(" · ${store.phone}")
                }
                if (note.isNotEmpty()) {
                    appendLine()
                    append("   메모: $note")
                }
                if (index < stores.lastIndex) {
                    appendLine()
                    appendLine()
                }
            }
        }
        val intent = Intent(Intent.ACTION_SEND).apply {
            type = "text/plain"
            putExtra(Intent.EXTRA_SUBJECT, title)
            putExtra(Intent.EXTRA_TEXT, shareText)
        }
        runCatching {
            context.startActivity(Intent.createChooser(intent, "사용처 목록 공유"))
        }
    }

    private fun placeSearchKeyword(store: Store): String {
        return if (store.sigungu == "전남 외") store.name else "${store.sigungu} ${store.name}"
    }

    private fun launchWithFallback(context: Context, primaryUri: Uri, fallbackWebUri: Uri) {
        val appIntent = Intent(Intent.ACTION_VIEW, primaryUri)
        if (appIntent.resolveActivity(context.packageManager) != null) {
            runCatching { context.startActivity(appIntent) }
                .onFailure { openWebUrl(context, fallbackWebUri.toString()) }
        } else {
            openWebUrl(context, fallbackWebUri.toString())
        }
    }

    private fun encode(value: String): String = Uri.encode(value)
}
