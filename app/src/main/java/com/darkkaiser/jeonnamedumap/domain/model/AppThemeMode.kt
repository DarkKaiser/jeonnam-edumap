package com.darkkaiser.jeonnamedumap.domain.model

/**
 * 앱 화면 테마 모드 설정 (시스템 기본 / 라이트 / 다크).
 */
enum class AppThemeMode(
    val code: String,
    val label: String,
) {
    SYSTEM("SYSTEM", "시스템"),
    LIGHT("LIGHT", "라이트"),
    DARK("DARK", "다크");

    companion object {
        fun fromCode(code: String?): AppThemeMode {
            if (code.isNullOrBlank()) return SYSTEM
            return entries.firstOrNull { it.code.equals(code.trim(), ignoreCase = true) } ?: SYSTEM
        }
    }
}
