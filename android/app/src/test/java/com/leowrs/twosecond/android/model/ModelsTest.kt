package com.leowrs.twosecond.android.model

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class ModelsTest {
    @Test
    fun supported_categories_match_shared_product_spec() {
        assertEquals(
            listOf("回复消息", "处理工作", "查资料", "看通知", "随便看看", "无聊/拖延"),
            IntentionCategories.supported.map { it.wireValue },
        )
    }

    @Test
    fun summary_counts_continue_dismiss_duration_and_rich_analytics() {
        val summary = listOf(
            UsageLogEntry(
                timestamp = "2026-04-21T12:00:00Z",
                ruleId = "1",
                ruleName = "飞书",
                packageName = "com.ss.android.lark",
                appLabel = "飞书",
                decision = Decision.CONTINUE.wireValue,
                dismissedToHome = false,
                intentionCategory = IntentionCategories.ReplyMessages.wireValue,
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
                intentionCategory = IntentionCategories.CasualBrowsing.wireValue,
            ),
            UsageLogEntry(
                timestamp = "2026-04-21T14:00:00Z",
                ruleId = "3",
                ruleName = "哔哩哔哩",
                packageName = "tv.danmaku.bili",
                appLabel = "哔哩哔哩",
                decision = Decision.DISMISS.wireValue,
                dismissedToHome = true,
                intentionCategory = IntentionCategories.BoredProcrastinating.wireValue,
            ),
            UsageLogEntry(
                timestamp = "2026-04-21T15:00:00Z",
                ruleId = "4",
                ruleName = "微信",
                packageName = "com.tencent.mm",
                appLabel = "微信",
                decision = Decision.CONTINUE.wireValue,
                dismissedToHome = false,
                intentionCategory = IntentionCategories.CasualBrowsing.wireValue,
                durationSeconds = 30,
            ),
            UsageLogEntry(
                timestamp = "2026-04-21T16:00:00Z",
                ruleId = "5",
                ruleName = "飞书",
                packageName = "com.ss.android.lark",
                appLabel = "飞书",
                decision = Decision.CONTINUE.wireValue,
                dismissedToHome = false,
                intentionCategory = IntentionCategories.ReplyMessages.wireValue,
                durationSeconds = 5,
            ),
        ).toSummary()

        assertEquals(5, summary.total)
        assertEquals(3, summary.continueCount)
        assertEquals(2, summary.dismissCount)
        assertEquals(155, summary.trackedSeconds)
        assertEquals(3, summary.impulseOpenCount)
        assertEquals(
            mapOf(
                "回复消息" to 2,
                "随便看看" to 2,
                "无聊/拖延" to 1,
            ),
            summary.topCategories.associate { it.label to it.count },
        )
        assertEquals(
            mapOf(
                "哔哩哔哩" to 2,
                "飞书" to 2,
                "微信" to 1,
            ),
            summary.topTargets.associate { it.label to it.count },
        )
    }

    @Test
    fun summary_uses_uncategorized_fallback_for_blank_categories() {
        val summary = listOf(
            UsageLogEntry(
                timestamp = "2026-04-21T12:00:00Z",
                ruleId = "1",
                ruleName = "知乎",
                packageName = "com.zhihu.android",
                appLabel = "",
                decision = Decision.DISMISS.wireValue,
                dismissedToHome = true,
            ),
        ).toSummary()

        assertEquals(listOf(SummaryCount(UNCATEGORIZED_INTENTION_LABEL, 1)), summary.topCategories)
        assertEquals(listOf(SummaryCount("知乎", 1)), summary.topTargets)
    }

    @Test
    fun rule_matches_package_name_case_insensitively() {
        val rule = AppRule(name = "飞书", packageName = "com.SS.android.Lark")
        assertTrue(rule.matches("com.ss.android.lark"))
    }
}
