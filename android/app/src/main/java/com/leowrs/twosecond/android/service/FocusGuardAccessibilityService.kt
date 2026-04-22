package com.leowrs.twosecond.android.service

import android.accessibilityservice.AccessibilityService
import android.content.ComponentName
import android.content.Intent
import android.provider.Settings
import android.view.accessibility.AccessibilityEvent
import com.leowrs.twosecond.android.data.TwoSecondStore
import com.leowrs.twosecond.android.model.ActiveUsageSession
import com.leowrs.twosecond.android.model.AppRule
import com.leowrs.twosecond.android.model.Decision
import com.leowrs.twosecond.android.model.UsageLogEntry
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.launch
import java.time.Duration
import java.time.Instant

class FocusGuardAccessibilityService : AccessibilityService() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private lateinit var store: TwoSecondStore
    private lateinit var overlayController: InterventionOverlayController

    private var rules: List<AppRule> = emptyList()
    private var currentForegroundPackage: String? = null
    private var activeSession: ActiveUsageSession? = null
    private var pendingRulePackageAfterReview: String? = null
    private val lastTriggeredAt = mutableMapOf<String, Instant>()

    override fun onServiceConnected() {
        store = TwoSecondStore.from(this)
        overlayController = InterventionOverlayController(this, ::handleOverlayDecision)
        scope.launch {
            store.rulesFlow.collectLatest { latestRules ->
                rules = latestRules
            }
        }
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        val accessibilityEvent = event ?: return
        val packageName = accessibilityEvent.packageName?.toString()?.trim().orEmpty()
        val transition = determineForegroundTransition(
            observedPackageName = packageName,
            previousPackageName = currentForegroundPackage,
            appPackageName = applicationContext.packageName,
            overlayShowing = overlayController.isShowing,
        )
        if (!transition.shouldAdvanceForeground) {
            return
        }

        val now = Instant.now()
        val reviewShown = completeActiveSessionIfNeeded(packageName, now)
        currentForegroundPackage = packageName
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
        scope.cancel()
        super.onDestroy()
    }

    private fun presentInterventionForPackage(packageName: String, now: Instant) {
        val rule = rules.firstOrNull { it.matches(packageName) } ?: return
        val lastTriggered = lastTriggeredAt[rule.id]
        if (lastTriggered != null && Duration.between(lastTriggered, now).seconds < rule.cooldownSeconds) {
            return
        }

        lastTriggeredAt[rule.id] = now
        val appLabel = resolveAppLabel(packageName)
        overlayController.show(rule, appLabel)
    }

    private fun handleOverlayDecision(decision: Decision, intentionCategory: String, intention: String) {
        val packageName = currentForegroundPackage ?: return
        val rule = rules.firstOrNull { it.matches(packageName) } ?: return
        val appLabel = resolveAppLabel(packageName)
        val triggeredAt = Instant.now()

        if (decision == Decision.CONTINUE) {
            activeSession = ActiveUsageSession(
                rule = rule,
                packageName = packageName,
                appLabel = appLabel,
                triggeredAt = triggeredAt,
                startedAt = triggeredAt,
                intention = intention,
                intentionCategory = intentionCategory,
            )
            return
        }

        scope.launch {
            store.appendLog(buildDismissLogEntry(rule, packageName, appLabel, triggeredAt, intentionCategory, intention))
        }

        if (rule.dismissToHome) {
            performGlobalAction(GLOBAL_ACTION_HOME)
        }
    }

    private fun completeActiveSessionIfNeeded(nextPackageName: String, now: Instant): Boolean {
        val session = activeSession ?: return false
        if (session.packageName == nextPackageName) {
            return false
        }
        activeSession = null

        val durationSeconds = maxOf(1L, Duration.between(session.startedAt, now).seconds).toInt()
        overlayController.showSessionReview(session.appLabel, durationSeconds) { outcome ->
            scope.launch {
                store.appendLog(buildCompletedSessionLogEntry(session, now, durationSeconds, outcome))
            }
            val followUpPackage = pendingRulePackageAfterReview
            pendingRulePackageAfterReview = null
            if (!followUpPackage.isNullOrBlank() &&
                followUpPackage.equals(currentForegroundPackage, ignoreCase = true)
            ) {
                presentInterventionForPackage(followUpPackage, Instant.now())
            }
        }
        return true
    }

    private fun resolveAppLabel(packageName: String): String {
        return runCatching {
            val applicationInfo = packageManager.getApplicationInfo(packageName, 0)
            packageManager.getApplicationLabel(applicationInfo).toString()
        }.getOrDefault(packageName)
    }

    companion object {
        fun isEnabled(serviceContext: android.content.Context): Boolean {
            val enabledServices = Settings.Secure.getString(
                serviceContext.contentResolver,
                Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES,
            ).orEmpty()
            val componentName = ComponentName(
                serviceContext,
                FocusGuardAccessibilityService::class.java,
            ).flattenToString()
            return enabledServices
                .split(':')
                .any { it.equals(componentName, ignoreCase = true) }
        }

        fun buildAccessibilitySettingsIntent(): Intent {
            return Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
        }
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
