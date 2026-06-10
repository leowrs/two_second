package com.leowrs.twosecond.android.model

import java.time.Clock
import java.time.Duration
import java.time.Instant
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale
import java.util.UUID

const val DEFAULT_PROMPT_TITLE = "先停两秒"
const val DEFAULT_PROMPT_BODY = "你刚打开了 {app}。现在具体要做什么？"
const val DEFAULT_CONTINUE_LABEL = "继续使用"
const val DEFAULT_DISMISS_LABEL = "先不用"
const val DEFAULT_DELAY_SECONDS = 8
const val DEFAULT_COOLDOWN_SECONDS = 45
const val DEFAULT_REINTERVENTION_SECONDS = 180
const val UNCATEGORIZED_INTENTION_LABEL = "未分类"
const val SESSION_OUTCOME_COMPLETED = "完成了"
const val SESSION_OUTCOME_DRIFTED = "跑偏了"
const val SESSION_OUTCOME_UNNECESSARY = "没必要打开"
val SUPPORTED_SESSION_OUTCOMES = listOf(
    SESSION_OUTCOME_COMPLETED,
    SESSION_OUTCOME_DRIFTED,
    SESSION_OUTCOME_UNNECESSARY,
)

data class RuleTemplate(
    val id: String,
    val label: String,
    val promptTitle: String,
    val promptBody: String,
    val continueLabel: String,
    val dismissLabel: String,
    val delaySeconds: Int,
    val cooldownSeconds: Int,
    val reinterventionSeconds: Int = DEFAULT_REINTERVENTION_SECONDS,
    val dismissToHome: Boolean = true,
)

data class RulePackItem(
    val appLabel: String,
    val packageName: String,
    val templateId: String,
)

data class RulePack(
    val id: String,
    val label: String,
    val description: String,
    val items: List<RulePackItem>,
)

val RULE_TEMPLATES = listOf(
    RuleTemplate(
        id = "chat-reply",
        label = "聊天回复",
        promptTitle = "先回这条消息",
        promptBody = "你刚打开了 {app}。先写清楚你具体要回复哪一条消息。",
        continueLabel = "带着目标继续",
        dismissLabel = "先不回复",
        delaySeconds = 8,
        cooldownSeconds = 45,
        reinterventionSeconds = DEFAULT_REINTERVENTION_SECONDS,
        dismissToHome = true,
    ),
    RuleTemplate(
        id = "work-checkin",
        label = "工作处理",
        promptTitle = "只处理这件工作",
        promptBody = "你刚打开了 {app}。先确认这次要处理的工作事项，不要顺手扩散到别的任务。",
        continueLabel = "只做这件事",
        dismissLabel = "稍后再处理",
        delaySeconds = 6,
        cooldownSeconds = 30,
        reinterventionSeconds = DEFAULT_REINTERVENTION_SECONDS,
        dismissToHome = false,
    ),
    RuleTemplate(
        id = "research-browse",
        label = "查资料",
        promptTitle = "先写要查什么",
        promptBody = "你刚打开了 {app}。先写清楚要查的关键词、页面或资料，不要漫无目的地逛。",
        continueLabel = "查完就走",
        dismissLabel = "先不开",
        delaySeconds = 10,
        cooldownSeconds = 60,
        reinterventionSeconds = DEFAULT_REINTERVENTION_SECONDS,
        dismissToHome = true,
    ),
    RuleTemplate(
        id = "short-video",
        label = "短视频防刷",
        promptTitle = "别直接刷下去",
        promptBody = "你刚打开了 {app}。如果真有要看的内容，先写清楚具体目标；没有就现在退出。",
        continueLabel = "看完就停",
        dismissLabel = "现在退出",
        delaySeconds = 12,
        cooldownSeconds = 90,
        reinterventionSeconds = DEFAULT_REINTERVENTION_SECONDS,
        dismissToHome = true,
    ),
)

const val DEFAULT_RULE_PACK_ID = "focus-starter"

val RULE_PACKS = listOf(
    RulePack(
        id = DEFAULT_RULE_PACK_ID,
        label = "常用分心应用包",
        description = "自动匹配本机已安装的聊天、工作、资料检索和短视频类应用。",
        items = listOf(
            RulePackItem(appLabel = "微信", packageName = "com.tencent.mm", templateId = "chat-reply"),
            RulePackItem(appLabel = "飞书", packageName = "com.ss.android.lark", templateId = "work-checkin"),
            RulePackItem(appLabel = "知乎", packageName = "com.zhihu.android", templateId = "research-browse"),
            RulePackItem(appLabel = "哔哩哔哩", packageName = "tv.danmaku.bili", templateId = "short-video"),
            RulePackItem(appLabel = "抖音", packageName = "com.ss.android.ugc.aweme", templateId = "short-video"),
            RulePackItem(appLabel = "小红书", packageName = "com.xingin.xhs", templateId = "short-video"),
        ),
    ),
)

fun progressiveDelaySeconds(baseDelaySeconds: Int, triggerCountToday: Int): Int {
    val safeBaseDelay = maxOf(baseDelaySeconds, 0)
    if (triggerCountToday <= 1) {
        return safeBaseDelay
    }
    val extraSeconds = minOf(12, maxOf(triggerCountToday - 1, 0) * 4)
    return safeBaseDelay + extraSeconds
}

fun applyRuleTemplate(rule: AppRule, templateId: String): AppRule {
    val template = RULE_TEMPLATES.firstOrNull { it.id == templateId } ?: return rule
    return rule.copy(
        promptTitle = template.promptTitle,
        promptBody = template.promptBody,
        continueLabel = template.continueLabel,
        dismissLabel = template.dismissLabel,
        delaySeconds = template.delaySeconds,
        cooldownSeconds = template.cooldownSeconds,
        reinterventionSeconds = template.reinterventionSeconds,
        dismissToHome = template.dismissToHome,
    )
}

fun buildRulePackRules(
    packId: String,
    installedApps: List<InstalledApp>,
    existingRules: List<AppRule>,
): List<AppRule> {
    val pack = RULE_PACKS.firstOrNull { it.id == packId } ?: return emptyList()
    val installedByPackage = installedApps.associateBy { it.packageName.lowercase() }
    val existingPackages = existingRules.map { it.packageName.lowercase() }.toSet()
    return pack.items.mapNotNull { item ->
        val installed = installedByPackage[item.packageName.lowercase()] ?: return@mapNotNull null
        if (installed.packageName.lowercase() in existingPackages) {
            return@mapNotNull null
        }
        applyRuleTemplate(
            AppRule.defaultForApp(
                packageName = installed.packageName,
                appLabel = installed.label.ifBlank { item.appLabel },
            ),
            item.templateId,
        )
    }
}

fun calculateBalanceScore(
    total: Int,
    dismiss: Int,
    impulse: Int,
    reviewCompleted: Int,
    reviewUnnecessary: Int,
    reviewTotal: Int,
): Int {
    if (total <= 0) {
        return 0
    }
    val dismissPct = roundedPercentage(dismiss, total)
    val focusPct = 100 - roundedPercentage(impulse, total)
    val reviewFocusPct = if (reviewTotal > 0) {
        roundedPercentage(reviewCompleted + reviewUnnecessary, reviewTotal)
    } else {
        50
    }
    var score = ((dismissPct * 35) + (focusPct * 25) + (reviewFocusPct * 25)) / 100
    score += minOf(total, 5) * 3
    return score.coerceIn(0, 100)
}

fun buildInterventionReceipt(summary: AppSummary): String {
    return "今日已拦截 ${summary.todayTotal} 次 · 冲动打开 ${summary.todayImpulseOpenCount} 次 · 平衡分 ${summary.todayBalanceScore}"
}

data class IntentionCategoryOption(
    val wireValue: String,
    val label: String = wireValue,
)

object IntentionCategories {
    val ReplyMessages = IntentionCategoryOption("回复消息")
    val HandleWork = IntentionCategoryOption("处理工作")
    val Research = IntentionCategoryOption("查资料")
    val CheckNotifications = IntentionCategoryOption("看通知")
    val CasualBrowsing = IntentionCategoryOption("随便看看")
    val BoredProcrastinating = IntentionCategoryOption("无聊/拖延")

    val supported: List<IntentionCategoryOption> = listOf(
        ReplyMessages,
        HandleWork,
        Research,
        CheckNotifications,
        CasualBrowsing,
        BoredProcrastinating,
    )

    private val labelsByWireValue = supported.associate { it.wireValue to it.label }
    val impulseOpenCategories: Set<String> = setOf(CasualBrowsing.wireValue, BoredProcrastinating.wireValue)

    fun displayLabelFor(wireValue: String): String {
        return labelsByWireValue[wireValue]?.takeIf { it.isNotBlank() } ?: UNCATEGORIZED_INTENTION_LABEL
    }
}

enum class Decision(val wireValue: String) {
    CONTINUE("continue"),
    DISMISS("dismiss"),
}

data class AppRule(
    val id: String = UUID.randomUUID().toString(),
    val name: String,
    val packageName: String,
    val promptTitle: String = DEFAULT_PROMPT_TITLE,
    val promptBody: String = DEFAULT_PROMPT_BODY,
    val continueLabel: String = DEFAULT_CONTINUE_LABEL,
    val dismissLabel: String = DEFAULT_DISMISS_LABEL,
    val delaySeconds: Int = DEFAULT_DELAY_SECONDS,
    val cooldownSeconds: Int = DEFAULT_COOLDOWN_SECONDS,
    val reinterventionSeconds: Int = DEFAULT_REINTERVENTION_SECONDS,
    val dailyLimit: Int = 0,
    val snoozeMinutes: Int = 15,
    val activeStartTime: String = "",
    val activeEndTime: String = "",
    val temporaryExceptionUntil: String = "",
    val dismissToHome: Boolean = true,
    val enabled: Boolean = true,
) {
    fun matches(packageName: String): Boolean {
        return enabled && this.packageName.equals(packageName, ignoreCase = true)
    }

    fun hasActiveTemporaryException(now: Instant): Boolean {
        val until = instantOrNull(temporaryExceptionUntil) ?: return false
        return until.isAfter(now)
    }

    fun isActiveAt(now: Instant, zoneId: ZoneId = ZoneId.systemDefault()): Boolean {
        return isWithinActiveWindow(
            startText = activeStartTime,
            endText = activeEndTime,
            current = now.atZone(zoneId).toLocalTime(),
        )
    }

    fun isDailyLimitExceeded(triggerCountToday: Int): Boolean {
        return dailyLimit > 0 && triggerCountToday > dailyLimit
    }

    companion object {
        fun defaultForApp(packageName: String, appLabel: String): AppRule {
            return AppRule(
                name = appLabel.ifBlank { packageName },
                packageName = packageName,
            )
        }
    }
}

fun isWithinActiveWindow(startText: String, endText: String, current: LocalTime): Boolean {
    val start = localTimeOrNull(startText) ?: return true
    val end = localTimeOrNull(endText) ?: return true
    val currentMinute = current.withSecond(0).withNano(0)
    if (start == end) {
        return true
    }
    if (start.isBefore(end)) {
        return !currentMinute.isBefore(start) && currentMinute.isBefore(end)
    }
    return !currentMinute.isBefore(start) || currentMinute.isBefore(end)
}

data class UsageLogEntry(
    val timestamp: String,
    val ruleId: String,
    val ruleName: String,
    val packageName: String,
    val appLabel: String,
    val decision: String,
    val dismissedToHome: Boolean,
    val intention: String = "",
    val intentionCategory: String = "",
    val sessionOutcome: String = "",
    val usageStartedAt: String = "",
    val usageEndedAt: String = "",
    val durationSeconds: Int = 0,
)

data class ActiveUsageSession(
    val rule: AppRule,
    val packageName: String,
    val appLabel: String,
    val triggeredAt: Instant,
    val startedAt: Instant,
    val intention: String,
    val intentionCategory: String = "",
    val nextReinterventionAt: Instant? = null,
)

data class InstalledApp(
    val packageName: String,
    val label: String,
)

data class AppSummary(
    val total: Int = 0,
    val continueCount: Int = 0,
    val dismissCount: Int = 0,
    val trackedSeconds: Int = 0,
    val todayTotal: Int = 0,
    val todayContinueCount: Int = 0,
    val todayDismissCount: Int = 0,
    val todayTrackedSeconds: Int = 0,
    val todayImpulseOpenCount: Int = 0,
    val todayBalanceScore: Int = 0,
    val reviewCompletedCount: Int = 0,
    val reviewDriftedCount: Int = 0,
    val reviewUnnecessaryCount: Int = 0,
    val topCategories: List<SummaryCount> = emptyList(),
    val topTargets: List<SummaryCount> = emptyList(),
    val targetEffectiveness: List<TargetEffectivenessSummary> = emptyList(),
    val highRiskHours: List<HourRiskSummary> = emptyList(),
    val impulseOpenCount: Int = 0,
)

data class SummaryCount(
    val label: String,
    val count: Int,
)

data class TargetEffectivenessSummary(
    val label: String,
    val total: Int,
    val continueCount: Int,
    val dismissCount: Int,
    val continueRate: Int,
    val dismissRate: Int,
    val averageDurationSeconds: Int,
)

data class HourRiskSummary(
    val label: String,
    val total: Int,
    val continueRate: Int,
    val impulseRate: Int,
    val trackedSeconds: Int,
)

data class MainUiState(
    val isAccessibilityServiceEnabled: Boolean = false,
    val rules: List<AppRule> = emptyList(),
    val logs: List<UsageLogEntry> = emptyList(),
    val installedApps: List<InstalledApp> = emptyList(),
    val summary: AppSummary = AppSummary(),
)

internal object ClockHolder {
    var clock: Clock = Clock.systemDefaultZone()
}

fun List<UsageLogEntry>.toSummary(): AppSummary {
    val today = LocalDate.now(ClockHolder.clock)
    val todayEntries = filter { it.countsForDate(today) }
    val todayReviewEntries = todayEntries.filter { it.sessionOutcome in SUPPORTED_SESSION_OUTCOMES }
    return AppSummary(
        total = size,
        continueCount = count { it.normalizedDecision() == Decision.CONTINUE.wireValue },
        dismissCount = count { it.normalizedDecision() == Decision.DISMISS.wireValue },
        trackedSeconds = sumOf { it.safeDurationSeconds() },
        todayTotal = todayEntries.size,
        todayContinueCount = todayEntries.count { it.normalizedDecision() == Decision.CONTINUE.wireValue },
        todayDismissCount = todayEntries.count { it.normalizedDecision() == Decision.DISMISS.wireValue },
        todayTrackedSeconds = todayEntries.sumOf { it.trackedSecondsForDate(today) },
        todayImpulseOpenCount = todayEntries.count { it.intentionCategory in IntentionCategories.impulseOpenCategories },
        todayBalanceScore = calculateBalanceScore(
            total = todayEntries.size,
            dismiss = todayEntries.count { it.normalizedDecision() == Decision.DISMISS.wireValue },
            impulse = todayEntries.count { it.intentionCategory in IntentionCategories.impulseOpenCategories },
            reviewCompleted = todayReviewEntries.count { it.sessionOutcome == SESSION_OUTCOME_COMPLETED },
            reviewUnnecessary = todayReviewEntries.count { it.sessionOutcome == SESSION_OUTCOME_UNNECESSARY },
            reviewTotal = todayReviewEntries.size,
        ),
        reviewCompletedCount = count { it.sessionOutcome == SESSION_OUTCOME_COMPLETED },
        reviewDriftedCount = count { it.sessionOutcome == SESSION_OUTCOME_DRIFTED },
        reviewUnnecessaryCount = count { it.sessionOutcome == SESSION_OUTCOME_UNNECESSARY },
        topCategories = summarizeCounts(limit = 3) { IntentionCategories.displayLabelFor(it.intentionCategory) },
        topTargets = summarizeCounts(limit = 3) { it.targetLabel() },
        targetEffectiveness = summarizeTargetEffectiveness(limit = 3),
        highRiskHours = summarizeHighRiskHours(limit = 3),
        impulseOpenCount = count { it.intentionCategory in IntentionCategories.impulseOpenCategories },
    )
}

private inline fun <T> List<T>.summarizeCounts(
    limit: Int,
    crossinline labelSelector: (T) -> String,
): List<SummaryCount> {
    return groupingBy { labelSelector(it).ifBlank { UNCATEGORIZED_INTENTION_LABEL } }
        .eachCount()
        .entries
        .sortedWith(compareByDescending<Map.Entry<String, Int>> { it.value }.thenBy { it.key })
        .take(limit)
        .map { SummaryCount(label = it.key, count = it.value) }
}

private fun List<UsageLogEntry>.summarizeTargetEffectiveness(limit: Int): List<TargetEffectivenessSummary> {
    val metrics = linkedMapOf<String, MutableTargetEffectiveness>()
    forEach { entry ->
        val label = entry.targetLabel().ifBlank { return@forEach }
        val current = metrics.getOrPut(label) { MutableTargetEffectiveness() }
        current.total += 1
        when (entry.normalizedDecision()) {
            Decision.CONTINUE.wireValue -> {
                current.continueCount += 1
                current.trackedSeconds += entry.safeDurationSeconds()
            }
            Decision.DISMISS.wireValue -> current.dismissCount += 1
        }
    }
    return metrics.entries
        .sortedWith(compareByDescending<Map.Entry<String, MutableTargetEffectiveness>> { it.value.total }.thenBy { it.key })
        .take(limit)
        .map { (label, value) ->
            TargetEffectivenessSummary(
                label = label,
                total = value.total,
                continueCount = value.continueCount,
                dismissCount = value.dismissCount,
                continueRate = ((value.continueCount.toDouble() / value.total.toDouble()) * 100).toInt(),
                dismissRate = ((value.dismissCount.toDouble() / value.total.toDouble()) * 100).toInt(),
                averageDurationSeconds = if (value.continueCount > 0) {
                    (value.trackedSeconds.toDouble() / value.continueCount.toDouble()).toInt()
                } else {
                    0
                },
            )
        }
}

private fun List<UsageLogEntry>.summarizeHighRiskHours(limit: Int): List<HourRiskSummary> {
    val metrics = linkedMapOf<Int, MutableHourRisk>()
    forEach { entry ->
        val hour = entry.localHourOrNull() ?: return@forEach
        val current = metrics.getOrPut(hour) { MutableHourRisk() }
        current.total += 1
        if (entry.normalizedDecision() == Decision.CONTINUE.wireValue) {
            current.continueCount += 1
            current.trackedSeconds += entry.safeDurationSeconds()
        }
        if (entry.intentionCategory in IntentionCategories.impulseOpenCategories) {
            current.impulseCount += 1
        }
    }
    return metrics.entries
        .asSequence()
        .filter { it.value.impulseCount > 0 }
        .sortedWith(
            compareByDescending<Map.Entry<Int, MutableHourRisk>> {
                roundedPercentage(it.value.impulseCount, it.value.total)
            }.thenByDescending {
                roundedPercentage(it.value.continueCount, it.value.total)
            }.thenByDescending { it.value.total }
                .thenBy { it.key }
        )
        .take(limit)
        .map { (hour, value) ->
            HourRiskSummary(
                label = "%02d:00-%02d:59".format(hour, hour),
                total = value.total,
                continueRate = roundedPercentage(value.continueCount, value.total),
                impulseRate = roundedPercentage(value.impulseCount, value.total),
                trackedSeconds = value.trackedSeconds,
            )
        }.toList()
}

fun formatPrompt(template: String, appLabel: String, packageName: String): String {
    return template
        .replace("{app}", appLabel)
        .replace("{package}", packageName)
}

fun formatDuration(seconds: Int): String {
    if (seconds <= 0) {
        return "0秒"
    }
    val duration = Duration.ofSeconds(seconds.toLong())
    val hours = duration.toHours()
    val minutes = duration.minusHours(hours).toMinutes()
    val remainingSeconds = duration.minusHours(hours).minusMinutes(minutes).seconds
    return buildString {
        if (hours > 0) append("${hours}小时")
        if (minutes > 0) append("${minutes}分")
        if (remainingSeconds > 0 || isEmpty()) append("${remainingSeconds}秒")
    }
}

fun formatTimestamp(instantText: String): String {
    return try {
        val formatter = DateTimeFormatter.ofPattern("MM-dd HH:mm")
            .withZone(ZoneId.systemDefault())
        formatter.format(Instant.parse(instantText))
    } catch (_: Exception) {
        instantText
    }
}

private fun UsageLogEntry.localDateOrNull(): LocalDate? {
    return instantOrNull(timestamp)?.atZone(ClockHolder.clock.zone)?.toLocalDate()
}

private fun UsageLogEntry.localHourOrNull(): Int? {
    return instantOrNull(timestamp)?.atZone(ClockHolder.clock.zone)?.hour
}

private fun UsageLogEntry.countsForDate(targetDate: LocalDate): Boolean {
    if (trackedSecondsForDate(targetDate) > 0) {
        return true
    }
    return localDateOrNull() == targetDate
}

private fun UsageLogEntry.trackedSecondsForDate(targetDate: LocalDate): Int {
    if (durationSeconds <= 0) {
        return 0
    }
    val startedAt = instantOrNull(usageStartedAt)
    val endedAt = instantOrNull(usageEndedAt)
    if (startedAt != null && endedAt != null && endedAt.isAfter(startedAt)) {
        val zone = ClockHolder.clock.zone
        val dayStart = targetDate.atStartOfDay(zone).toInstant()
        val dayEnd = targetDate.plusDays(1).atStartOfDay(zone).toInstant()
        val overlapStart = if (startedAt.isAfter(dayStart)) startedAt else dayStart
        val overlapEnd = if (endedAt.isBefore(dayEnd)) endedAt else dayEnd
        if (overlapEnd.isAfter(overlapStart)) {
            return Duration.between(overlapStart, overlapEnd).seconds.toInt()
        }
        return 0
    }
    return if (localDateOrNull() == targetDate) durationSeconds else 0
}

private fun UsageLogEntry.safeDurationSeconds(): Int {
    return durationSeconds.coerceAtLeast(0)
}

private fun UsageLogEntry.normalizedDecision(): String {
    return decision.trim().lowercase(Locale.ROOT)
}

private fun UsageLogEntry.targetLabel(): String {
    return appLabel.trim().ifBlank {
        ruleName.trim().ifBlank {
            packageName.trim()
        }
    }
}

private fun instantOrNull(value: String): Instant? {
    return try {
        Instant.parse(value)
    } catch (_: Exception) {
        null
    }
}

private fun localTimeOrNull(value: String): LocalTime? {
    return try {
        LocalTime.parse(value.trim()).withSecond(0).withNano(0)
    } catch (_: Exception) {
        null
    }
}

private fun roundedPercentage(count: Int, total: Int): Int {
    if (total <= 0) {
        return 0
    }
    return ((count * 100) + (total / 2)) / total
}

private data class MutableTargetEffectiveness(
    var total: Int = 0,
    var continueCount: Int = 0,
    var dismissCount: Int = 0,
    var trackedSeconds: Int = 0,
)

private data class MutableHourRisk(
    var total: Int = 0,
    var continueCount: Int = 0,
    var impulseCount: Int = 0,
    var trackedSeconds: Int = 0,
)
