package com.leowrs.twosecond.android.service

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ForegroundTransitionTest {
    @Test
    fun self_package_still_advances_foreground_state() {
        val transition = determineForegroundTransition(
            observedPackageName = "com.leowrs.twosecond.android",
            previousPackageName = "com.android.settings",
            appPackageName = "com.leowrs.twosecond.android",
            overlayShowing = false,
        )

        assertTrue(transition.shouldAdvanceForeground)
        assertFalse(transition.shouldCheckRules)
    }

    @Test
    fun returning_from_self_to_same_target_can_be_checked_again() {
        val appPackageName = "com.leowrs.twosecond.android"
        val targetPackageName = "com.android.settings"

        val toSelf = determineForegroundTransition(
            observedPackageName = appPackageName,
            previousPackageName = targetPackageName,
            appPackageName = appPackageName,
            overlayShowing = false,
        )
        val backToTarget = determineForegroundTransition(
            observedPackageName = targetPackageName,
            previousPackageName = appPackageName,
            appPackageName = appPackageName,
            overlayShowing = false,
        )

        assertTrue(toSelf.shouldAdvanceForeground)
        assertFalse(toSelf.shouldCheckRules)
        assertTrue(backToTarget.shouldAdvanceForeground)
        assertTrue(backToTarget.shouldCheckRules)
    }

    @Test
    fun same_package_is_ignored() {
        val transition = determineForegroundTransition(
            observedPackageName = "com.android.settings",
            previousPackageName = "com.android.settings",
            appPackageName = "com.leowrs.twosecond.android",
            overlayShowing = false,
        )

        assertFalse(transition.shouldAdvanceForeground)
        assertFalse(transition.shouldCheckRules)
    }
}
