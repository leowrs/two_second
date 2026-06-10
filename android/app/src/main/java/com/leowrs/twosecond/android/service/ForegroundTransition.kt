package com.leowrs.twosecond.android.service

import android.view.accessibility.AccessibilityEvent

internal data class ForegroundTransition(
    val shouldAdvanceForeground: Boolean,
    val shouldCheckRules: Boolean,
    val shouldCompleteActiveSession: Boolean = false,
    val shouldDeferActiveSessionExit: Boolean = false,
)

private val TRANSIENT_FOREGROUND_PACKAGES = setOf(
    "android",
    "com.android.systemui",
    "com.coloros.assistantscreen",
    "com.coloros.floatassistant",
    "com.coloros.smartsidebar",
    "com.oplus.assistantscreen",
    "com.oplus.floatassistant",
    "com.oplus.smartsidebar",
)

private val ACTIVE_SESSION_COMPANION_PACKAGES = setOf(
    "com.android.documentsui",
    "com.android.gallery3d",
    "com.android.providers.media",
    "com.coloros.gallery3d",
    "com.google.android.apps.photos",
    "com.google.android.documentsui",
    "com.google.android.providers.media.module",
    "com.heytap.gallery",
    "com.huawei.photos",
    "com.miui.gallery",
    "com.miui.mediaeditor",
    "com.oneplus.gallery",
    "com.samsung.android.gallery3d",
    "com.vivo.gallery",
)

internal fun determineForegroundTransition(
    eventType: Int,
    observedPackageName: String,
    previousPackageName: String?,
    appPackageName: String,
    overlayShowing: Boolean,
    activeSessionPackageName: String? = null,
    rulePackageNames: Set<String> = emptySet(),
    homePackageNames: Set<String> = emptySet(),
    launchablePackageNames: Set<String> = emptySet(),
    pendingExitPackageName: String? = null,
): ForegroundTransition {
    val observedPackage = normalizePackageName(observedPackageName)
    val previousPackage = previousPackageName?.let(::normalizePackageName).orEmpty()
    val ownPackage = normalizePackageName(appPackageName)
    val activeSessionPackage = activeSessionPackageName?.let(::normalizePackageName).orEmpty()
    val rulePackages = rulePackageNames.mapTo(mutableSetOf(), ::normalizePackageName)
    val homePackages = homePackageNames.mapTo(mutableSetOf(), ::normalizePackageName)
    val launchablePackages = launchablePackageNames.mapTo(mutableSetOf(), ::normalizePackageName)
    val pendingExitPackage = pendingExitPackageName?.let(::normalizePackageName).orEmpty()

    if (eventType != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED ||
        observedPackage.isBlank() ||
        overlayShowing ||
        isTransientForegroundPackage(observedPackage)
    ) {
        return ForegroundTransition(
            shouldAdvanceForeground = false,
            shouldCheckRules = false,
        )
    }

    if (observedPackage == previousPackage) {
        return ForegroundTransition(
            shouldAdvanceForeground = false,
            shouldCheckRules = false,
        )
    }

    if (activeSessionPackage.isNotBlank()) {
        if (observedPackage == activeSessionPackage) {
            return ForegroundTransition(
                shouldAdvanceForeground = true,
                shouldCheckRules = false,
            )
        }
        if (observedPackage in rulePackages) {
            return ForegroundTransition(
                shouldAdvanceForeground = true,
                shouldCheckRules = true,
                shouldCompleteActiveSession = true,
            )
        }
        if (isActiveSessionCompanionPackage(observedPackage)) {
            if (pendingExitPackage.isNotBlank() &&
                isLaunchableForegroundPackage(observedPackage, launchablePackages)
            ) {
                return ForegroundTransition(
                    shouldAdvanceForeground = true,
                    shouldCheckRules = false,
                    shouldCompleteActiveSession = true,
                )
            }
            return ForegroundTransition(
                shouldAdvanceForeground = false,
                shouldCheckRules = false,
            )
        }
        if (observedPackage == ownPackage ||
            observedPackage in homePackages
        ) {
            return ForegroundTransition(
                shouldAdvanceForeground = false,
                shouldCheckRules = false,
                shouldDeferActiveSessionExit = true,
            )
        }
        if (isNonLaunchableForegroundPackage(observedPackage, launchablePackages)) {
            return ForegroundTransition(
                shouldAdvanceForeground = false,
                shouldCheckRules = false,
            )
        }
        return ForegroundTransition(
            shouldAdvanceForeground = true,
            shouldCheckRules = false,
            shouldCompleteActiveSession = true,
        )
    }

    return ForegroundTransition(
        shouldAdvanceForeground = true,
        shouldCheckRules = observedPackage != ownPackage,
    )
}

internal fun shouldClearPendingSessionExit(
    eventType: Int,
    observedPackageName: String,
    activeSessionPackageName: String?,
): Boolean {
    val activeSessionPackage = activeSessionPackageName?.let(::normalizePackageName).orEmpty()
    return eventType == AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED &&
        activeSessionPackage.isNotBlank() &&
        normalizePackageName(observedPackageName) == activeSessionPackage
}

private fun isTransientForegroundPackage(packageName: String): Boolean {
    return normalizePackageName(packageName) in TRANSIENT_FOREGROUND_PACKAGES
}

private fun isActiveSessionCompanionPackage(packageName: String): Boolean {
    return normalizePackageName(packageName) in ACTIVE_SESSION_COMPANION_PACKAGES
}

private fun isNonLaunchableForegroundPackage(packageName: String, launchablePackageNames: Set<String>): Boolean {
    return launchablePackageNames.isNotEmpty() && normalizePackageName(packageName) !in launchablePackageNames
}

private fun isLaunchableForegroundPackage(packageName: String, launchablePackageNames: Set<String>): Boolean {
    return launchablePackageNames.isNotEmpty() && normalizePackageName(packageName) in launchablePackageNames
}

private fun normalizePackageName(packageName: String): String {
    return packageName.trim().lowercase()
}
