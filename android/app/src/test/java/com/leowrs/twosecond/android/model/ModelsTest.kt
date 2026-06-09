package com.leowrs.twosecond.android.model

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Clock
import java.time.Instant
import java.time.LocalTime
import java.time.ZoneOffset

class ModelsTest {
    @Test
    fun supported_categories_match_shared_product_spec() {
        assertEquals(
            listOf("回复消息", "处理工作", "查资料", "看通知", "随便看看", "无聊/拖延"),
            IntentionCategories.supported.map { it.wireValue },
        )
    }

    @Test
    fun app_rule_temporary_exception_is_active_only_before_deadline() {
        val rule = AppRule(
            name = "微信",
            packageName = "com.tencent.mm",
            temporaryExceptionUntil = "2026-04-22T10:15:00Z",
        )

        assertTrue(rule.hasActiveTemporaryException(Instant.parse("2026-04-22T10:00:00Z")))
        assertFalse(rule.hasActiveTemporaryException(Instant.parse("2026-04-22T10:20:00Z")))
    }

    @Test
    fun progressive_delay_seconds_escalate_and_reset_by_trigger_count() {
        assertEquals(8, progressiveDelaySeconds(baseDelaySeconds = 8, triggerCountToday = 1))
        assertEquals(12, progressiveDelaySeconds(baseDelaySeconds = 8, triggerCountToday = 2))
        assertEquals(16, progressiveDelaySeconds(baseDelaySeconds = 8, triggerCountToday = 3))
        assertEquals(20, progressiveDelaySeconds(baseDelaySeconds = 8, triggerCountToday = 6))
    }

    @Test
    fun apply_rule_template_overrides_prompt_and_timing() {
        val rule = AppRule(
            name = "浏览器",
            packageName = "com.android.chrome",
        )

        val updated = applyRuleTemplate(rule, "short-video")

        assertEquals("别直接刷下去", updated.promptTitle)
        assertEquals("看完就停", updated.continueLabel)
        assertEquals(12, updated.delaySeconds)
        assertEquals(90, updated.cooldownSeconds)
        assertEquals(180, updated.reinterventionSeconds)
        assertTrue(updated.dismissToHome)
    }

    @Test
    fun build_rule_pack_rules_matches_installed_apps_and_skips_existing_rules() {
        val rules = buildRulePackRules(
            packId = DEFAULT_RULE_PACK_ID,
            installedApps = listOf(
                InstalledApp(packageName = "com.tencent.mm", label = "微信"),
                InstalledApp(packageName = "tv.danmaku.bili", label = "哔哩哔哩"),
            ),
            existingRules = listOf(
                AppRule(name = "已有微信", packageName = "com.tencent.mm"),
            ),
        )

        assertEquals(1, rules.size)
        assertEquals("tv.danmaku.bili", rules.single().packageName)
        assertEquals("别直接刷下去", rules.single().promptTitle)
        assertEquals("看完就停", rules.single().continueLabel)
    }

    @Test
    fun active_window_supports_daytime_cross_midnight_and_blank_values() {
        assertTrue(isWithinActiveWindow("09:00", "18:00", LocalTime.of(9, 0)))
        assertFalse(isWithinActiveWindow("09:00", "18:00", LocalTime.of(18, 0)))
        assertTrue(isWithinActiveWindow("22:00", "07:00", LocalTime.of(23, 30)))
        assertTrue(isWithinActiveWindow("22:00", "07:00", LocalTime.of(6, 59)))
        assertFalse(isWithinActiveWindow("22:00", "07:00", LocalTime.of(12, 0)))
        assertTrue(isWithinActiveWindow("", "", LocalTime.of(12, 0)))
    }

    @Test
    fun daily_limit_is_exceeded_only_after_configured_count() {
        val limited = AppRule(name = "微信", packageName = "com.tencent.mm", dailyLimit = 2)
        val unlimited = AppRule(name = "飞书", packageName = "com.ss.android.lark", dailyLimit = 0)

        assertFalse(limited.isDailyLimitExceeded(2))
        assertTrue(limited.isDailyLimitExceeded(3))
        assertFalse(unlimited.isDailyLimitExceeded(100))
    }

    @Test
    fun app_rule_defaults_to_fifteen_minute_snooze() {
        assertEquals(15, AppRule(name = "微信", packageName = "com.tencent.mm").snoozeMinutes)
        assertEquals(
            45,
            AppRule(name = "微信", packageName = "com.tencent.mm", snoozeMinutes = 45).snoozeMinutes,
        )
    }

    @Test
    fun calculate_balance_score_uses_dismiss_impulse_and_review_mix() {
        assertEquals(
            60,
            calculateBalanceScore(
                total = 5,
                dismiss = 2,
                impulse = 2,
                reviewCompleted = 1,
                reviewUnnecessary = 1,
                reviewTotal = 3,
            ),
        )
    }

    @Test
    fun build_intervention_receipt_uses_today_counts_and_balance_score() {
        assertEquals(
            "今日已拦截 4 次 · 冲动打开 2 次 · 平衡分 58",
            buildInterventionReceipt(
                AppSummary(
                    todayTotal = 4,
                    todayImpulseOpenCount = 2,
                    todayBalanceScore = 58,
                ),
            ),
        )
    }

    @Test
    fun summary_counts_continue_dismiss_duration_and_rich_analytics() {
        val originalClock = ClockHolder.clock
        try {
            ClockHolder.clock = Clock.fixed(Instant.parse("2026-04-21T20:00:00Z"), ZoneOffset.UTC)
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
                    sessionOutcome = SESSION_OUTCOME_COMPLETED,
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
                    sessionOutcome = SESSION_OUTCOME_DRIFTED,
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
                    sessionOutcome = SESSION_OUTCOME_UNNECESSARY,
                    durationSeconds = 5,
                ),
            ).toSummary()

            assertEquals(5, summary.total)
            assertEquals(3, summary.continueCount)
            assertEquals(2, summary.dismissCount)
            assertEquals(155, summary.trackedSeconds)
            assertEquals(3, summary.impulseOpenCount)
            assertEquals(5, summary.todayTotal)
            assertEquals(3, summary.todayContinueCount)
            assertEquals(2, summary.todayDismissCount)
            assertEquals(155, summary.todayTrackedSeconds)
            assertEquals(3, summary.todayImpulseOpenCount)
            assertEquals(55, summary.todayBalanceScore)
            assertEquals(1, summary.reviewCompletedCount)
            assertEquals(1, summary.reviewDriftedCount)
            assertEquals(1, summary.reviewUnnecessaryCount)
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
            assertEquals(
                mapOf(
                    "哔哩哔哩" to Triple(0, 100, 0),
                    "飞书" to Triple(100, 0, 62),
                    "微信" to Triple(100, 0, 30),
                ),
                summary.targetEffectiveness.associate {
                    it.label to Triple(it.continueRate, it.dismissRate, it.averageDurationSeconds)
                },
            )
            assertEquals(
                listOf(
                    HourRiskSummary(
                        label = "15:00-15:59",
                        total = 1,
                        continueRate = 100,
                        impulseRate = 100,
                        trackedSeconds = 30,
                    ),
                    HourRiskSummary(
                        label = "13:00-13:59",
                        total = 1,
                        continueRate = 0,
                        impulseRate = 100,
                        trackedSeconds = 0,
                    ),
                    HourRiskSummary(
                        label = "14:00-14:59",
                        total = 1,
                        continueRate = 0,
                        impulseRate = 100,
                        trackedSeconds = 0,
                    ),
                ),
                summary.highRiskHours,
            )
        } finally {
            ClockHolder.clock = originalClock
        }
    }

    @Test
    fun summary_uses_uncategorized_fallback_for_blank_categories() {
        val originalClock = ClockHolder.clock
        try {
            ClockHolder.clock = Clock.fixed(Instant.parse("2026-04-21T20:00:00Z"), ZoneOffset.UTC)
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
            assertEquals(1, summary.todayTotal)
        } finally {
            ClockHolder.clock = originalClock
        }
    }

    @Test
    fun summary_normalizes_decision_text_for_aggregates() {
        val originalClock = ClockHolder.clock
        try {
            ClockHolder.clock = Clock.fixed(Instant.parse("2026-04-21T20:00:00Z"), ZoneOffset.UTC)
            val summary = listOf(
                UsageLogEntry(
                    timestamp = "2026-04-21T10:00:00Z",
                    ruleId = "1",
                    ruleName = "飞书",
                    packageName = "com.ss.android.lark",
                    appLabel = "飞书",
                    decision = " Continue ",
                    dismissedToHome = false,
                    intentionCategory = IntentionCategories.CasualBrowsing.wireValue,
                    durationSeconds = 45,
                ),
                UsageLogEntry(
                    timestamp = "2026-04-21T11:00:00Z",
                    ruleId = "2",
                    ruleName = "小红书",
                    packageName = "com.xhs.app",
                    appLabel = "小红书",
                    decision = " DISMISS ",
                    dismissedToHome = true,
                    intentionCategory = IntentionCategories.BoredProcrastinating.wireValue,
                ),
                UsageLogEntry(
                    timestamp = "2026-04-21T12:00:00Z",
                    ruleId = "3",
                    ruleName = "未知",
                    packageName = "com.example.unknown",
                    appLabel = "未知",
                    decision = "unknown",
                    dismissedToHome = false,
                    intentionCategory = IntentionCategories.CasualBrowsing.wireValue,
                ),
            ).toSummary()

            assertEquals(3, summary.total)
            assertEquals(1, summary.continueCount)
            assertEquals(1, summary.dismissCount)
            assertEquals(1, summary.todayContinueCount)
            assertEquals(1, summary.todayDismissCount)
            assertEquals(3, summary.todayImpulseOpenCount)
            assertEquals(33, summary.todayBalanceScore)
            assertEquals(
                mapOf(
                    "飞书" to listOf(1, 1, 0, 45),
                    "小红书" to listOf(1, 0, 1, 0),
                    "未知" to listOf(1, 0, 0, 0),
                ),
                summary.targetEffectiveness.associate {
                    it.label to listOf(
                        it.total,
                        it.continueCount,
                        it.dismissCount,
                        it.averageDurationSeconds,
                    )
                },
            )
            assertEquals(
                listOf(
                    HourRiskSummary(
                        label = "10:00-10:59",
                        total = 1,
                        continueRate = 100,
                        impulseRate = 100,
                        trackedSeconds = 45,
                    ),
                    HourRiskSummary(
                        label = "11:00-11:59",
                        total = 1,
                        continueRate = 0,
                        impulseRate = 100,
                        trackedSeconds = 0,
                    ),
                    HourRiskSummary(
                        label = "12:00-12:59",
                        total = 1,
                        continueRate = 0,
                        impulseRate = 100,
                        trackedSeconds = 0,
                    ),
                ),
                summary.highRiskHours,
            )
        } finally {
            ClockHolder.clock = originalClock
        }
    }

    @Test
    fun summary_normalizes_whitespace_in_target_labels() {
        val originalClock = ClockHolder.clock
        try {
            ClockHolder.clock = Clock.fixed(Instant.parse("2026-04-21T20:00:00Z"), ZoneOffset.UTC)
            val summary = listOf(
                UsageLogEntry(
                    timestamp = "2026-04-21T12:00:00Z",
                    ruleId = "1",
                    ruleName = "飞书",
                    packageName = "com.ss.android.lark",
                    appLabel = " 飞书 ",
                    decision = Decision.CONTINUE.wireValue,
                    dismissedToHome = false,
                    durationSeconds = 20,
                ),
                UsageLogEntry(
                    timestamp = "2026-04-21T13:00:00Z",
                    ruleId = "2",
                    ruleName = "飞书",
                    packageName = "com.ss.android.lark",
                    appLabel = "飞书",
                    decision = Decision.DISMISS.wireValue,
                    dismissedToHome = true,
                ),
                UsageLogEntry(
                    timestamp = "2026-04-21T14:00:00Z",
                    ruleId = "3",
                    ruleName = " 知乎 ",
                    packageName = "com.zhihu.android",
                    appLabel = "   ",
                    decision = Decision.DISMISS.wireValue,
                    dismissedToHome = true,
                ),
                UsageLogEntry(
                    timestamp = "2026-04-21T15:00:00Z",
                    ruleId = "4",
                    ruleName = "知乎",
                    packageName = "com.zhihu.android",
                    appLabel = "",
                    decision = Decision.DISMISS.wireValue,
                    dismissedToHome = true,
                ),
                UsageLogEntry(
                    timestamp = "2026-04-21T16:00:00Z",
                    ruleId = "5",
                    ruleName = "   ",
                    packageName = " com.example.reader ",
                    appLabel = " ",
                    decision = Decision.DISMISS.wireValue,
                    dismissedToHome = true,
                ),
                UsageLogEntry(
                    timestamp = "2026-04-21T17:00:00Z",
                    ruleId = "6",
                    ruleName = "",
                    packageName = "com.example.reader",
                    appLabel = "",
                    decision = Decision.DISMISS.wireValue,
                    dismissedToHome = true,
                ),
            ).toSummary()

            assertEquals(
                mapOf("com.example.reader" to 2, "知乎" to 2, "飞书" to 2),
                summary.topTargets.associate { it.label to it.count },
            )
            assertEquals(
                mapOf("com.example.reader" to 2, "知乎" to 2, "飞书" to 2),
                summary.targetEffectiveness.associate { it.label to it.total },
            )
        } finally {
            ClockHolder.clock = originalClock
        }
    }

    @Test
    fun rule_matches_package_name_case_insensitively() {
        val rule = AppRule(name = "飞书", packageName = "com.SS.android.Lark")
        assertTrue(rule.matches("com.ss.android.lark"))
    }

    @Test
    fun summary_today_metrics_ignore_previous_day_entries() {
        val originalClock = ClockHolder.clock
        try {
            ClockHolder.clock = Clock.fixed(Instant.parse("2026-04-21T20:00:00Z"), ZoneOffset.UTC)
            val summary = listOf(
                UsageLogEntry(
                    timestamp = "2026-04-20T23:00:00Z",
                    ruleId = "1",
                    ruleName = "知乎",
                    packageName = "com.zhihu.android",
                    appLabel = "知乎",
                    decision = Decision.CONTINUE.wireValue,
                    dismissedToHome = false,
                    intentionCategory = IntentionCategories.Research.wireValue,
                    durationSeconds = 90,
                ),
                UsageLogEntry(
                    timestamp = "2026-04-21T10:00:00Z",
                    ruleId = "2",
                    ruleName = "微信",
                    packageName = "com.tencent.mm",
                    appLabel = "微信",
                    decision = Decision.DISMISS.wireValue,
                    dismissedToHome = true,
                    intentionCategory = IntentionCategories.BoredProcrastinating.wireValue,
                ),
            ).toSummary()

            assertEquals(2, summary.total)
            assertEquals(1, summary.todayTotal)
            assertEquals(0, summary.todayContinueCount)
            assertEquals(1, summary.todayDismissCount)
            assertEquals(0, summary.todayTrackedSeconds)
            assertEquals(1, summary.todayImpulseOpenCount)
        } finally {
            ClockHolder.clock = originalClock
        }
    }

    @Test
    fun summary_ignores_negative_durations_in_aggregates() {
        val originalClock = ClockHolder.clock
        try {
            ClockHolder.clock = Clock.fixed(Instant.parse("2026-04-21T20:00:00Z"), ZoneOffset.UTC)
            val summary = listOf(
                UsageLogEntry(
                    timestamp = "2026-04-21T10:00:00Z",
                    ruleId = "1",
                    ruleName = "知乎",
                    packageName = "com.zhihu.android",
                    appLabel = "知乎",
                    decision = Decision.CONTINUE.wireValue,
                    dismissedToHome = false,
                    intentionCategory = IntentionCategories.CasualBrowsing.wireValue,
                    durationSeconds = -30,
                ),
            ).toSummary()

            assertEquals(0, summary.trackedSeconds)
            assertEquals(0, summary.todayTrackedSeconds)
            assertEquals(0, summary.targetEffectiveness.single().averageDurationSeconds)
            assertEquals(0, summary.highRiskHours.single().trackedSeconds)
        } finally {
            ClockHolder.clock = originalClock
        }
    }

    @Test
    fun summary_counts_cross_midnight_continue_session_in_today_bucket() {
        val originalClock = ClockHolder.clock
        try {
            ClockHolder.clock = Clock.fixed(Instant.parse("2026-04-22T12:00:00Z"), ZoneOffset.UTC)
            val summary = listOf(
                UsageLogEntry(
                    timestamp = "2026-04-21T23:59:50Z",
                    ruleId = "1",
                    ruleName = "小红书",
                    packageName = "com.xhs.app",
                    appLabel = "小红书",
                    decision = Decision.CONTINUE.wireValue,
                    dismissedToHome = false,
                    intentionCategory = IntentionCategories.BoredProcrastinating.wireValue,
                    sessionOutcome = SESSION_OUTCOME_COMPLETED,
                    usageStartedAt = "2026-04-21T23:59:55Z",
                    usageEndedAt = "2026-04-22T00:05:05Z",
                    durationSeconds = 310,
                ),
            ).toSummary()

            assertEquals(1, summary.total)
            assertEquals(310, summary.trackedSeconds)
            assertEquals(1, summary.todayTotal)
            assertEquals(1, summary.todayContinueCount)
            assertEquals(0, summary.todayDismissCount)
            assertEquals(305, summary.todayTrackedSeconds)
            assertEquals(1, summary.todayImpulseOpenCount)
            assertEquals(28, summary.todayBalanceScore)
            assertEquals(310, summary.targetEffectiveness.single().averageDurationSeconds)
            assertEquals("23:00-23:59", summary.highRiskHours.single().label)
            assertEquals(1, summary.reviewCompletedCount)
        } finally {
            ClockHolder.clock = originalClock
        }
    }

    @Test
    fun summary_high_risk_hours_omits_non_impulse_only_history() {
        val originalClock = ClockHolder.clock
        try {
            ClockHolder.clock = Clock.fixed(Instant.parse("2026-04-21T20:00:00Z"), ZoneOffset.UTC)
            val summary = listOf(
                UsageLogEntry(
                    timestamp = "2026-04-21T09:00:00Z",
                    ruleId = "1",
                    ruleName = "飞书",
                    packageName = "com.ss.android.lark",
                    appLabel = "飞书",
                    decision = Decision.CONTINUE.wireValue,
                    dismissedToHome = false,
                    intentionCategory = IntentionCategories.ReplyMessages.wireValue,
                    durationSeconds = 60,
                ),
                UsageLogEntry(
                    timestamp = "2026-04-21T09:15:00Z",
                    ruleId = "2",
                    ruleName = "浏览器",
                    packageName = "com.android.chrome",
                    appLabel = "浏览器",
                    decision = Decision.DISMISS.wireValue,
                    dismissedToHome = true,
                    intentionCategory = IntentionCategories.Research.wireValue,
                ),
            ).toSummary()

            assertEquals(emptyList<HourRiskSummary>(), summary.highRiskHours)
        } finally {
            ClockHolder.clock = originalClock
        }
    }

    @Test
    fun summary_high_risk_hours_rounds_fractional_rates_consistently() {
        val originalClock = ClockHolder.clock
        try {
            ClockHolder.clock = Clock.fixed(Instant.parse("2026-04-21T20:00:00Z"), ZoneOffset.UTC)
            val summary = listOf(
                UsageLogEntry(
                    timestamp = "2026-04-21T10:00:00Z",
                    ruleId = "1",
                    ruleName = "小红书",
                    packageName = "com.xhs.app",
                    appLabel = "小红书",
                    decision = Decision.DISMISS.wireValue,
                    dismissedToHome = true,
                    intentionCategory = IntentionCategories.CasualBrowsing.wireValue,
                ),
                UsageLogEntry(
                    timestamp = "2026-04-21T10:10:00Z",
                    ruleId = "2",
                    ruleName = "抖音",
                    packageName = "com.ss.android.ugc.aweme",
                    appLabel = "抖音",
                    decision = Decision.DISMISS.wireValue,
                    dismissedToHome = true,
                    intentionCategory = IntentionCategories.BoredProcrastinating.wireValue,
                ),
                UsageLogEntry(
                    timestamp = "2026-04-21T10:20:00Z",
                    ruleId = "3",
                    ruleName = "微信",
                    packageName = "com.tencent.mm",
                    appLabel = "微信",
                    decision = Decision.CONTINUE.wireValue,
                    dismissedToHome = false,
                    intentionCategory = IntentionCategories.ReplyMessages.wireValue,
                    durationSeconds = 45,
                ),
            ).toSummary()

            assertEquals(
                listOf(
                    HourRiskSummary(
                        label = "10:00-10:59",
                        total = 3,
                        continueRate = 33,
                        impulseRate = 67,
                        trackedSeconds = 45,
                    ),
                ),
                summary.highRiskHours,
            )
        } finally {
            ClockHolder.clock = originalClock
        }
    }
}
