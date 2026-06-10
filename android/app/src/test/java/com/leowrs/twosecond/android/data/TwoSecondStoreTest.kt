package com.leowrs.twosecond.android.data

import com.leowrs.twosecond.android.model.IntentionCategories
import com.leowrs.twosecond.android.model.AppRule
import com.leowrs.twosecond.android.model.DEFAULT_COOLDOWN_SECONDS
import com.leowrs.twosecond.android.model.DEFAULT_DELAY_SECONDS
import com.leowrs.twosecond.android.model.DEFAULT_REINTERVENTION_SECONDS
import com.leowrs.twosecond.android.model.ClockHolder
import com.leowrs.twosecond.android.model.DEFAULT_CONTINUE_LABEL
import com.leowrs.twosecond.android.model.DEFAULT_DISMISS_LABEL
import com.leowrs.twosecond.android.model.DEFAULT_PROMPT_BODY
import com.leowrs.twosecond.android.model.DEFAULT_PROMPT_TITLE
import com.leowrs.twosecond.android.model.HourRiskSummary
import com.leowrs.twosecond.android.model.SESSION_OUTCOME_COMPLETED
import com.leowrs.twosecond.android.model.toSummary
import com.leowrs.twosecond.android.model.UsageLogEntry
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Clock
import java.time.Instant
import java.time.ZoneOffset

class TwoSecondStoreTest {
    @Test
    fun parse_logs_keeps_backward_compatibility_when_category_is_missing() {
        val logs = parseLogs(
            """
            [
              {
                "timestamp":"2026-04-21T12:00:00Z",
                "ruleId":"rule-1",
                "ruleName":"飞书",
                "packageName":"com.ss.android.lark",
                "appLabel":"飞书",
                "decision":"continue",
                "dismissedToHome":false,
                "intention":"回复客户消息",
                "usageStartedAt":"2026-04-21T12:00:00Z",
                "usageEndedAt":"2026-04-21T12:02:00Z",
                "durationSeconds":120
              }
            ]
            """.trimIndent(),
        )

        assertEquals(1, logs.size)
        assertEquals("", logs.single().intentionCategory)
        assertEquals("", logs.single().sessionOutcome)
    }

    @Test
    fun parse_logs_reads_intention_category_from_new_rows() {
        val logs = parseLogs(
            """
            [
              {
                "timestamp":"2026-04-21T13:00:00Z",
                "ruleId":"rule-2",
                "ruleName":"知乎",
                "packageName":"com.zhihu.android",
                "appLabel":"知乎",
                "decision":"dismiss",
                "dismissedToHome":true,
                "intention":"先不看",
                "intentionCategory":"随便看看",
                "usageStartedAt":"",
                "usageEndedAt":"",
                "durationSeconds":0
              }
            ]
            """.trimIndent(),
        )

        assertEquals(1, logs.size)
        assertEquals(IntentionCategories.CasualBrowsing.wireValue, logs.single().intentionCategory)
    }

    @Test
    fun parse_logs_normalizes_decision_text_from_persistence() {
        val logs = parseLogs(
            """
            [
              {
                "timestamp":"2026-04-21T13:00:00Z",
                "ruleId":"rule-continue",
                "ruleName":"飞书",
                "packageName":"com.ss.android.lark",
                "appLabel":"飞书",
                "decision":" Continue ",
                "dismissedToHome":false,
                "durationSeconds":30
              },
              {
                "timestamp":"2026-04-21T14:00:00Z",
                "ruleId":"rule-dismiss",
                "ruleName":"知乎",
                "packageName":"com.zhihu.android",
                "appLabel":"知乎",
                "decision":" DISMISS ",
                "dismissedToHome":true,
                "durationSeconds":0
              },
              {
                "timestamp":"2026-04-21T15:00:00Z",
                "ruleId":"rule-unknown",
                "ruleName":"未知",
                "packageName":"com.example.unknown",
                "appLabel":"未知",
                "decision":" Maybe ",
                "dismissedToHome":false,
                "durationSeconds":0
              }
            ]
            """.trimIndent(),
        )

        assertEquals(listOf("continue", "dismiss", "maybe"), logs.map { it.decision })
    }

    @Test
    fun parse_logs_trims_session_outcome_from_persistence() {
        val logs = parseLogs(
            """
            [
              {
                "timestamp":"2026-04-21T13:00:00Z",
                "ruleId":"rule-completed",
                "ruleName":"飞书",
                "packageName":"com.ss.android.lark",
                "appLabel":"飞书",
                "decision":"continue",
                "dismissedToHome":false,
                "sessionOutcome":" 完成了 ",
                "durationSeconds":30
              },
              {
                "timestamp":"2026-04-21T14:00:00Z",
                "ruleId":"rule-unknown",
                "ruleName":"知乎",
                "packageName":"com.zhihu.android",
                "appLabel":"知乎",
                "decision":"continue",
                "dismissedToHome":false,
                "sessionOutcome":" 未知 ",
                "durationSeconds":10
              }
            ]
            """.trimIndent(),
        )

        assertEquals(listOf(SESSION_OUTCOME_COMPLETED, "未知"), logs.map { it.sessionOutcome })
        assertEquals(1, logs.toSummary().reviewCompletedCount)
    }

    @Test
    fun parse_logs_trims_intention_category_from_persistence() {
        val originalClock = ClockHolder.clock
        try {
            ClockHolder.clock = Clock.fixed(Instant.parse("2026-04-21T20:00:00Z"), ZoneOffset.UTC)
            val logs = parseLogs(
                """
                [
                  {
                    "timestamp":"2026-04-21T13:00:00Z",
                    "ruleId":"rule-impulse",
                    "ruleName":"知乎",
                    "packageName":"com.zhihu.android",
                    "appLabel":"知乎",
                    "decision":"dismiss",
                    "dismissedToHome":true,
                    "intentionCategory":" 随便看看 ",
                    "durationSeconds":0
                  },
                  {
                    "timestamp":"2026-04-21T14:00:00Z",
                    "ruleId":"rule-unknown-category",
                    "ruleName":"飞书",
                    "packageName":"com.ss.android.lark",
                    "appLabel":"飞书",
                    "decision":"continue",
                    "dismissedToHome":false,
                    "intentionCategory":" 乱填 ",
                    "durationSeconds":10
                  }
                ]
                """.trimIndent(),
            )
            val summary = logs.toSummary()

            assertEquals(listOf(IntentionCategories.CasualBrowsing.wireValue, "乱填"), logs.map { it.intentionCategory })
            assertEquals(1, summary.todayImpulseOpenCount)
            assertEquals(
                mapOf(
                    "未分类" to 1,
                    IntentionCategories.CasualBrowsing.wireValue to 1,
                ),
                summary.topCategories.associate { it.label to it.count },
            )
            assertEquals(
                listOf(
                    HourRiskSummary(
                        label = "13:00-13:59",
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
    fun parse_logs_trims_usage_time_fields_from_persistence() {
        val originalClock = ClockHolder.clock
        try {
            ClockHolder.clock = Clock.fixed(Instant.parse("2026-04-22T12:00:00Z"), ZoneOffset.UTC)
            val logs = parseLogs(
                """
                [
                  {
                    "timestamp":" 2026-04-21T23:59:50Z ",
                    "ruleId":"rule-cross-midnight",
                    "ruleName":"小红书",
                    "packageName":"com.xhs.app",
                    "appLabel":"小红书",
                    "decision":"continue",
                    "dismissedToHome":false,
                    "intentionCategory":"无聊/拖延",
                    "sessionOutcome":"完成了",
                    "usageStartedAt":" 2026-04-21T23:59:55Z ",
                    "usageEndedAt":" 2026-04-22T00:05:05Z ",
                    "durationSeconds":310
                  }
                ]
                """.trimIndent(),
            )

            val log = logs.single()
            assertEquals("2026-04-21T23:59:50Z", log.timestamp)
            assertEquals("2026-04-21T23:59:55Z", log.usageStartedAt)
            assertEquals("2026-04-22T00:05:05Z", log.usageEndedAt)

            val summary = logs.toSummary()
            assertEquals(1, summary.todayTotal)
            assertEquals(305, summary.todayTrackedSeconds)
            assertEquals("23:00-23:59", summary.highRiskHours.single().label)
        } finally {
            ClockHolder.clock = originalClock
        }
    }

    @Test
    fun parse_logs_normalizes_negative_duration_from_persistence() {
        val logs = parseLogs(
            """
            [
              {
                "timestamp":"2026-04-21T13:00:00Z",
                "ruleId":"rule-negative-duration",
                "ruleName":"知乎",
                "packageName":"com.zhihu.android",
                "appLabel":"知乎",
                "decision":"continue",
                "dismissedToHome":false,
                "durationSeconds":-30
              }
            ]
            """.trimIndent(),
        )

        assertEquals(1, logs.size)
        assertEquals(0, logs.single().durationSeconds)
    }

    @Test
    fun parse_logs_skips_structurally_invalid_rows_without_dropping_valid_rows() {
        val logs = parseLogs(
            """
            [
              {
                "timestamp":"2026-04-21T13:00:00Z",
                "ruleId":"rule-1",
                "ruleName":"知乎",
                "packageName":"com.zhihu.android",
                "appLabel":"知乎",
                "decision":"continue",
                "dismissedToHome":false,
                "durationSeconds":30
              },
              "not-a-log-row",
              {
                "timestamp":"2026-04-21T14:00:00Z",
                "ruleId":"rule-2",
                "ruleName":"飞书",
                "packageName":"com.ss.android.lark",
                "appLabel":"飞书",
                "decision":"dismiss",
                "dismissedToHome":true,
                "durationSeconds":0
              }
            ]
            """.trimIndent(),
        )

        assertEquals(listOf("rule-1", "rule-2"), logs.map { it.ruleId })
    }

    @Test
    fun parse_logs_returns_empty_list_for_malformed_top_level_payload() {
        assertEquals(emptyList<UsageLogEntry>(), parseLogs("not-json"))
        assertEquals(emptyList<UsageLogEntry>(), parseLogs("{"))
        assertEquals(emptyList<UsageLogEntry>(), parseLogs("""{"ruleId":"not-an-array"}"""))
    }

    @Test
    fun encode_logs_persists_intention_category() {
        val encoded = encodeLogs(
            listOf(
                UsageLogEntry(
                    timestamp = "2026-04-21T14:00:00Z",
                    ruleId = "rule-3",
                    ruleName = "微信",
                    packageName = "com.tencent.mm",
                    appLabel = "微信",
                    decision = "continue",
                    dismissedToHome = false,
                    intention = "回复一条消息",
                    intentionCategory = IntentionCategories.ReplyMessages.wireValue,
                    sessionOutcome = SESSION_OUTCOME_COMPLETED,
                    durationSeconds = 45,
                ),
            ),
        )

        assertTrue(encoded.contains("\"intentionCategory\":\"回复消息\""))
        assertTrue(encoded.contains("\"sessionOutcome\":\"完成了\""))
        assertEquals(
            IntentionCategories.ReplyMessages.wireValue,
            parseLogs(encoded).single().intentionCategory,
        )
        assertEquals(SESSION_OUTCOME_COMPLETED, parseLogs(encoded).single().sessionOutcome)
    }

    @Test
    fun encode_trigger_state_round_trips_counts() {
        val encoded = encodeTriggerState(
            TriggerStateSnapshot(
                date = "2026-04-22",
                counts = mapOf("rule-1" to 2, "rule-2" to 1),
            ),
        )

        val parsed = parseTriggerState(encoded)

        assertEquals("2026-04-22", parsed.date)
        assertEquals(mapOf("rule-1" to 2, "rule-2" to 1), parsed.counts)
    }

    @Test
    fun parse_trigger_state_skips_invalid_counts_from_persistence() {
        val parsed = parseTriggerState(
            """
            {
              "date":"2026-04-22",
              "counts":{
                "rule-1":2,
                " rule-trimmed ":4,
                "rule-duplicate":4,
                " rule-duplicate ":2,
                "rule-negative":-1,
                "rule-zero":0,
                "rule-bad":"not-a-count",
                "":3,
                "   ":5
              }
            }
            """.trimIndent(),
        )

        assertEquals("2026-04-22", parsed.date)
        assertEquals(
            mapOf("rule-1" to 2, "rule-trimmed" to 4, "rule-duplicate" to 4),
            parsed.counts,
        )
    }

    @Test
    fun parse_trigger_state_trims_persisted_date() {
        val parsed = parseTriggerState(
            """
            {
              "date":" 2026-04-22 ",
              "counts":{
                "rule-1":2
              }
            }
            """.trimIndent(),
        )
        val parsedWithBadCounts = parseTriggerState(
            """
            {
              "date":" 2026-04-22 ",
              "counts":"not-a-count-map"
            }
            """.trimIndent(),
        )

        assertEquals("2026-04-22", parsed.date)
        assertEquals(mapOf("rule-1" to 2), parsed.counts)
        assertEquals("2026-04-22", parsedWithBadCounts.date)
        assertEquals(emptyMap<String, Int>(), parsedWithBadCounts.counts)
    }

    @Test
    fun parse_trigger_state_preserves_date_when_counts_shape_is_invalid() {
        val parsed = parseTriggerState(
            """
            {
              "date":"2026-04-22",
              "counts":"not-a-count-map"
            }
            """.trimIndent(),
        )

        assertEquals("2026-04-22", parsed.date)
        assertEquals(emptyMap<String, Int>(), parsed.counts)
    }

    @Test
    fun parse_trigger_state_returns_default_for_malformed_top_level_payload() {
        assertEquals(TriggerStateSnapshot(), parseTriggerState("not-json"))
        assertEquals(TriggerStateSnapshot(), parseTriggerState("{"))
        assertEquals(TriggerStateSnapshot(), parseTriggerState("""["not-an-object"]"""))
    }

    @Test
    fun encode_rules_persists_temporary_exception_until() {
        val encoded = encodeRules(
            listOf(
                AppRule(
                    id = "rule-1",
                    name = "微信",
                    packageName = "com.tencent.mm",
                    temporaryExceptionUntil = "2026-04-22T10:15:00Z",
                ),
            ),
        )

        val parsed = parseRules(encoded).single()

        assertTrue(encoded.contains("\"temporaryExceptionUntil\":\"2026-04-22T10:15:00Z\""))
        assertEquals("2026-04-22T10:15:00Z", parsed.temporaryExceptionUntil)
    }

    @Test
    fun encode_rules_persists_reintervention_seconds_and_defaults_old_rows() {
        val encoded = encodeRules(
            listOf(
                AppRule(
                    id = "rule-2",
                    name = "知乎",
                    packageName = "com.zhihu.android",
                    reinterventionSeconds = 240,
                ),
            ),
        )

        assertTrue(encoded.contains("\"reinterventionSeconds\":240"))
        assertEquals(240, parseRules(encoded).single().reinterventionSeconds)
        assertEquals(
            180,
            parseRules(
                """
                [
                  {
                    "id":"rule-3",
                    "name":"微信",
                    "packageName":"com.tencent.mm"
                  }
                ]
                """.trimIndent(),
            ).single().reinterventionSeconds,
        )
    }

    @Test
    fun parse_rules_trims_prompt_text_and_falls_back_for_blank_values() {
        val rules = parseRules(
            """
            [
              {
                "id":"rule-trimmed",
                "name":"知乎",
                "packageName":"com.zhihu.android",
                "promptTitle":"  先想一下  ",
                "promptBody":"  你要打开 {app} 做什么？  ",
                "continueLabel":"  继续  ",
                "dismissLabel":"  退出  "
              },
              {
                "id":"rule-defaults",
                "name":"飞书",
                "packageName":"com.ss.android.lark",
                "promptTitle":"   ",
                "promptBody":" ",
                "continueLabel":"",
                "dismissLabel":"\t"
              }
            ]
            """.trimIndent(),
        )

        val trimmed = rules.first()
        assertEquals("先想一下", trimmed.promptTitle)
        assertEquals("你要打开 {app} 做什么？", trimmed.promptBody)
        assertEquals("继续", trimmed.continueLabel)
        assertEquals("退出", trimmed.dismissLabel)

        val defaults = rules.last()
        assertEquals(DEFAULT_PROMPT_TITLE, defaults.promptTitle)
        assertEquals(DEFAULT_PROMPT_BODY, defaults.promptBody)
        assertEquals(DEFAULT_CONTINUE_LABEL, defaults.continueLabel)
        assertEquals(DEFAULT_DISMISS_LABEL, defaults.dismissLabel)
    }

    @Test
    fun parse_rules_trims_time_window_and_temporary_exception_fields() {
        val parsed = parseRules(
            """
            [
              {
                "id":"rule-time-trimmed",
                "name":"小红书",
                "packageName":"com.xingin.xhs",
                "activeStartTime":" 22:00 ",
                "activeEndTime":" 07:00 ",
                "temporaryExceptionUntil":" 2026-04-22T10:15:00Z "
              }
            ]
            """.trimIndent(),
        ).single()

        assertEquals("22:00", parsed.activeStartTime)
        assertEquals("07:00", parsed.activeEndTime)
        assertEquals("2026-04-22T10:15:00Z", parsed.temporaryExceptionUntil)
        assertTrue(parsed.isActiveAt(Instant.parse("2026-04-21T23:30:00Z"), ZoneOffset.UTC))
        assertTrue(parsed.hasActiveTemporaryException(Instant.parse("2026-04-22T10:00:00Z")))
    }

    @Test
    fun encode_rules_persists_active_time_window_and_defaults_old_rows() {
        val encoded = encodeRules(
            listOf(
                AppRule(
                    id = "rule-4",
                    name = "抖音",
                    packageName = "com.ss.android.ugc.aweme",
                    dailyLimit = 2,
                    snoozeMinutes = 45,
                    activeStartTime = "22:00",
                    activeEndTime = "07:00",
                ),
            ),
        )

        val parsed = parseRules(encoded).single()

        assertTrue(encoded.contains("\"activeStartTime\":\"22:00\""))
        assertTrue(encoded.contains("\"dailyLimit\":2"))
        assertTrue(encoded.contains("\"snoozeMinutes\":45"))
        assertEquals(2, parsed.dailyLimit)
        assertEquals(45, parsed.snoozeMinutes)
        assertEquals("22:00", parsed.activeStartTime)
        assertEquals("07:00", parsed.activeEndTime)
        assertEquals(
            "",
            parseRules(
                """
                [
                  {
                    "id":"rule-5",
                    "name":"微信",
                    "packageName":"com.tencent.mm"
                  }
                ]
                """.trimIndent(),
            ).single().activeStartTime,
        )
        assertEquals(
            15,
            parseRules(
                """
                [
                  {
                    "id":"rule-6",
                    "name":"飞书",
                    "packageName":"com.ss.android.lark"
                  }
                ]
                """.trimIndent(),
            ).single().snoozeMinutes,
        )
    }

    @Test
    fun parse_rules_normalizes_negative_numeric_fields_from_persistence() {
        val parsed = parseRules(
            """
            [
              {
                "id":"rule-negative",
                "name":"坏规则",
                "packageName":"com.example.bad",
                "delaySeconds":-1,
                "cooldownSeconds":-2,
                "reinterventionSeconds":-3,
                "dailyLimit":-4,
                "snoozeMinutes":0
              }
            ]
            """.trimIndent(),
        ).single()

        assertEquals(DEFAULT_DELAY_SECONDS, parsed.delaySeconds)
        assertEquals(DEFAULT_COOLDOWN_SECONDS, parsed.cooldownSeconds)
        assertEquals(DEFAULT_REINTERVENTION_SECONDS, parsed.reinterventionSeconds)
        assertEquals(0, parsed.dailyLimit)
        assertEquals(15, parsed.snoozeMinutes)
    }

    @Test
    fun parse_rules_skips_structurally_invalid_rows_without_dropping_valid_rules() {
        val rules = parseRules(
            """
            [
              {
                "id":"rule-1",
                "name":"知乎",
                "packageName":"com.zhihu.android"
              },
              "not-a-rule-row",
              {
                "id":"rule-2",
                "name":"飞书",
                "packageName":"com.ss.android.lark"
              }
            ]
            """.trimIndent(),
        )

        assertEquals(listOf("rule-1", "rule-2"), rules.map { it.id })
    }

    @Test
    fun parse_rules_returns_empty_list_for_malformed_top_level_payload() {
        assertEquals(emptyList<AppRule>(), parseRules("not-json"))
        assertEquals(emptyList<AppRule>(), parseRules("{"))
        assertEquals(emptyList<AppRule>(), parseRules("""{"id":"not-an-array"}"""))
    }
}
