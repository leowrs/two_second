package com.leowrs.twosecond.android.data

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import com.leowrs.twosecond.android.model.AppRule
import com.leowrs.twosecond.android.model.DEFAULT_CONTINUE_LABEL
import com.leowrs.twosecond.android.model.DEFAULT_COOLDOWN_SECONDS
import com.leowrs.twosecond.android.model.DEFAULT_DELAY_SECONDS
import com.leowrs.twosecond.android.model.DEFAULT_DISMISS_LABEL
import com.leowrs.twosecond.android.model.DEFAULT_PROMPT_BODY
import com.leowrs.twosecond.android.model.DEFAULT_PROMPT_TITLE
import com.leowrs.twosecond.android.model.UsageLogEntry
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import org.json.JSONArray
import org.json.JSONObject

private val Context.twoSecondDataStore: DataStore<Preferences> by preferencesDataStore(
    name = "two_second_android",
)

private val RULES_JSON_KEY = stringPreferencesKey("rules_json")
private val LOGS_JSON_KEY = stringPreferencesKey("logs_json")

class TwoSecondStore private constructor(
    private val context: Context,
) {
    val rulesFlow: Flow<List<AppRule>> = context.twoSecondDataStore.data.map { preferences ->
        parseRules(preferences[RULES_JSON_KEY])
    }

    val logsFlow: Flow<List<UsageLogEntry>> = context.twoSecondDataStore.data.map { preferences ->
        parseLogs(preferences[LOGS_JSON_KEY])
    }

    suspend fun upsertRule(rule: AppRule) {
        context.twoSecondDataStore.edit { preferences ->
            val current = parseRules(preferences[RULES_JSON_KEY]).toMutableList()
            val index = current.indexOfFirst { it.id == rule.id }
            if (index >= 0) {
                current[index] = rule
            } else {
                current += rule
            }
            preferences[RULES_JSON_KEY] = encodeRules(current)
        }
    }

    suspend fun deleteRule(ruleId: String) {
        context.twoSecondDataStore.edit { preferences ->
            val filtered = parseRules(preferences[RULES_JSON_KEY]).filterNot { it.id == ruleId }
            preferences[RULES_JSON_KEY] = encodeRules(filtered)
        }
    }

    suspend fun setRuleEnabled(ruleId: String, enabled: Boolean) {
        context.twoSecondDataStore.edit { preferences ->
            val updated = parseRules(preferences[RULES_JSON_KEY]).map { rule ->
                if (rule.id == ruleId) rule.copy(enabled = enabled) else rule
            }
            preferences[RULES_JSON_KEY] = encodeRules(updated)
        }
    }

    suspend fun appendLog(entry: UsageLogEntry) {
        context.twoSecondDataStore.edit { preferences ->
            val updated = (parseLogs(preferences[LOGS_JSON_KEY]) + entry).takeLast(200)
            preferences[LOGS_JSON_KEY] = encodeLogs(updated)
        }
    }

    suspend fun clearLogs() {
        context.twoSecondDataStore.edit { preferences ->
            preferences[LOGS_JSON_KEY] = encodeLogs(emptyList())
        }
    }

    companion object {
        @Volatile
        private var instance: TwoSecondStore? = null

        fun from(context: Context): TwoSecondStore {
            return instance ?: synchronized(this) {
                instance ?: TwoSecondStore(context.applicationContext).also { instance = it }
            }
        }
    }
}

private fun parseRules(raw: String?): List<AppRule> {
    if (raw.isNullOrBlank()) {
        return emptyList()
    }
    return runCatching {
        val jsonArray = JSONArray(raw)
        buildList {
            for (index in 0 until jsonArray.length()) {
                val item = jsonArray.getJSONObject(index)
                add(
                    AppRule(
                        id = item.optString("id"),
                        name = item.optString("name"),
                        packageName = item.optString("packageName"),
                        promptTitle = item.optString("promptTitle").ifBlank { DEFAULT_PROMPT_TITLE },
                        promptBody = item.optString("promptBody").ifBlank { DEFAULT_PROMPT_BODY },
                        continueLabel = item.optString("continueLabel").ifBlank { DEFAULT_CONTINUE_LABEL },
                        dismissLabel = item.optString("dismissLabel").ifBlank { DEFAULT_DISMISS_LABEL },
                        delaySeconds = item.optInt("delaySeconds", DEFAULT_DELAY_SECONDS),
                        cooldownSeconds = item.optInt("cooldownSeconds", DEFAULT_COOLDOWN_SECONDS),
                        dismissToHome = item.optBoolean("dismissToHome", true),
                        enabled = item.optBoolean("enabled", true),
                    )
                )
            }
        }
    }.getOrDefault(emptyList())
}

private fun encodeRules(rules: List<AppRule>): String {
    val array = JSONArray()
    rules.forEach { rule ->
        array.put(
            JSONObject().apply {
                put("id", rule.id)
                put("name", rule.name)
                put("packageName", rule.packageName)
                put("promptTitle", rule.promptTitle)
                put("promptBody", rule.promptBody)
                put("continueLabel", rule.continueLabel)
                put("dismissLabel", rule.dismissLabel)
                put("delaySeconds", rule.delaySeconds)
                put("cooldownSeconds", rule.cooldownSeconds)
                put("dismissToHome", rule.dismissToHome)
                put("enabled", rule.enabled)
            }
        )
    }
    return array.toString()
}

internal fun parseLogs(raw: String?): List<UsageLogEntry> {
    if (raw.isNullOrBlank()) {
        return emptyList()
    }
    return runCatching {
        val jsonArray = JSONArray(raw)
        buildList {
            for (index in 0 until jsonArray.length()) {
                val item = jsonArray.getJSONObject(index)
                add(
                    UsageLogEntry(
                        timestamp = item.optString("timestamp"),
                        ruleId = item.optString("ruleId"),
                        ruleName = item.optString("ruleName"),
                        packageName = item.optString("packageName"),
                        appLabel = item.optString("appLabel"),
                        decision = item.optString("decision"),
                        dismissedToHome = item.optBoolean("dismissedToHome", false),
                        intention = item.optString("intention"),
                        intentionCategory = item.optString("intentionCategory"),
                        usageStartedAt = item.optString("usageStartedAt"),
                        usageEndedAt = item.optString("usageEndedAt"),
                        durationSeconds = item.optInt("durationSeconds"),
                    )
                )
            }
        }
    }.getOrDefault(emptyList())
}

internal fun encodeLogs(logs: List<UsageLogEntry>): String {
    val array = JSONArray()
    logs.forEach { log ->
        array.put(
            JSONObject().apply {
                put("timestamp", log.timestamp)
                put("ruleId", log.ruleId)
                put("ruleName", log.ruleName)
                put("packageName", log.packageName)
                put("appLabel", log.appLabel)
                put("decision", log.decision)
                put("dismissedToHome", log.dismissedToHome)
                put("intention", log.intention)
                put("intentionCategory", log.intentionCategory)
                put("usageStartedAt", log.usageStartedAt)
                put("usageEndedAt", log.usageEndedAt)
                put("durationSeconds", log.durationSeconds)
            }
        )
    }
    return array.toString()
}
