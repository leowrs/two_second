package com.leowrs.twosecond.android

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.viewModels
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import com.leowrs.twosecond.android.service.FocusGuardAccessibilityService
import com.leowrs.twosecond.android.ui.MainScreen
import com.leowrs.twosecond.android.ui.MainViewModel
import com.leowrs.twosecond.android.ui.theme.TwoSecondTheme

class MainActivity : ComponentActivity() {
    private val viewModel: MainViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            val uiState by viewModel.uiState.collectAsState()
            TwoSecondTheme {
                MainScreen(
                    uiState = uiState,
                    onSaveRule = viewModel::saveRule,
                    onSaveRules = viewModel::saveRules,
                    onDeleteRule = viewModel::deleteRule,
                    onSnoozeRule = viewModel::snoozeRule,
                    onToggleRule = viewModel::toggleRule,
                    onClearLogs = viewModel::clearLogs,
                    onOpenAccessibilitySettings = {
                        startActivity(FocusGuardAccessibilityService.buildAccessibilitySettingsIntent())
                    },
                )
            }
        }
    }

    override fun onResume() {
        super.onResume()
        viewModel.refreshSystemState()
        viewModel.refreshInstalledApps()
    }
}
