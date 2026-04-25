package com.leowrs.twosecond.android.service

import android.view.accessibility.AccessibilityEvent
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ForegroundTransitionTest {
    @Test
    fun self_package_still_advances_foreground_state() {
        val transition = determineForegroundTransition(
            eventType = AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED,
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
            eventType = AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED,
            observedPackageName = appPackageName,
            previousPackageName = targetPackageName,
            appPackageName = appPackageName,
            overlayShowing = false,
        )
        val backToTarget = determineForegroundTransition(
            eventType = AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED,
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
            eventType = AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED,
            observedPackageName = "com.android.settings",
            previousPackageName = "com.android.settings",
            appPackageName = "com.leowrs.twosecond.android",
            overlayShowing = false,
        )

        assertFalse(transition.shouldAdvanceForeground)
        assertFalse(transition.shouldCheckRules)
    }

    @Test
    fun windows_changed_events_do_not_trigger_rule_checks() {
        val transition = determineForegroundTransition(
            eventType = AccessibilityEvent.TYPE_WINDOWS_CHANGED,
            observedPackageName = "com.tencent.mobileqq",
            previousPackageName = "com.android.systemui",
            appPackageName = "com.leowrs.twosecond.android",
            overlayShowing = false,
        )

        assertFalse(transition.shouldAdvanceForeground)
        assertFalse(transition.shouldCheckRules)
    }

    @Test
    fun windows_changed_from_active_session_does_not_clear_pending_exit() {
        assertFalse(
            shouldClearPendingSessionExit(
                eventType = AccessibilityEvent.TYPE_WINDOWS_CHANGED,
                observedPackageName = "com.tencent.mobileqq",
                activeSessionPackageName = "com.tencent.mobileqq",
            ),
        )
    }

    @Test
    fun window_state_changed_from_active_session_clears_pending_exit() {
        assertTrue(
            shouldClearPendingSessionExit(
                eventType = AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED,
                observedPackageName = "com.tencent.mobileqq",
                activeSessionPackageName = "com.tencent.mobileqq",
            ),
        )
    }

    @Test
    fun transient_system_ui_window_does_not_break_current_app_session() {
        val transition = determineForegroundTransition(
            eventType = AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED,
            observedPackageName = "com.android.systemui",
            previousPackageName = "com.tencent.mobileqq",
            appPackageName = "com.leowrs.twosecond.android",
            overlayShowing = false,
        )

        assertFalse(transition.shouldAdvanceForeground)
        assertFalse(transition.shouldCheckRules)
    }

    @Test
    fun transient_android_window_does_not_break_active_app_session() {
        val transition = determineForegroundTransition(
            eventType = AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED,
            observedPackageName = "android",
            previousPackageName = "com.tencent.mobileqq",
            appPackageName = "com.leowrs.twosecond.android",
            overlayShowing = false,
            activeSessionPackageName = "com.tencent.mobileqq",
        )

        assertFalse(transition.shouldAdvanceForeground)
        assertFalse(transition.shouldCheckRules)
        assertFalse(transition.shouldCompleteActiveSession)
        assertFalse(transition.shouldDeferActiveSessionExit)
    }

    @Test
    fun oem_sidebars_do_not_complete_active_app_session() {
        val transition = determineForegroundTransition(
            eventType = AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED,
            observedPackageName = "com.coloros.smartsidebar",
            previousPackageName = "com.ss.android.lark",
            appPackageName = "com.leowrs.twosecond.android",
            overlayShowing = false,
            activeSessionPackageName = "com.ss.android.lark",
            rulePackageNames = setOf("com.ss.android.lark"),
            homePackageNames = setOf("com.android.launcher"),
        )

        assertFalse(transition.shouldAdvanceForeground)
        assertFalse(transition.shouldCheckRules)
        assertFalse(transition.shouldCompleteActiveSession)
        assertFalse(transition.shouldDeferActiveSessionExit)
    }

    @Test
    fun overlay_events_do_not_change_active_app_session() {
        val transition = determineForegroundTransition(
            eventType = AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED,
            observedPackageName = "com.ss.android.lark",
            previousPackageName = "com.tencent.mobileqq",
            appPackageName = "com.leowrs.twosecond.android",
            overlayShowing = true,
            activeSessionPackageName = "com.tencent.mobileqq",
            rulePackageNames = setOf("com.tencent.mobileqq", "com.ss.android.lark"),
            homePackageNames = setOf("com.miui.home"),
        )

        assertFalse(transition.shouldAdvanceForeground)
        assertFalse(transition.shouldCheckRules)
        assertFalse(transition.shouldCompleteActiveSession)
        assertFalse(transition.shouldDeferActiveSessionExit)
    }

    @Test
    fun launcher_window_still_advances_foreground_state() {
        val transition = determineForegroundTransition(
            eventType = AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED,
            observedPackageName = "com.miui.home",
            previousPackageName = "com.tencent.mobileqq",
            appPackageName = "com.leowrs.twosecond.android",
            overlayShowing = false,
        )

        assertTrue(transition.shouldAdvanceForeground)
        assertTrue(transition.shouldCheckRules)
    }

    @Test
    fun untracked_image_viewer_does_not_complete_or_advance_active_app_session() {
        val transition = determineForegroundTransition(
            eventType = AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED,
            observedPackageName = "com.miui.gallery",
            previousPackageName = "com.tencent.mobileqq",
            appPackageName = "com.leowrs.twosecond.android",
            overlayShowing = false,
            activeSessionPackageName = "com.tencent.mobileqq",
            rulePackageNames = setOf("com.tencent.mobileqq", "com.ss.android.lark"),
            homePackageNames = setOf("com.miui.home"),
        )

        assertFalse(transition.shouldAdvanceForeground)
        assertFalse(transition.shouldCheckRules)
        assertFalse(transition.shouldCompleteActiveSession)
        assertFalse(transition.shouldDeferActiveSessionExit)
    }

    @Test
    fun unrelated_untracked_app_completes_active_app_session() {
        val transition = determineForegroundTransition(
            eventType = AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED,
            observedPackageName = "com.example.newsreader",
            previousPackageName = "com.tencent.mobileqq",
            appPackageName = "com.leowrs.twosecond.android",
            overlayShowing = false,
            activeSessionPackageName = "com.tencent.mobileqq",
            rulePackageNames = setOf("com.tencent.mobileqq", "com.ss.android.lark"),
            homePackageNames = setOf("com.miui.home"),
            launchablePackageNames = setOf("com.example.newsreader", "com.tencent.mobileqq"),
        )

        assertTrue(transition.shouldAdvanceForeground)
        assertFalse(transition.shouldCheckRules)
        assertTrue(transition.shouldCompleteActiveSession)
        assertFalse(transition.shouldDeferActiveSessionExit)
    }

    @Test
    fun bilibili_comment_module_package_does_not_complete_active_app_session() {
        val transition = determineForegroundTransition(
            eventType = AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED,
            observedPackageName = "com.bilibili.app.comm.comment2",
            previousPackageName = "tv.danmaku.bili",
            appPackageName = "com.leowrs.twosecond.android",
            overlayShowing = false,
            activeSessionPackageName = "tv.danmaku.bili",
            rulePackageNames = setOf("tv.danmaku.bili"),
            homePackageNames = setOf("com.miui.home"),
            launchablePackageNames = setOf("tv.danmaku.bili", "com.miui.home", "com.example.newsreader"),
        )

        assertFalse(transition.shouldAdvanceForeground)
        assertFalse(transition.shouldCheckRules)
        assertFalse(transition.shouldCompleteActiveSession)
        assertFalse(transition.shouldDeferActiveSessionExit)
    }

    @Test
    fun non_launchable_system_window_does_not_complete_active_app_session() {
        val transition = determineForegroundTransition(
            eventType = AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED,
            observedPackageName = "com.google.android.permissioncontroller",
            previousPackageName = "com.tencent.mobileqq",
            appPackageName = "com.leowrs.twosecond.android",
            overlayShowing = false,
            activeSessionPackageName = "com.tencent.mobileqq",
            rulePackageNames = setOf("com.tencent.mobileqq"),
            homePackageNames = setOf("com.miui.home"),
            launchablePackageNames = setOf("com.tencent.mobileqq", "com.miui.home", "com.example.newsreader"),
        )

        assertFalse(transition.shouldAdvanceForeground)
        assertFalse(transition.shouldCheckRules)
        assertFalse(transition.shouldCompleteActiveSession)
        assertFalse(transition.shouldDeferActiveSessionExit)
    }

    @Test
    fun tracked_companion_viewer_completes_active_app_session_and_checks_rule() {
        val transition = determineForegroundTransition(
            eventType = AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED,
            observedPackageName = "com.google.android.apps.photos",
            previousPackageName = "com.tencent.mobileqq",
            appPackageName = "com.leowrs.twosecond.android",
            overlayShowing = false,
            activeSessionPackageName = "com.tencent.mobileqq",
            rulePackageNames = setOf("com.tencent.mobileqq", "com.google.android.apps.photos"),
            homePackageNames = setOf("com.miui.home"),
        )

        assertTrue(transition.shouldAdvanceForeground)
        assertTrue(transition.shouldCheckRules)
        assertTrue(transition.shouldCompleteActiveSession)
        assertFalse(transition.shouldDeferActiveSessionExit)
    }

    @Test
    fun launchable_companion_after_home_pending_exit_completes_active_app_session() {
        val transition = determineForegroundTransition(
            eventType = AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED,
            observedPackageName = "com.miui.gallery",
            previousPackageName = "com.tencent.mobileqq",
            appPackageName = "com.leowrs.twosecond.android",
            overlayShowing = false,
            activeSessionPackageName = "com.tencent.mobileqq",
            rulePackageNames = setOf("com.tencent.mobileqq", "com.ss.android.lark"),
            homePackageNames = setOf("com.miui.home"),
            launchablePackageNames = setOf("com.tencent.mobileqq", "com.miui.gallery", "com.miui.home"),
            pendingExitPackageName = "com.miui.home",
        )

        assertTrue(transition.shouldAdvanceForeground)
        assertFalse(transition.shouldCheckRules)
        assertTrue(transition.shouldCompleteActiveSession)
        assertFalse(transition.shouldDeferActiveSessionExit)
    }

    @Test
    fun returning_from_ignored_viewer_to_active_session_does_not_reprompt() {
        val toViewer = determineForegroundTransition(
            eventType = AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED,
            observedPackageName = "com.miui.gallery",
            previousPackageName = "com.tencent.mobileqq",
            appPackageName = "com.leowrs.twosecond.android",
            overlayShowing = false,
            activeSessionPackageName = "com.tencent.mobileqq",
            rulePackageNames = setOf("com.tencent.mobileqq", "com.ss.android.lark"),
            homePackageNames = setOf("com.miui.home"),
        )
        val transition = determineForegroundTransition(
            eventType = AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED,
            observedPackageName = "com.tencent.mobileqq",
            previousPackageName = "com.tencent.mobileqq",
            appPackageName = "com.leowrs.twosecond.android",
            overlayShowing = false,
            activeSessionPackageName = "com.tencent.mobileqq",
            rulePackageNames = setOf("com.tencent.mobileqq", "com.ss.android.lark"),
            homePackageNames = setOf("com.miui.home"),
        )

        assertFalse(toViewer.shouldAdvanceForeground)
        assertFalse(toViewer.shouldCheckRules)
        assertFalse(toViewer.shouldCompleteActiveSession)
        assertFalse(toViewer.shouldDeferActiveSessionExit)
        assertFalse(transition.shouldAdvanceForeground)
        assertFalse(transition.shouldCheckRules)
        assertFalse(transition.shouldCompleteActiveSession)
        assertFalse(transition.shouldDeferActiveSessionExit)
    }

    @Test
    fun launcher_seen_during_active_session_is_deferred_before_completing_session() {
        val transition = determineForegroundTransition(
            eventType = AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED,
            observedPackageName = "com.miui.home",
            previousPackageName = "com.tencent.mobileqq",
            appPackageName = "com.leowrs.twosecond.android",
            overlayShowing = false,
            activeSessionPackageName = "com.tencent.mobileqq",
            rulePackageNames = setOf("com.tencent.mobileqq", "com.ss.android.lark"),
            homePackageNames = setOf("com.miui.home"),
        )

        assertFalse(transition.shouldAdvanceForeground)
        assertFalse(transition.shouldCheckRules)
        assertFalse(transition.shouldCompleteActiveSession)
        assertTrue(transition.shouldDeferActiveSessionExit)
    }

    @Test
    fun switching_to_another_tracked_app_completes_active_session_and_checks_rule() {
        val transition = determineForegroundTransition(
            eventType = AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED,
            observedPackageName = "com.ss.android.lark",
            previousPackageName = "com.tencent.mobileqq",
            appPackageName = "com.leowrs.twosecond.android",
            overlayShowing = false,
            activeSessionPackageName = "com.tencent.mobileqq",
            rulePackageNames = setOf("com.tencent.mobileqq", "com.ss.android.lark"),
            homePackageNames = setOf("com.miui.home"),
        )

        assertTrue(transition.shouldAdvanceForeground)
        assertTrue(transition.shouldCheckRules)
        assertTrue(transition.shouldCompleteActiveSession)
        assertFalse(transition.shouldDeferActiveSessionExit)
    }
}
