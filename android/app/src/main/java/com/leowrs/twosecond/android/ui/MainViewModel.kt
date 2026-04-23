package com.leowrs.twosecond.android.ui

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.leowrs.twosecond.android.data.TwoSecondStore
import com.leowrs.twosecond.android.data.loadLaunchableApps
import com.leowrs.twosecond.android.model.AppRule
import com.leowrs.twosecond.android.model.MainUiState
import com.leowrs.twosecond.android.model.toSummary
import com.leowrs.twosecond.android.service.FocusGuardAccessibilityService
import java.time.Instant
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.launch

class MainViewModel(
    application: Application,
) : AndroidViewModel(application) {
    private val store = TwoSecondStore.from(application)
    private val _uiState = MutableStateFlow(MainUiState())
    val uiState: StateFlow<MainUiState> = _uiState.asStateFlow()

    init {
        viewModelScope.launch {
            combine(store.rulesFlow, store.logsFlow) { rules, logs ->
                MainUiState(
                    isAccessibilityServiceEnabled = FocusGuardAccessibilityService.isEnabled(getApplication()),
                    rules = rules.sortedBy { it.name.lowercase() },
                    logs = logs.reversed(),
                    installedApps = _uiState.value.installedApps,
                    summary = logs.toSummary(),
                )
            }.collect { state ->
                _uiState.value = state
            }
        }

        refreshInstalledApps()
        refreshSystemState()
    }

    fun refreshInstalledApps() {
        viewModelScope.launch {
            val apps = loadLaunchableApps(getApplication<Application>().packageManager)
            _uiState.value = _uiState.value.copy(installedApps = apps)
        }
    }

    fun refreshSystemState() {
        _uiState.value = _uiState.value.copy(
            isAccessibilityServiceEnabled = FocusGuardAccessibilityService.isEnabled(getApplication()),
        )
    }

    fun saveRule(rule: AppRule) {
        viewModelScope.launch {
            store.upsertRule(rule)
        }
    }

    fun saveRules(rules: List<AppRule>) {
        if (rules.isEmpty()) {
            return
        }
        viewModelScope.launch {
            store.upsertRules(rules)
        }
    }

    fun deleteRule(ruleId: String) {
        viewModelScope.launch {
            store.deleteRule(ruleId)
        }
    }

    fun toggleRule(ruleId: String, enabled: Boolean) {
        viewModelScope.launch {
            store.setRuleEnabled(ruleId, enabled)
        }
    }

    fun snoozeRule(ruleId: String) {
        val rule = _uiState.value.rules.firstOrNull { it.id == ruleId } ?: return
        viewModelScope.launch {
            store.upsertRule(
                rule.copy(
                    temporaryExceptionUntil = Instant.now()
                        .plusSeconds(maxOf(1, rule.snoozeMinutes) * 60L)
                        .toString(),
                ),
            )
        }
    }

    fun clearLogs() {
        viewModelScope.launch {
            store.clearLogs()
        }
    }
}
