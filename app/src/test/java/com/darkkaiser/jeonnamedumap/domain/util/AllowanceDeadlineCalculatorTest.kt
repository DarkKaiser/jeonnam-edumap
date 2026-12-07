package com.darkkaiser.jeonnamedumap.domain.util

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate

class AllowanceDeadlineCalculatorTest {

    @Test
    fun `마감 30일 초과 이전에는 일반 D-Day를 반환한다`() {
        val info = AllowanceDeadlineCalculator.calculate(LocalDate.of(2026, 10, 1))
        assertEquals("D-75", info.badgeText)
        assertFalse(info.isUrgent)
        assertFalse(info.isExpired)
    }

    @Test
    fun `마감 30일 이내에는 긴급 플래그가 활성화된다`() {
        val info = AllowanceDeadlineCalculator.calculate(LocalDate.of(2026, 12, 7))
        assertEquals("D-8", info.badgeText)
        assertTrue(info.isUrgent)
        assertFalse(info.isExpired)
    }

    @Test
    fun `12월 15일 당일은 D-DAY, 이후는 마감 상태를 반환한다`() {
        val dDay = AllowanceDeadlineCalculator.calculate(LocalDate.of(2026, 12, 15))
        assertEquals("D-DAY", dDay.badgeText)
        assertTrue(dDay.isUrgent)
        assertFalse(dDay.isExpired)

        val after = AllowanceDeadlineCalculator.calculate(LocalDate.of(2026, 12, 20))
        assertEquals("마감", after.badgeText)
        assertFalse(after.isUrgent)
        assertTrue(after.isExpired)
    }
}
