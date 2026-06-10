package com.leowrs.twosecond.android.service

import com.leowrs.twosecond.android.model.ActiveUsageSession
import com.leowrs.twosecond.android.model.AppRule
import com.leowrs.twosecond.android.model.Decision
import com.leowrs.twosecond.android.model.IntentionCategories
import com.leowrs.twosecond.android.model.UsageLogEntry
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneOffset

class FocusGuardAccessibilityServiceTest {
    @Test
    fun resolve_accessibility_service_enabled_prefers_active_service_list() {
        val componentName = "com.leowrs.twosecond.android/com.leowrs.twosecond.android.service.FocusGuardAccessibilityService"

        val enabled = resolveAccessibilityServiceEnabled(
            componentName = componentName,
            activeServiceIds = listOf(
                "com.example/.OtherService",
                componentName,
            ),
            accessibilityEnabled = false,
            enabledServicesSetting = "",
        )

        assertTrue(enabled)
    }

    @Test
    fun resolve_accessibility_service_enabled_returns_true_when_service_is_only_configured_in_settings() {
        val componentName = "com.leowrs.twosecond.android/com.leowrs.twosecond.android.service.FocusGuardAccessibilityService"

        val enabled = resolveAccessibilityServiceEnabled(
            componentName = componentName,
            activeServiceIds = emptyList(),
            accessibilityEnabled = true,
            enabledServicesSetting = componentName,
        )

        assertTrue(enabled)
    }

    @Test
    fun resolve_accessibility_service_enabled_falls_back_to_settings_when_active_list_is_unavailable() {
        val componentName = "com.leowrs.twosecond.android/com.leowrs.twosecond.android.service.FocusGuardAccessibilityService"

        val enabled = resolveAccessibilityServiceEnabled(
            componentName = componentName,
            activeServiceIds = null,
            accessibilityEnabled = true,
            enabledServicesSetting = "com.example/.OtherService:${componentName.uppercase()}",
        )

        assertTrue(enabled)
    }

    @Test
    fun resolve_accessibility_service_enabled_returns_false_when_accessibility_is_disabled() {
        val componentName = "com.leowrs.twosecond.android/com.leowrs.twosecond.android.service.FocusGuardAccessibilityService"

        val enabled = resolveAccessibilityServiceEnabled(
            componentName = componentName,
            activeServiceIds = emptyList(),
            accessibilityEnabled = false,
            enabledServicesSetting = componentName,
        )

        assertFalse(enabled)
    }

    @Test
    fun build_dismiss_log_entry_keeps_category_and_free_text() {
        val rule = AppRule(
            id = "rule-1",
            name = "微信",
            packageName = "com.tencent.mm",
            dismissToHome = true,
        )
        val entry = buildDismissLogEntry(
            rule = rule,
            packageName = rule.packageName,
            appLabel = "微信",
            triggeredAt = Instant.parse("2026-04-22T01:00:00Z"),
            intentionCategory = IntentionCategories.CheckNotifications.wireValue,
            intention = "看完老板发来的通知就退出",
        )

        assertEquals(Decision.DISMISS.wireValue, entry.decision)
        assertEquals(IntentionCategories.CheckNotifications.wireValue, entry.intentionCategory)
        assertEquals("看完老板发来的通知就退出", entry.intention)
        assertTrue(entry.dismissedToHome)
    }

    @Test
    fun build_completed_session_log_entry_keeps_category_text_and_duration() {
        val session = ActiveUsageSession(
            rule = AppRule(
                id = "rule-2",
                name = "飞书",
                packageName = "com.ss.android.lark",
            ),
            packageName = "com.ss.android.lark",
            appLabel = "飞书",
            triggeredAt = Instant.parse("2026-04-22T02:00:00Z"),
            startedAt = Instant.parse("2026-04-22T02:00:05Z"),
            intention = "回复项目群里的发布确认",
            intentionCategory = IntentionCategories.ReplyMessages.wireValue,
        )

        val entry = buildCompletedSessionLogEntry(
            session = session,
            endedAt = Instant.parse("2026-04-22T02:01:20Z"),
            sessionOutcome = "完成了",
        )

        assertEquals(Decision.CONTINUE.wireValue, entry.decision)
        assertEquals(IntentionCategories.ReplyMessages.wireValue, entry.intentionCategory)
        assertEquals("回复项目群里的发布确认", entry.intention)
        assertEquals("完成了", entry.sessionOutcome)
        assertEquals(75, entry.durationSeconds)
        assertFalse(entry.dismissedToHome)
    }

    @Test
    fun build_completed_session_log_entry_clamps_duration_to_at_least_one_second() {
        val moment = Instant.parse("2026-04-22T03:00:00Z")
        val session = ActiveUsageSession(
            rule = AppRule(
                id = "rule-3",
                name = "知乎",
                packageName = "com.zhihu.android",
            ),
            packageName = "com.zhihu.android",
            appLabel = "知乎",
            triggeredAt = moment,
            startedAt = moment,
            intention = "查一个 API 文档示例",
            intentionCategory = IntentionCategories.Research.wireValue,
        )

        val entry = buildCompletedSessionLogEntry(session = session, endedAt = moment)

        assertEquals(1, entry.durationSeconds)
    }

    @Test
    fun next_reintervention_at_uses_rule_interval_and_allows_disabling() {
        val startedAt = Instant.parse("2026-04-22T03:00:00Z")

        assertEquals(
            Instant.parse("2026-04-22T03:03:00Z"),
            nextReinterventionAt(
                AppRule(
                    name = "微信",
                    packageName = "com.tencent.mm",
                    reinterventionSeconds = 180,
                ),
                startedAt,
            ),
        )
        assertEquals(
            null,
            nextReinterventionAt(
                AppRule(
                    name = "微信",
                    packageName = "com.tencent.mm",
                    reinterventionSeconds = 0,
                ),
                startedAt,
            ),
        )
    }

    @Test
    fun build_daily_trigger_counts_restores_today_counts_per_rule() {
        val counts = buildDailyTriggerCounts(
            logs = listOf(
                UsageLogEntry(
                    timestamp = "2026-04-22T01:00:00Z",
                    ruleId = "rule-1",
                    ruleName = "微信",
                    packageName = "com.tencent.mm",
                    appLabel = "微信",
                    decision = Decision.DISMISS.wireValue,
                    dismissedToHome = true,
                ),
                UsageLogEntry(
                    timestamp = "2026-04-22T02:00:00Z",
                    ruleId = "rule-1",
                    ruleName = "微信",
                    packageName = "com.tencent.mm",
                    appLabel = "微信",
                    decision = Decision.CONTINUE.wireValue,
                    dismissedToHome = false,
                ),
                UsageLogEntry(
                    timestamp = "2026-04-22T03:00:00Z",
                    ruleId = "rule-2",
                    ruleName = "知乎",
                    packageName = "com.zhihu.android",
                    appLabel = "知乎",
                    decision = Decision.DISMISS.wireValue,
                    dismissedToHome = true,
                ),
                UsageLogEntry(
                    timestamp = "2026-04-21T23:00:00Z",
                    ruleId = "rule-1",
                    ruleName = "微信",
                    packageName = "com.tencent.mm",
                    appLabel = "微信",
                    decision = Decision.DISMISS.wireValue,
                    dismissedToHome = true,
                ),
            ),
            today = LocalDate.of(2026, 4, 22),
            zoneId = ZoneOffset.UTC,
        )

        assertEquals(mapOf("rule-1" to 2, "rule-2" to 1), counts)
    }

    @Test
    fun build_daily_trigger_counts_ignores_blank_rule_ids() {
        val counts = buildDailyTriggerCounts(
            logs = listOf(
                UsageLogEntry(
                    timestamp = "2026-04-22T01:00:00Z",
                    ruleId = "",
                    ruleName = "坏日志",
                    packageName = "com.example.bad",
                    appLabel = "坏日志",
                    decision = Decision.DISMISS.wireValue,
                    dismissedToHome = true,
                ),
                UsageLogEntry(
                    timestamp = "2026-04-22T02:00:00Z",
                    ruleId = "   ",
                    ruleName = "坏日志",
                    packageName = "com.example.bad",
                    appLabel = "坏日志",
                    decision = Decision.DISMISS.wireValue,
                    dismissedToHome = true,
                ),
                UsageLogEntry(
                    timestamp = "2026-04-22T03:00:00Z",
                    ruleId = "rule-1",
                    ruleName = "微信",
                    packageName = "com.tencent.mm",
                    appLabel = "微信",
                    decision = Decision.DISMISS.wireValue,
                    dismissedToHome = true,
                ),
            ),
            today = LocalDate.of(2026, 4, 22),
            zoneId = ZoneOffset.UTC,
        )

        assertEquals(mapOf("rule-1" to 1), counts)
    }
}
