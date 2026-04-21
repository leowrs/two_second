package com.leowrs.twosecond.android.model

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class ModelsTest {
    @Test
    fun summary_counts_continue_dismiss_and_duration() {
        val summary = listOf(
            UsageLogEntry(
                timestamp = "2026-04-21T12:00:00Z",
                ruleId = "1",
                ruleName = "飞书",
                packageName = "com.ss.android.lark",
                appLabel = "飞书",
                decision = Decision.CONTINUE.wireValue,
                dismissedToHome = false,
                durationSeconds = 120,
            ),
            UsageLogEntry(
                timestamp = "2026-04-21T13:00:00Z",
                ruleId = "2",
                ruleName = "哔哩哔哩",
                packageName = "tv.danmaku.bili",
                appLabel = "哔哩哔哩",
                decision = Decision.DISMISS.wireValue,
                dismissedToHome = true,
            ),
        ).toSummary()

        assertEquals(2, summary.total)
        assertEquals(1, summary.continueCount)
        assertEquals(1, summary.dismissCount)
        assertEquals(120, summary.trackedSeconds)
    }

    @Test
    fun rule_matches_package_name_case_insensitively() {
        val rule = AppRule(name = "飞书", packageName = "com.SS.android.Lark")
        assertTrue(rule.matches("com.ss.android.lark"))
    }
}
