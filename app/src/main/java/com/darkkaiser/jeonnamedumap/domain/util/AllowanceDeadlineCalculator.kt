package com.darkkaiser.jeonnamedumap.domain.util

import java.time.LocalDate
import java.time.temporal.ChronoUnit

data class AllowanceDeadlineInfo(
    val badgeText: String,
    val title: String,
    val description: String,
    val isUrgent: Boolean,
    val isExpired: Boolean,
)

/**
 * 전남학생교육수당 연간 포인트 사용 마감일(매년 12월 15일) 기준 D-Day 정보를 계산한다.
 */
object AllowanceDeadlineCalculator {
    private const val DEADLINE_MONTH = 12
    private const val DEADLINE_DAY = 15
    private const val URGENT_THRESHOLD_DAYS = 30L

    fun calculate(today: LocalDate = LocalDate.now()): AllowanceDeadlineInfo {
        val deadline = LocalDate.of(today.year, DEADLINE_MONTH, DEADLINE_DAY)
        val daysLeft = ChronoUnit.DAYS.between(today, deadline)

        return when {
            daysLeft > 0L -> AllowanceDeadlineInfo(
                badgeText = "D-$daysLeft",
                title = "${today.year}년 수당 마감까지 ${daysLeft}일",
                description = "${today.year}년 12월 15일까지 미사용 포인트는 자동 소멸됩니다.",
                isUrgent = daysLeft <= URGENT_THRESHOLD_DAYS,
                isExpired = false,
            )
            daysLeft == 0L -> AllowanceDeadlineInfo(
                badgeText = "D-DAY",
                title = "오늘(${today.year}.12.15) 사용 마감일!",
                description = "오늘 자정까지 사용하지 않은 수당 포인트는 자동 소멸됩니다.",
                isUrgent = true,
                isExpired = false,
            )
            else -> AllowanceDeadlineInfo(
                badgeText = "마감",
                title = "${today.year}년 수당 사용 기간 종료",
                description = "${today.year}년 12월 15일 마감되었습니다. ${today.year + 1}년 수당 지급 일정을 확인해 주세요.",
                isUrgent = false,
                isExpired = true,
            )
        }
    }
}
