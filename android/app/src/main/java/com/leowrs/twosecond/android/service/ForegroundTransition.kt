package com.leowrs.twosecond.android.service

internal data class ForegroundTransition(
    val shouldAdvanceForeground: Boolean,
    val shouldCheckRules: Boolean,
)

internal fun determineForegroundTransition(
    observedPackageName: String,
    previousPackageName: String?,
    appPackageName: String,
    overlayShowing: Boolean,
): ForegroundTransition {
    if (observedPackageName.isBlank() || overlayShowing) {
        return ForegroundTransition(
            shouldAdvanceForeground = false,
            shouldCheckRules = false,
        )
    }

    if (observedPackageName.equals(previousPackageName, ignoreCase = true)) {
        return ForegroundTransition(
            shouldAdvanceForeground = false,
            shouldCheckRules = false,
        )
    }

    return ForegroundTransition(
        shouldAdvanceForeground = true,
        shouldCheckRules = !observedPackageName.equals(appPackageName, ignoreCase = true),
    )
}
