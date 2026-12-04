package com.darkkaiser.jeonnamedumap

import android.app.Application
import android.content.pm.PackageManager
import android.os.Build
import android.util.Base64
import android.util.Log
import com.kakao.vectormap.KakaoMapSdk
import dagger.hilt.android.HiltAndroidApp
import java.security.MessageDigest

@HiltAndroidApp
class JeonnamEduMapApp : Application() {

    override fun onCreate() {
        super.onCreate()
        val nativeKey = BuildConfig.KAKAO_NATIVE_APP_KEY.trim()
        if (nativeKey.isNotEmpty()) {
            KakaoMapSdk.init(this, nativeKey)
        }
        if (BuildConfig.DEBUG) {
            logDebugKeyHashes()
        }
    }

    @Suppress("DEPRECATION")
    private fun logDebugKeyHashes() {
        runCatching {
            val signatures = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                val info = packageManager.getPackageInfo(
                    packageName,
                    PackageManager.GET_SIGNING_CERTIFICATES,
                )
                info.signingInfo?.apkContentsSigners ?: emptyArray()
            } else {
                val info = packageManager.getPackageInfo(
                    packageName,
                    PackageManager.GET_SIGNATURES,
                )
                info.signatures ?: emptyArray()
            }
            for (sig in signatures) {
                val md = MessageDigest.getInstance("SHA-1")
                md.update(sig.toByteArray())
                val hash = Base64.encodeToString(md.digest(), Base64.NO_WRAP)
                Log.i("KakaoKeyHash", "Android KeyHash: $hash")
            }
        }
    }
}
