package com.darkkaiser.jeonnamedumap.ui.detail

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.widget.Toast
import com.darkkaiser.jeonnamedumap.domain.model.Store

object ExternalMapIntents {
    const val OFFICIAL_JGE_URL =
        "https://www.jge.go.kr/jgeedualw/na/ntt/selectNttList.do?mi=2401&bbsId=1062"

    fun copyAddress(context: Context, address: String) {
        val clipboard = context.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager
        clipboard?.setPrimaryClip(ClipData.newPlainText("사용처 주소", address))
        Toast.makeText(context, "주소가 복사되었습니다.", Toast.LENGTH_SHORT).show()
    }

    fun dialPhone(context: Context, phone: String) {
        val intent = Intent(Intent.ACTION_DIAL, Uri.parse("tel:${Uri.encode(phone)}"))
        runCatching { context.startActivity(intent) }
    }

    fun openNaverDirections(context: Context, store: Store) {
        val lat = store.latitude ?: return
        val lng = store.longitude ?: return
        val encodedName = encode(store.name)
        val appUri = Uri.parse(
            "nmap://route/public?dlat=$lat&dlng=$lng&dname=$encodedName&appname=${context.packageName}",
        )
        val webUri = Uri.parse("https://map.naver.com/p/search/$encodedName")
        launchWithFallback(context, appUri, webUri)
    }

    fun openKakaoDirections(context: Context, store: Store) {
        val lat = store.latitude ?: return
        val lng = store.longitude ?: return
        val safeName = store.name.replace(",", " ").replace(Regex("\\s+"), " ").trim()
        val encodedName = encode(safeName)
        val appUri = Uri.parse("kakaomap://route?ep=$lat,$lng&by=PUBLICTRANSIT")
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
