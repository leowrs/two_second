package com.leowrs.twosecond.android.service

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.AccessibilityServiceInfo
import android.content.ComponentName
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.provider.Settings
import android.util.Log
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityManager
import android.widget.Toast
import com.leowrs.twosecond.android.BuildConfig
import com.leowrs.twosecond.android.data.TriggerStateSnapshot
import com.leowrs.twosecond.android.data.TwoSecondStore
import com.leowrs.twosecond.android.data.loadLaunchableApps
import com.leowrs.twosecond.android.model.ActiveUsageSession
import com.leowrs.twosecond.android.model.AppRule
import com.leowrs.twosecond.android.model.Decision
import com.leowrs.twosecond.android.model.UsageLogEntry
import com.leowrs.twosecond.android.model.buildInterventionReceipt
import com.leowrs.twosecond.android.model.progressiveDelaySeconds
import com.leowrs.twosecond.android.model.toSummary
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import java.time.Duration
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId

class FocusGuardAccessibilityService : AccessibilityService() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private lateinit var store: TwoSecondStore
    private lateinit var overlayController: InterventionOverlayController

    private var rules: List<AppRule> = emptyList()
    private var recentLogs: List<UsageLogEntry> = emptyList()
    private var currentForegroundPackage: String? = null
    private var activeSession: ActiveUsageSession? = null
    private var reinterventionJob: Job? = null
    private var pendingSessionExitJob: Job? = null
    private var pendingSessionExitPackage: String? = null
    private var pendingRulePackageAfterReview: String? = null
    private var dailyTriggerDate: LocalDate? = null
    private val dailyTriggerCounts = mutableMapOf<String, Int>()
    private val lastTriggeredAt = mutableMapOf<String, Instant>()
    private var homePackageNames: Set<String> = emptySet()
    private var launchablePackageNames: Set<String> = emptySet()

    override fun onServiceConnected() {
        store = TwoSecondStore.from(this)
        overlayController = InterventionOverlayController(this, ::handleOverlayDecision)
        homePackageNames = resolveHomePackageNames(packageManager)
        launchablePackageNames = loadLaunchableApps(packageManager)
            .mapTo(mutableSetOf()) { it.packageName }
        runBlocking {
            recentLogs = store.logsFlow.first()
            restoreDailyTriggerCounts(
                today = Instant.now().atZone(ZoneId.systemDefault()).toLocalDate(),
                snapshot = store.triggerStateFlow.first(),
            )
        }
        scope.launch {
            store.rulesFlow.collectLatest { latestRules ->
                rules = latestRules
            }
        }
        scope.launch {
            store.logsFlow.collectLatest { latestLogs ->
                recentLogs = latestLogs
            }
        }
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        val accessibilityEvent = event ?: return
        val packageName = accessibilityEvent.packageName?.toString()?.trim().orEmpty()
        val returnedToActiveSession = shouldClearPendingSessionExit(
            eventType = accessibilityEvent.eventType,
            observedPackageName = packageName,
            activeSessionPackageName = activeSession?.packageName,
        )
        if (returnedToActiveSession) {
            clearPendingSessionExitAfterReturnToActiveSession()
        }
        if (BuildConfig.DEBUG) {
            Log.d(
                TAG,
                "event type=${accessibilityEvent.eventType} package=$packageName " +
                    "previous=$currentForegroundPackage active=${activeSession?.packageName} " +
                    "pending=$pendingSessionExitPackage overlay=${overlayController.isShowing} rules=${rules.size}",
            )
        }
        val transition = determineForegroundTransition(
            eventType = accessibilityEvent.eventType,
            observedPackageName = packageName,
            previousPackageName = currentForegroundPackage,
            appPackageName = applicationContext.packageName,
            overlayShowing = overlayController.isShowing,
            activeSessionPackageName = activeSession?.packageName,
            rulePackageNames = rules.mapTo(mutableSetOf()) { it.packageName },
            homePackageNames = homePackageNames,
            launchablePackageNames = launchablePackageNames,
            pendingExitPackageName = pendingSessionExitPackage,
        )
        if (BuildConfig.DEBUG) {
            Log.d(TAG, "transition package=$packageName result=$transition")
        }
        if (transition.shouldDeferActiveSessionExit) {
            schedulePendingSessionExit(packageName)
            return
        }
        if (!transition.shouldAdvanceForeground) {
            return
        }
        clearPendingSessionExit()

        val now = Instant.now()
        val reviewShown = if (transition.shouldCompleteActiveSession) {
            completeActiveSessionIfNeeded(packageName, now)
        } else {
            false
        }
        currentForegroundPackage = packageName
        if (activeSession?.packageName?.equals(packageName, ignoreCase = true) == true) {
            scheduleReinterventionCheck()
        }
        if (reviewShown) {
            pendingRulePackageAfterReview = if (transition.shouldCheckRules) packageName else null
            return
        }
        pendingRulePackageAfterReview = null

        if (!transition.shouldCheckRules) {
            return
        }

        presentInterventionForPackage(packageName, now)
    }

    override fun onInterrupt() = Unit

    override fun onDestroy() {
        if (::overlayController.isInitialized) {
            overlayController.dismissImmediate()
        }
        reinterventionJob?.cancel()
        reinterventionJob = null
        pendingSessionExitJob?.cancel()
        scope.cancel()
        super.onDestroy()
    }

    private fun schedulePendingSessionExit(packageName: String) {
        if (activeSession == null || packageName.isBlank()) {
            return
        }
        if (pendingSessionExitPackage.equals(packageName, ignoreCase = true)) {
            return
        }
        reinterventionJob?.cancel()
        reinterventionJob = null
        pendingSessionExitJob?.cancel()
        pendingSessionExitPackage = packageName
        pendingSessionExitJob = scope.launch {
            delay(SESSION_EXIT_CONFIRMATION_MILLIS)
            if (pendingSessionExitPackage.equals(packageName, ignoreCase = true)) {
                confirmPendingSessionExit(packageName)
            }
        }
    }

    private fun confirmPendingSessionExit(packageName: String) {
        val session = activeSession
        pendingSessionExitPackage = null
        pendingSessionExitJob = null
        if (session == null || session.packageName.equals(packageName, ignoreCase = true)) {
            return
        }

        val now = Instant.now()
        val reviewShown = completeActiveSessionIfNeeded(packageName, now)
        currentForegroundPackage = packageName
        if (reviewShown) {
            pendingRulePackageAfterReview = if (shouldCheckRulesForPackage(packageName)) packageName else null
            return
        }
        pendingRulePackageAfterReview = null
        if (shouldCheckRulesForPackage(packageName)) {
            presentInterventionForPackage(packageName, now)
        }
    }

    private fun clearPendingSessionExitAfterReturnToActiveSession() {
        val hadPendingExit = pendingSessionExitPackage != null
        clearPendingSessionExit()
        if (hadPendingExit) {
            scheduleReinterventionCheck()
        }
    }

    private fun clearPendingSessionExit() {
        pendingSessionExitJob?.cancel()
        pendingSessionExitJob = null
        pendingSessionExitPackage = null
    }

    private fun shouldCheckRulesForPackage(packageName: String): Boolean {
        return packageName.isNotBlank() && !packageName.equals(applicationContext.packageName, ignoreCase = true)
    }

    private fun presentInterventionForPackage(packageName: String, now: Instant) {
        val rule = rules.firstOrNull { it.matches(packageName) } ?: return
        if (!rule.isActiveAt(now)) {
            return
        }
        if (rule.hasActiveTemporaryException(now)) {
            return
        }
        val lastTriggered = lastTriggeredAt[rule.id]
        if (lastTriggered != null && Duration.between(lastTriggered, now).seconds < rule.cooldownSeconds) {
            return
        }

        val triggerCountToday = previewNextTriggerCount(rule.id, now)
        val appLabel = resolveAppLabel(packageName)
        if (rule.isDailyLimitExceeded(triggerCountToday)) {
            commitTriggerCount(rule.id, now, triggerCountToday)
            lastTriggeredAt[rule.id] = now
            val entry = buildDismissLogEntry(
                rule = rule,
                packageName = packageName,
                appLabel = appLabel,
                triggeredAt = now,
                intentionCategory = "无聊/拖延",
                intention = "已达到每日上限",
            )
            scope.launch {
                store.appendLog(entry)
                recentLogs = store.logsFlow.first()
                Toast.makeText(
                    applicationContext,
                    buildInterventionReceipt(recentLogs.toSummary()),
                    Toast.LENGTH_SHORT,
                ).show()
            }
            if (rule.dismissToHome) {
                performGlobalAction(GLOBAL_ACTION_HOME)
            }
            return
        }
        val shown = overlayController.show(
            rule = rule,
            appLabel = appLabel,
            effectiveDelaySeconds = progressiveDelaySeconds(rule.delaySeconds, triggerCountToday),
            triggerCountToday = triggerCountToday,
        )
        if (shown) {
            commitTriggerCount(rule.id, now, triggerCountToday)
            lastTriggeredAt[rule.id] = now
        }
    }

    private fun handleOverlayDecision(decision: Decision, intentionCategory: String, intention: String) {
        val packageName = currentForegroundPackage ?: return
        val rule = rules.firstOrNull { it.matches(packageName) } ?: return
        val appLabel = resolveAppLabel(packageName)
        val triggeredAt = Instant.now()

        if (decision == Decision.CONTINUE) {
            if (continueActiveSessionAfterReintervention(intentionCategory, intention, triggeredAt)) {
                return
            }
            val nextAt = nextReinterventionAt(rule, triggeredAt)
            activeSession = ActiveUsageSession(
                rule = rule,
                packageName = packageName,
                appLabel = appLabel,
                triggeredAt = triggeredAt,
                startedAt = triggeredAt,
                intention = intention,
                intentionCategory = intentionCategory,
                nextReinterventionAt = nextAt,
            )
            scheduleReinterventionCheck()
            return
        }

        reinterventionJob?.cancel()
        completeActiveSessionFromReinterventionIfNeeded(triggeredAt)
        val entry = buildDismissLogEntry(rule, packageName, appLabel, triggeredAt, intentionCategory, intention)
        scope.launch {
            store.appendLog(entry)
            recentLogs = store.logsFlow.first()
            Toast.makeText(
                applicationContext,
                buildInterventionReceipt(recentLogs.toSummary()),
                Toast.LENGTH_SHORT,
            ).show()
        }

        if (rule.dismissToHome) {
            performGlobalAction(GLOBAL_ACTION_HOME)
        }
    }

    private fun completeActiveSessionIfNeeded(nextPackageName: String, now: Instant): Boolean {
        val session = activeSession ?: return false
        if (session.packageName.equals(nextPackageName, ignoreCase = true)) {
            return false
        }
        val durationSeconds = maxOf(1L, Duration.between(session.startedAt, now).seconds).toInt()
        val reviewShown = overlayController.showSessionReview(session.appLabel, durationSeconds) { outcome ->
            val entry = buildCompletedSessionLogEntry(session, now, durationSeconds, outcome)
            scope.launch {
                store.appendLog(entry)
                recentLogs = store.logsFlow.first()
                Toast.makeText(
                    applicationContext,
                    buildInterventionReceipt(recentLogs.toSummary()),
                    Toast.LENGTH_SHORT,
                ).show()
            }
            val followUpPackage = pendingRulePackageAfterReview
            pendingRulePackageAfterReview = null
            if (!followUpPackage.isNullOrBlank() &&
                followUpPackage.equals(currentForegroundPackage, ignoreCase = true)
            ) {
                presentInterventionForPackage(followUpPackage, Instant.now())
            }
        }
        if (!reviewShown) {
            scheduleReinterventionCheck()
            return false
        }
        reinterventionJob?.cancel()
        clearPendingSessionExit()
        activeSession = null
        return true
    }

    private fun scheduleReinterventionCheck() {
        reinterventionJob?.cancel()
        val nextAt = activeSession?.nextReinterventionAt ?: return
        val waitMillis = Duration.between(Instant.now(), nextAt).toMillis().coerceAtLeast(0)
        reinterventionJob = scope.launch {
            delay(waitMillis)
            presentReinterventionIfStillActive()
        }
    }

    private fun presentReinterventionIfStillActive() {
        val session = activeSession ?: return
        if (!session.packageName.equals(currentForegroundPackage, ignoreCase = true)) {
            return
        }
        val now = Instant.now()
        val triggerCountToday = previewNextTriggerCount(session.rule.id, now)
        val shown = overlayController.show(
            rule = session.rule,
            appLabel = session.appLabel,
            effectiveDelaySeconds = progressiveDelaySeconds(session.rule.delaySeconds, triggerCountToday),
            triggerCountToday = triggerCountToday,
        )
        if (shown) {
            commitTriggerCount(session.rule.id, now, triggerCountToday)
            lastTriggeredAt[session.rule.id] = now
        }
    }

    private fun continueActiveSessionAfterReintervention(
        intentionCategory: String,
        intention: String,
        continuedAt: Instant,
    ): Boolean {
        val session = activeSession ?: return false
        if (!session.packageName.equals(currentForegroundPackage, ignoreCase = true)) {
            return false
        }
        activeSession = session.copy(
            intention = intention,
            intentionCategory = intentionCategory,
            nextReinterventionAt = nextReinterventionAt(session.rule, continuedAt),
        )
        scheduleReinterventionCheck()
        return true
    }

    private fun completeActiveSessionFromReinterventionIfNeeded(now: Instant) {
        val session = activeSession ?: return
        if (!session.packageName.equals(currentForegroundPackage, ignoreCase = true)) {
            return
        }
        val durationSeconds = maxOf(1L, Duration.between(session.startedAt, now).seconds).toInt()
        val reviewShown = overlayController.showSessionReview(session.appLabel, durationSeconds) { outcome ->
            val entry = buildCompletedSessionLogEntry(session, now, durationSeconds, outcome)
            scope.launch {
                store.appendLog(entry)
                recentLogs = store.logsFlow.first()
            }
        }
        if (!reviewShown) {
            scheduleReinterventionCheck()
            return
        }
        activeSession = null
    }

    private fun resolveAppLabel(packageName: String): String {
        return runCatching {
            val applicationInfo = packageManager.getApplicationInfo(packageName, 0)
            packageManager.getApplicationLabel(applicationInfo).toString()
        }.getOrDefault(packageName)
    }

    private fun previewNextTriggerCount(ruleId: String, now: Instant): Int {
        val today = now.atZone(ZoneId.systemDefault()).toLocalDate()
        if (dailyTriggerDate != today) {
            restoreDailyTriggerCounts(today, TriggerStateSnapshot())
        }
        return (dailyTriggerCounts[ruleId] ?: 0) + 1
    }

    private fun commitTriggerCount(ruleId: String, now: Instant, triggerCountToday: Int) {
        val today = now.atZone(ZoneId.systemDefault()).toLocalDate()
        if (dailyTriggerDate != today) {
            restoreDailyTriggerCounts(today, TriggerStateSnapshot())
        }
        dailyTriggerCounts[ruleId] = triggerCountToday
        runBlocking {
            store.saveTriggerState(
                TriggerStateSnapshot(
                    date = today.toString(),
                    counts = dailyTriggerCounts.toMap(),
                ),
            )
        }
    }

    private fun restoreDailyTriggerCounts(today: LocalDate, snapshot: TriggerStateSnapshot) {
        dailyTriggerDate = today
        dailyTriggerCounts.clear()
        val restored = if (snapshot.date == today.toString()) {
            snapshot.counts
        } else {
            buildDailyTriggerCounts(recentLogs, today, ZoneId.systemDefault())
        }
        restored.forEach { (ruleId, count) ->
            dailyTriggerCounts[ruleId] = count
        }
    }

    companion object {
        fun isEnabled(serviceContext: android.content.Context): Boolean {
            val componentName = ComponentName(
                serviceContext,
                FocusGuardAccessibilityService::class.java,
            ).flattenToString()
            val accessibilityManager = serviceContext.getSystemService(AccessibilityManager::class.java)
            val activeServiceIds = accessibilityManager?.let(::enabledAccessibilityServiceIds)
            val accessibilityEnabled = Settings.Secure.getInt(
                serviceContext.contentResolver,
                Settings.Secure.ACCESSIBILITY_ENABLED,
                0,
            ) == 1
            val enabledServices = Settings.Secure.getString(
                serviceContext.contentResolver,
                Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES,
            ).orEmpty()
            return resolveAccessibilityServiceEnabled(
                componentName = componentName,
                activeServiceIds = activeServiceIds,
                accessibilityEnabled = accessibilityEnabled,
                enabledServicesSetting = enabledServices,
            )
        }

        fun buildAccessibilitySettingsIntent(): Intent {
            return Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
        }
    }
}

internal fun resolveAccessibilityServiceEnabled(
    componentName: String,
    activeServiceIds: List<String>?,
    accessibilityEnabled: Boolean,
    enabledServicesSetting: String,
): Boolean {
    if (activeServiceIds != null && containsAccessibilityService(componentName, activeServiceIds)) {
        return true
    }
    if (!accessibilityEnabled) {
        return false
    }
    return containsAccessibilityService(componentName, enabledServicesSetting.split(':'))
}

internal fun enabledAccessibilityServiceIds(accessibilityManager: AccessibilityManager): List<String> {
    return accessibilityManager.getEnabledAccessibilityServiceList(AccessibilityServiceInfo.FEEDBACK_ALL_MASK)
        .mapNotNull { serviceInfo ->
            serviceInfo.id?.trim()?.takeIf { it.isNotBlank() }
                ?: serviceInfo.resolveInfo?.serviceInfo?.let { info ->
                    ComponentName(info.packageName, info.name).flattenToString()
                }
        }
        .distinct()
}

internal fun resolveHomePackageNames(packageManager: PackageManager): Set<String> {
    val intent = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME)
    val resolveInfos = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
        packageManager.queryIntentActivities(
            intent,
            PackageManager.ResolveInfoFlags.of(PackageManager.MATCH_DEFAULT_ONLY.toLong()),
        )
    } else {
        @Suppress("DEPRECATION")
        packageManager.queryIntentActivities(intent, PackageManager.MATCH_DEFAULT_ONLY)
    }
    return resolveInfos
        .mapNotNull { info -> info.activityInfo?.packageName?.trim()?.takeIf { it.isNotBlank() } }
        .toSet()
}

internal fun containsAccessibilityService(
    componentName: String,
    serviceIds: Iterable<String>,
): Boolean {
    return serviceIds.any { serviceId ->
        serviceId.trim().equals(componentName, ignoreCase = true)
    }
}

internal fun buildDismissLogEntry(
    rule: AppRule,
    packageName: String,
    appLabel: String,
    triggeredAt: Instant,
    intentionCategory: String,
    intention: String,
): UsageLogEntry {
    return UsageLogEntry(
        timestamp = triggeredAt.toString(),
        ruleId = rule.id,
        ruleName = rule.name,
        packageName = packageName,
        appLabel = appLabel,
        decision = Decision.DISMISS.wireValue,
        dismissedToHome = rule.dismissToHome,
        intention = intention,
        intentionCategory = intentionCategory,
    )
}

internal fun buildCompletedSessionLogEntry(
    session: ActiveUsageSession,
    endedAt: Instant,
    durationSeconds: Int = maxOf(1L, Duration.between(session.startedAt, endedAt).seconds).toInt(),
    sessionOutcome: String = "",
): UsageLogEntry {
    return UsageLogEntry(
        timestamp = session.triggeredAt.toString(),
        ruleId = session.rule.id,
        ruleName = session.rule.name,
        packageName = session.packageName,
        appLabel = session.appLabel,
        decision = Decision.CONTINUE.wireValue,
        dismissedToHome = false,
        intention = session.intention,
        intentionCategory = session.intentionCategory,
        sessionOutcome = sessionOutcome,
        usageStartedAt = session.startedAt.toString(),
        usageEndedAt = endedAt.toString(),
        durationSeconds = durationSeconds,
    )
}

internal fun nextReinterventionAt(rule: AppRule, startedAt: Instant): Instant? {
    if (rule.reinterventionSeconds <= 0) {
        return null
    }
    return startedAt.plusSeconds(rule.reinterventionSeconds.toLong())
}

internal fun buildDailyTriggerCounts(
    logs: List<UsageLogEntry>,
    today: LocalDate,
    zoneId: ZoneId,
): Map<String, Int> {
    val counts = mutableMapOf<String, Int>()
    logs.forEach { entry ->
        val logDate = runCatching { Instant.parse(entry.timestamp).atZone(zoneId).toLocalDate() }.getOrNull()
        val ruleId = entry.ruleId.trim()
        if (logDate == today && ruleId.isNotBlank()) {
            counts[ruleId] = (counts[ruleId] ?: 0) + 1
        }
    }
    return counts
}

private const val SESSION_EXIT_CONFIRMATION_MILLIS = 700L
private const val TAG = "FocusGuardService"
