package com.leowrs.twosecond.android.data

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.core.MultiProcessDataStoreFactory
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.PreferencesFileSerializer
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStoreFile
import com.leowrs.twosecond.android.model.AppRule
import com.leowrs.twosecond.android.model.DEFAULT_CONTINUE_LABEL
import com.leowrs.twosecond.android.model.DEFAULT_COOLDOWN_SECONDS
import com.leowrs.twosecond.android.model.DEFAULT_DELAY_SECONDS
import com.leowrs.twosecond.android.model.DEFAULT_DISMISS_LABEL
import com.leowrs.twosecond.android.model.DEFAULT_PROMPT_BODY
import com.leowrs.twosecond.android.model.DEFAULT_PROMPT_TITLE
import com.leowrs.twosecond.android.model.DEFAULT_REINTERVENTION_SECONDS
import com.leowrs.twosecond.android.model.UsageLogEntry
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import java.util.Locale

private const val STORE_NAME = "two_second_android"

private val RULES_JSON_KEY = stringPreferencesKey("rules_json")
private val LOGS_JSON_KEY = stringPreferencesKey("logs_json")
private val TRIGGER_STATE_JSON_KEY = stringPreferencesKey("trigger_state_json")
private val storeJson = Json { ignoreUnknownKeys = true }

data class TriggerStateSnapshot(
    val date: String = "",
    val counts: Map<String, Int> = emptyMap(),
)

class TwoSecondStore private constructor(
    private val context: Context,
) {
    private val dataStore: DataStore<Preferences> = MultiProcessDataStoreFactory.create(
        serializer = PreferencesFileSerializer,
        produceFile = { context.preferencesDataStoreFile(STORE_NAME) },
    )

    val rulesFlow: Flow<List<AppRule>> = dataStore.data.map { preferences ->
        parseRules(preferences[RULES_JSON_KEY])
    }

    val logsFlow: Flow<List<UsageLogEntry>> = dataStore.data.map { preferences ->
        parseLogs(preferences[LOGS_JSON_KEY])
    }

    val triggerStateFlow: Flow<TriggerStateSnapshot> = dataStore.data.map { preferences ->
        parseTriggerState(preferences[TRIGGER_STATE_JSON_KEY])
    }

    suspend fun upsertRule(rule: AppRule) {
        upsertRules(listOf(rule))
    }

    suspend fun upsertRules(rules: List<AppRule>) {
        dataStore.edit { preferences ->
            val current = parseRules(preferences[RULES_JSON_KEY]).toMutableList()
            rules.forEach { rule ->
                val index = current.indexOfFirst { it.id == rule.id }
                if (index >= 0) {
                    current[index] = rule
                } else {
                    current += rule
                }
            }
            preferences[RULES_JSON_KEY] = encodeRules(current)
        }
    }

    suspend fun deleteRule(ruleId: String) {
        dataStore.edit { preferences ->
            val filtered = parseRules(preferences[RULES_JSON_KEY]).filterNot { it.id == ruleId }
            preferences[RULES_JSON_KEY] = encodeRules(filtered)
        }
    }

    suspend fun setRuleEnabled(ruleId: String, enabled: Boolean) {
        dataStore.edit { preferences ->
            val updated = parseRules(preferences[RULES_JSON_KEY]).map { rule ->
                if (rule.id == ruleId) rule.copy(enabled = enabled) else rule
            }
            preferences[RULES_JSON_KEY] = encodeRules(updated)
        }
    }

    suspend fun appendLog(entry: UsageLogEntry) {
        dataStore.edit { preferences ->
            val updated = (parseLogs(preferences[LOGS_JSON_KEY]) + entry).takeLast(200)
            preferences[LOGS_JSON_KEY] = encodeLogs(updated)
        }
    }

    suspend fun clearLogs() {
        dataStore.edit { preferences ->
            preferences[LOGS_JSON_KEY] = encodeLogs(emptyList())
        }
    }

    suspend fun saveTriggerState(snapshot: TriggerStateSnapshot) {
        dataStore.edit { preferences ->
            preferences[TRIGGER_STATE_JSON_KEY] = encodeTriggerState(snapshot)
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

internal fun parseRules(raw: String?): List<AppRule> {
    if (raw.isNullOrBlank()) {
        return emptyList()
    }
    return runCatching {
        val jsonArray = storeJson.parseToJsonElement(raw).jsonArray
        buildList {
            for (item in jsonArray) {
                runCatching {
                    val jsonObject = item.jsonObject
                    AppRule(
                        id = jsonObject.stringOrEmpty("id"),
                        name = jsonObject.stringOrEmpty("name"),
                        packageName = jsonObject.stringOrEmpty("packageName"),
                        promptTitle = jsonObject.trimmedStringOrEmpty("promptTitle").ifBlank { DEFAULT_PROMPT_TITLE },
                        promptBody = jsonObject.trimmedStringOrEmpty("promptBody").ifBlank { DEFAULT_PROMPT_BODY },
                        continueLabel = jsonObject.trimmedStringOrEmpty("continueLabel").ifBlank { DEFAULT_CONTINUE_LABEL },
                        dismissLabel = jsonObject.trimmedStringOrEmpty("dismissLabel").ifBlank { DEFAULT_DISMISS_LABEL },
                        delaySeconds = jsonObject.nonNegativeIntOrDefault(
                            "delaySeconds",
                            DEFAULT_DELAY_SECONDS,
                        ),
                        cooldownSeconds = jsonObject.nonNegativeIntOrDefault(
                            "cooldownSeconds",
                            DEFAULT_COOLDOWN_SECONDS,
                        ),
                        reinterventionSeconds = jsonObject.nonNegativeIntOrDefault(
                            "reinterventionSeconds",
                            DEFAULT_REINTERVENTION_SECONDS,
                        ),
                        dailyLimit = jsonObject.nonNegativeIntOrDefault("dailyLimit", 0),
                        snoozeMinutes = jsonObject.positiveIntOrDefault("snoozeMinutes", 15),
                        activeStartTime = jsonObject.trimmedStringOrEmpty("activeStartTime"),
                        activeEndTime = jsonObject.trimmedStringOrEmpty("activeEndTime"),
                        temporaryExceptionUntil = jsonObject.trimmedStringOrEmpty("temporaryExceptionUntil"),
                        dismissToHome = jsonObject.booleanOrDefault("dismissToHome", true),
                        enabled = jsonObject.booleanOrDefault("enabled", true),
                    )
                }.getOrNull()?.let(::add)
            }
        }
    }.getOrDefault(emptyList())
}

internal fun encodeRules(rules: List<AppRule>): String {
    return buildJsonArray {
        rules.forEach { rule ->
            add(
                buildJsonObject {
                    put("id", JsonPrimitive(rule.id))
                    put("name", JsonPrimitive(rule.name))
                    put("packageName", JsonPrimitive(rule.packageName))
                    put("promptTitle", JsonPrimitive(rule.promptTitle))
                    put("promptBody", JsonPrimitive(rule.promptBody))
                    put("continueLabel", JsonPrimitive(rule.continueLabel))
                    put("dismissLabel", JsonPrimitive(rule.dismissLabel))
                    put("delaySeconds", JsonPrimitive(rule.delaySeconds))
                    put("cooldownSeconds", JsonPrimitive(rule.cooldownSeconds))
                    put("reinterventionSeconds", JsonPrimitive(rule.reinterventionSeconds))
                    put("dailyLimit", JsonPrimitive(rule.dailyLimit))
                    put("snoozeMinutes", JsonPrimitive(rule.snoozeMinutes))
                    put("activeStartTime", JsonPrimitive(rule.activeStartTime))
                    put("activeEndTime", JsonPrimitive(rule.activeEndTime))
                    put("temporaryExceptionUntil", JsonPrimitive(rule.temporaryExceptionUntil))
                    put("dismissToHome", JsonPrimitive(rule.dismissToHome))
                    put("enabled", JsonPrimitive(rule.enabled))
                }
            )
        }
    }.toString()
}

internal fun parseLogs(raw: String?): List<UsageLogEntry> {
    if (raw.isNullOrBlank()) {
        return emptyList()
    }
    return runCatching {
        val jsonArray = storeJson.parseToJsonElement(raw).jsonArray
        buildList {
            for (item in jsonArray) {
                runCatching {
                    val jsonObject = item.jsonObject
                    UsageLogEntry(
                        timestamp = jsonObject.trimmedStringOrEmpty("timestamp"),
                        ruleId = jsonObject.stringOrEmpty("ruleId"),
                        ruleName = jsonObject.stringOrEmpty("ruleName"),
                        packageName = jsonObject.stringOrEmpty("packageName"),
                        appLabel = jsonObject.stringOrEmpty("appLabel"),
                        decision = jsonObject.decisionOrEmpty("decision"),
                        dismissedToHome = jsonObject.booleanOrDefault("dismissedToHome", false),
                        intention = jsonObject.stringOrEmpty("intention"),
                        intentionCategory = jsonObject.trimmedStringOrEmpty("intentionCategory"),
                        sessionOutcome = jsonObject.trimmedStringOrEmpty("sessionOutcome"),
                        usageStartedAt = jsonObject.trimmedStringOrEmpty("usageStartedAt"),
                        usageEndedAt = jsonObject.trimmedStringOrEmpty("usageEndedAt"),
                        durationSeconds = jsonObject.nonNegativeIntOrDefault("durationSeconds", 0),
                    )
                }.getOrNull()?.let(::add)
            }
        }
    }.getOrDefault(emptyList())
}

internal fun encodeLogs(logs: List<UsageLogEntry>): String {
    return buildJsonArray {
        logs.forEach { log ->
            add(
                buildJsonObject {
                    put("timestamp", JsonPrimitive(log.timestamp))
                    put("ruleId", JsonPrimitive(log.ruleId))
                    put("ruleName", JsonPrimitive(log.ruleName))
                    put("packageName", JsonPrimitive(log.packageName))
                    put("appLabel", JsonPrimitive(log.appLabel))
                    put("decision", JsonPrimitive(log.decision))
                    put("dismissedToHome", JsonPrimitive(log.dismissedToHome))
                    put("intention", JsonPrimitive(log.intention))
                    put("intentionCategory", JsonPrimitive(log.intentionCategory))
                    put("sessionOutcome", JsonPrimitive(log.sessionOutcome))
                    put("usageStartedAt", JsonPrimitive(log.usageStartedAt))
                    put("usageEndedAt", JsonPrimitive(log.usageEndedAt))
                    put("durationSeconds", JsonPrimitive(log.durationSeconds))
                }
            )
        }
    }.toString()
}

internal fun parseTriggerState(raw: String?): TriggerStateSnapshot {
    if (raw.isNullOrBlank()) {
        return TriggerStateSnapshot()
    }
    return runCatching {
        val jsonObject = storeJson.parseToJsonElement(raw).jsonObject
        val countsObject = runCatching {
            jsonObject["counts"]?.jsonObject.orEmpty()
        }.getOrDefault(emptyMap())
        TriggerStateSnapshot(
            date = jsonObject.trimmedStringOrEmpty("date"),
            counts = buildMap {
                countsObject.forEach { (ruleId, value) ->
                    val count = value.jsonPrimitive.intOrNull ?: return@forEach
                    if (count <= 0) return@forEach
                    val normalizedRuleId = ruleId.trim().takeIf { it.isNotBlank() } ?: return@forEach
                    put(normalizedRuleId, maxOf(this[normalizedRuleId] ?: 0, count))
                }
            },
        )
    }.getOrDefault(TriggerStateSnapshot())
}

internal fun encodeTriggerState(snapshot: TriggerStateSnapshot): String {
    return buildJsonObject {
        put("date", JsonPrimitive(snapshot.date))
        put(
            "counts",
            buildJsonObject {
                snapshot.counts.forEach { (ruleId, count) ->
                    put(ruleId, JsonPrimitive(count))
                }
            },
        )
    }.toString()
}

private fun JsonObject.stringOrEmpty(key: String): String =
    this[key]?.jsonPrimitive?.contentOrNull.orEmpty()

private fun JsonObject.trimmedStringOrEmpty(key: String): String =
    stringOrEmpty(key).trim()

private fun JsonObject.decisionOrEmpty(key: String): String =
    stringOrEmpty(key).trim().lowercase(Locale.ROOT)

private fun JsonObject.intOrDefault(key: String, defaultValue: Int): Int =
    this[key]?.jsonPrimitive?.intOrNull ?: defaultValue

private fun JsonObject.nonNegativeIntOrDefault(key: String, defaultValue: Int): Int =
    intOrDefault(key, defaultValue).takeIf { it >= 0 } ?: defaultValue

private fun JsonObject.positiveIntOrDefault(key: String, defaultValue: Int): Int =
    intOrDefault(key, defaultValue).takeIf { it > 0 } ?: defaultValue

private fun JsonObject.booleanOrDefault(key: String, defaultValue: Boolean): Boolean =
    this[key]?.jsonPrimitive?.booleanOrNull ?: defaultValue
