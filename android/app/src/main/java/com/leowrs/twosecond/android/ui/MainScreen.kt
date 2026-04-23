package com.leowrs.twosecond.android.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.Android
import androidx.compose.material.icons.rounded.Delete
import androidx.compose.material.icons.rounded.NotificationsActive
import androidx.compose.material.icons.rounded.Shield
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.ElevatedCard
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.leowrs.twosecond.android.model.AppRule
import com.leowrs.twosecond.android.model.AppSummary
import com.leowrs.twosecond.android.model.DEFAULT_RULE_PACK_ID
import com.leowrs.twosecond.android.model.InstalledApp
import com.leowrs.twosecond.android.model.IntentionCategories
import com.leowrs.twosecond.android.model.MainUiState
import com.leowrs.twosecond.android.model.RULE_PACKS
import com.leowrs.twosecond.android.model.RULE_TEMPLATES
import com.leowrs.twosecond.android.model.UsageLogEntry
import com.leowrs.twosecond.android.model.applyRuleTemplate
import com.leowrs.twosecond.android.model.buildRulePackRules
import com.leowrs.twosecond.android.model.formatDuration
import com.leowrs.twosecond.android.model.formatTimestamp

@OptIn(ExperimentalLayoutApi::class, ExperimentalMaterial3Api::class)
@Composable
fun MainScreen(
    uiState: MainUiState,
    onSaveRule: (AppRule) -> Unit,
    onSaveRules: (List<AppRule>) -> Unit,
    onDeleteRule: (String) -> Unit,
    onSnoozeRule: (String) -> Unit,
    onToggleRule: (String, Boolean) -> Unit,
    onClearLogs: () -> Unit,
    onOpenAccessibilitySettings: () -> Unit,
) {
    var showPicker by rememberSaveable { mutableStateOf(false) }
    var editingRule by remember { mutableStateOf<AppRule?>(null) }

    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Column {
                        Text("two_second Android")
                        Text(
                            text = "前台应用拦截 MVP",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                },
            )
        },
        floatingActionButton = {
            ExtendedFloatingActionButton(
                onClick = { showPicker = true },
                icon = { Icon(Icons.Rounded.Add, contentDescription = null) },
                text = { Text("添加规则") },
            )
        },
    ) { padding ->
        LazyColumn(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding),
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            if (uiState.rules.isEmpty()) {
                item {
                    FirstSuccessCard(onStart = { showPicker = true })
                }
            }

            item {
                RulePackCard(
                    installedApps = uiState.installedApps,
                    existingRules = uiState.rules,
                    onAddRules = onSaveRules,
                )
            }

            item {
                ServiceCard(
                    isEnabled = uiState.isAccessibilityServiceEnabled,
                    onOpenAccessibilitySettings = onOpenAccessibilitySettings,
                )
            }

            item {
                SummaryCard(summary = uiState.summary)
            }

            item {
                AndroidLimitationsCard()
            }

            item {
                SectionTitle(
                    title = "规则",
                    subtitle = "选择你想拦截的 Android 应用。继续前必须先选分类，再写清楚当前意图；放弃时会返回桌面。",
                )
            }

            if (uiState.rules.isEmpty()) {
                item {
                    EmptyCard(
                        title = "还没有规则",
                        body = "先点右下角“添加规则”，从手机里已安装的应用中选一个开始。",
                    )
                }
            } else {
                items(uiState.rules, key = { it.id }) { rule ->
                    RuleCard(
                        rule = rule,
                        onToggleEnabled = { enabled -> onToggleRule(rule.id, enabled) },
                        onEdit = { editingRule = rule },
                        onSnooze = { onSnoozeRule(rule.id) },
                        onDelete = { onDeleteRule(rule.id) },
                    )
                }
            }

            item {
                SectionTitle(
                    title = "最近活动",
                    subtitle = "继续会记录分类、意图和前台停留时长，放弃也会留下当时的分类与意图。",
                    trailing = {
                        TextButton(onClick = onClearLogs, enabled = uiState.logs.isNotEmpty()) {
                            Text("清空日志")
                        }
                    },
                )
            }

            if (uiState.logs.isEmpty()) {
                item {
                    EmptyCard(
                        title = "还没有日志",
                        body = "开启无障碍服务后，切到受控应用上一次，就会开始产生日志。",
                    )
                }
            } else {
                items(uiState.logs.take(50), key = { "${it.timestamp}-${it.ruleId}" }) { entry ->
                    LogCard(entry = entry)
                }
            }
        }

        if (showPicker) {
            AppPickerSheet(
                installedApps = uiState.installedApps,
                onDismiss = { showPicker = false },
                onSelectApp = { app ->
                    showPicker = false
                    editingRule = AppRule(
                        name = app.label,
                        packageName = app.packageName,
                    )
                },
            )
        }

        editingRule?.let { rule ->
            RuleEditorDialog(
                initialRule = rule,
                onDismiss = { editingRule = null },
                onConfirm = { updatedRule ->
                    editingRule = null
                    onSaveRule(updatedRule)
                },
            )
        }
    }
}

@Composable
private fun FirstSuccessCard(onStart: () -> Unit) {
    ElevatedCard {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Text("60 秒完成首次设置", fontWeight = FontWeight.Bold)
            Text("1. 选一个最容易分心的应用。")
            Text("2. 保存默认规则。")
            Text("3. 立刻切到这个应用，体验第一次拦截。")
            Button(onClick = onStart) {
                Text("现在选第一个目标")
            }
        }
    }
}

@Composable
private fun RulePackCard(
    installedApps: List<InstalledApp>,
    existingRules: List<AppRule>,
    onAddRules: (List<AppRule>) -> Unit,
) {
    val pack = RULE_PACKS.first { it.id == DEFAULT_RULE_PACK_ID }
    val candidateRules = remember(installedApps, existingRules) {
        buildRulePackRules(
            packId = pack.id,
            installedApps = installedApps,
            existingRules = existingRules,
        )
    }
    if (candidateRules.isEmpty()) {
        return
    }
    ElevatedCard {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Text(pack.label, fontWeight = FontWeight.Bold)
            Text(pack.description)
            FlowRow(
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                candidateRules.take(6).forEach { rule ->
                    SummaryChip(rule.name)
                }
            }
            Button(onClick = { onAddRules(candidateRules) }) {
                Text("一键添加 ${candidateRules.size} 条规则")
            }
        }
    }
}

@Composable
private fun ServiceCard(
    isEnabled: Boolean,
    onOpenAccessibilitySettings: () -> Unit,
) {
    ElevatedCard {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Rounded.Shield, contentDescription = null)
                Spacer(modifier = Modifier.size(10.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text("无障碍服务", fontWeight = FontWeight.Bold)
                    Text(
                        if (isEnabled) "已开启，可检测前台应用切换并弹出拦截层。"
                        else "未开启。安卓版本依赖无障碍服务来监听前台应用和显示拦截层。",
                        style = MaterialTheme.typography.bodyMedium,
                    )
                }
                FilterChip(
                    selected = isEnabled,
                    onClick = {},
                    label = { Text(if (isEnabled) "已开启" else "未开启") },
                )
            }
            Button(onClick = onOpenAccessibilitySettings) {
                Text(if (isEnabled) "重新打开无障碍设置" else "去开启无障碍服务")
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun SummaryCard(summary: AppSummary) {
    ElevatedCard {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text("摘要", fontWeight = FontWeight.Bold)
            Text(
                "今日",
                style = MaterialTheme.typography.bodyMedium,
                fontWeight = FontWeight.Bold,
            )
            FlowRow(
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                SummaryChip("拦截 ${summary.todayTotal}")
                SummaryChip("继续 ${summary.todayContinueCount}")
                SummaryChip("放弃 ${summary.todayDismissCount}")
                SummaryChip("记录 ${formatDuration(summary.todayTrackedSeconds)}")
                SummaryChip("冲动打开 ${summary.todayImpulseOpenCount}")
                SummaryChip("平衡分 ${summary.todayBalanceScore}")
            }
            Text(
                "累计",
                style = MaterialTheme.typography.bodyMedium,
                fontWeight = FontWeight.Bold,
            )
            FlowRow(
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                SummaryChip("总计 ${summary.total}")
                SummaryChip("继续 ${summary.continueCount}")
                SummaryChip("放弃 ${summary.dismissCount}")
                SummaryChip("记录 ${formatDuration(summary.trackedSeconds)}")
                SummaryChip("冲动打开 ${summary.impulseOpenCount}")
            }
            Text(
                "复盘",
                style = MaterialTheme.typography.bodyMedium,
                fontWeight = FontWeight.Bold,
            )
            FlowRow(
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                SummaryChip("完成 ${summary.reviewCompletedCount}")
                SummaryChip("跑偏 ${summary.reviewDriftedCount}")
                SummaryChip("没必要 ${summary.reviewUnnecessaryCount}")
            }
            SummaryListSection(
                title = "高频分类",
                emptyText = "还没有足够数据",
                items = summary.topCategories.map { "${it.label} · ${it.count} 次" },
            )
            SummaryListSection(
                title = "高频目标应用",
                emptyText = "还没有足够数据",
                items = summary.topTargets.map { "${it.label} · ${it.count} 次" },
            )
            SummaryListSection(
                title = "目标效果排行",
                emptyText = "还没有足够数据",
                items = summary.targetEffectiveness.map {
                    "${it.label} · 继续 ${it.continueRate}% · 放弃 ${it.dismissRate}% · 均时 ${formatDuration(it.averageDurationSeconds)}"
                },
            )
            SummaryListSection(
                title = "高风险时段",
                emptyText = "还没有足够数据",
                items = summary.highRiskHours.map {
                    "${it.label} · 冲动 ${it.impulseRate}% · 继续 ${it.continueRate}% · 记录 ${formatDuration(it.trackedSeconds)}"
                },
            )
        }
    }
}

@Composable
private fun SummaryChip(text: String) {
    AssistChip(
        onClick = {},
        label = { Text(text) },
    )
}

@Composable
private fun SummaryListSection(
    title: String,
    emptyText: String,
    items: List<String>,
) {
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(title, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Bold)
        if (items.isEmpty()) {
            Text(
                emptyText,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        } else {
            items.forEach { item ->
                Text(
                    "• $item",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

@Composable
private fun AndroidLimitationsCard() {
    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Rounded.Android, contentDescription = null)
                Spacer(modifier = Modifier.size(10.dp))
                Text("Android 版边界", fontWeight = FontWeight.Bold)
            }
            Text("1. 检测方式依赖无障碍服务，而不是像 Windows 那样直接枚举进程。")
            Text("2. “先不用”时会返回桌面，Android 普通应用无法强制结束第三方 App。")
            Text("3. 某些系统界面、悬浮窗和厂商定制 ROM 可能会影响前台切换事件的稳定性。")
        }
    }
}

@Composable
private fun SectionTitle(
    title: String,
    subtitle: String,
    trailing: (@Composable () -> Unit)? = null,
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            Text(
                subtitle,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        trailing?.invoke()
    }
}

@Composable
private fun EmptyCard(
    title: String,
    body: String,
) {
    ElevatedCard {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(16.dp),
        ) {
            Text(title, fontWeight = FontWeight.Bold)
            Spacer(modifier = Modifier.height(8.dp))
            Text(body)
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun RuleCard(
    rule: AppRule,
    onToggleEnabled: (Boolean) -> Unit,
    onEdit: () -> Unit,
    onSnooze: () -> Unit,
    onDelete: () -> Unit,
) {
    ElevatedCard(onClick = onEdit) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(rule.name, fontWeight = FontWeight.Bold)
                    Text(
                        rule.packageName,
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                Switch(
                    checked = rule.enabled,
                    onCheckedChange = onToggleEnabled,
                )
            }

            FlowRow(
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                SummaryChip("倒计时 ${rule.delaySeconds}秒")
                SummaryChip("冷却 ${rule.cooldownSeconds}秒")
                SummaryChip(
                    if (rule.reinterventionSeconds > 0) "再次提醒 ${formatDuration(rule.reinterventionSeconds)}"
                    else "再次提醒关闭"
                )
                SummaryChip(if (rule.dailyLimit > 0) "每日上限 ${rule.dailyLimit} 次" else "每日上限关闭")
                SummaryChip("临时放行 ${rule.snoozeMinutes}分钟")
                SummaryChip(activeWindowLabel(rule.activeStartTime, rule.activeEndTime))
                SummaryChip(if (rule.dismissToHome) "放弃返回桌面" else "仅记录放弃")
                if (rule.hasActiveTemporaryException(java.time.Instant.now())) {
                    SummaryChip("放行到 ${formatTimestamp(rule.temporaryExceptionUntil)}")
                }
            }

            Text(rule.promptTitle, style = MaterialTheme.typography.bodyMedium)
            Text(
                rule.promptBody,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )

            Row(horizontalArrangement = Arrangement.End, modifier = Modifier.fillMaxWidth()) {
                TextButton(onClick = onSnooze) {
                    Text("放行${rule.snoozeMinutes}分钟")
                }
                IconButton(onClick = onDelete) {
                    Icon(Icons.Rounded.Delete, contentDescription = "删除规则")
                }
            }
        }
    }
}

@Composable
private fun LogCard(entry: UsageLogEntry) {
    ElevatedCard {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Rounded.NotificationsActive, contentDescription = null)
                Spacer(modifier = Modifier.size(10.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text(entry.ruleName, fontWeight = FontWeight.Bold)
                    Text(
                        "${entry.appLabel} · ${formatTimestamp(entry.timestamp)}",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                Text(if (entry.decision == "continue") "继续" else "放弃")
            }

            Text(
                "分类：${IntentionCategories.displayLabelFor(entry.intentionCategory)}",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            if (entry.intention.isNotBlank()) {
                Text("意图：${entry.intention}")
            }
            if (entry.sessionOutcome.isNotBlank()) {
                Text("复盘：${entry.sessionOutcome}")
            }
            if (entry.durationSeconds > 0) {
                Text("前台停留：${formatDuration(entry.durationSeconds)}")
            }
            if (entry.dismissedToHome && entry.decision == "dismiss") {
                Text(
                    "已返回桌面",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun AppPickerSheet(
    installedApps: List<InstalledApp>,
    onDismiss: () -> Unit,
    onSelectApp: (InstalledApp) -> Unit,
) {
    var query by rememberSaveable { mutableStateOf("") }
    val filteredApps = remember(query, installedApps) {
        if (query.isBlank()) {
            installedApps
        } else {
            installedApps.filter { app ->
                app.label.contains(query, ignoreCase = true) ||
                    app.packageName.contains(query, ignoreCase = true)
            }
        }
    }

    ModalBottomSheet(onDismissRequest = onDismiss) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp),
        ) {
            Text("选择要拦截的应用", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
            Spacer(modifier = Modifier.height(12.dp))
            OutlinedTextField(
                value = query,
                onValueChange = { query = it },
                modifier = Modifier.fillMaxWidth(),
                label = { Text("搜索应用名或包名") },
            )
            Spacer(modifier = Modifier.height(12.dp))
            LazyColumn(
                modifier = Modifier.fillMaxWidth(),
                contentPadding = PaddingValues(bottom = 24.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                items(filteredApps.take(200), key = { it.packageName }) { app ->
                    ElevatedCard(onClick = { onSelectApp(app) }) {
                        Column(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(14.dp),
                        ) {
                            Text(app.label, fontWeight = FontWeight.Bold)
                            Text(
                                app.packageName,
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun RuleEditorDialog(
    initialRule: AppRule,
    onDismiss: () -> Unit,
    onConfirm: (AppRule) -> Unit,
) {
    var name by rememberSaveable(initialRule.id) { mutableStateOf(initialRule.name) }
    var promptTitle by rememberSaveable(initialRule.id) { mutableStateOf(initialRule.promptTitle) }
    var promptBody by rememberSaveable(initialRule.id) { mutableStateOf(initialRule.promptBody) }
    var continueLabel by rememberSaveable(initialRule.id) { mutableStateOf(initialRule.continueLabel) }
    var dismissLabel by rememberSaveable(initialRule.id) { mutableStateOf(initialRule.dismissLabel) }
    var delayText by rememberSaveable(initialRule.id) { mutableStateOf(initialRule.delaySeconds.toString()) }
    var cooldownText by rememberSaveable(initialRule.id) { mutableStateOf(initialRule.cooldownSeconds.toString()) }
    var reinterventionText by rememberSaveable(initialRule.id) {
        mutableStateOf(initialRule.reinterventionSeconds.toString())
    }
    var dailyLimitText by rememberSaveable(initialRule.id) { mutableStateOf(initialRule.dailyLimit.toString()) }
    var snoozeMinutesText by rememberSaveable(initialRule.id) { mutableStateOf(initialRule.snoozeMinutes.toString()) }
    var activeStartTime by rememberSaveable(initialRule.id) { mutableStateOf(initialRule.activeStartTime) }
    var activeEndTime by rememberSaveable(initialRule.id) { mutableStateOf(initialRule.activeEndTime) }
    var dismissToHome by rememberSaveable(initialRule.id) { mutableStateOf(initialRule.dismissToHome) }
    var enabled by rememberSaveable(initialRule.id) { mutableStateOf(initialRule.enabled) }
    var errorText by rememberSaveable(initialRule.id) { mutableStateOf("") }

    AlertDialog(
        onDismissRequest = onDismiss,
        confirmButton = {
            Button(
                onClick = {
                    val delay = delayText.toIntOrNull()
                    val cooldown = cooldownText.toIntOrNull()
                    val reintervention = reinterventionText.toIntOrNull()
                    val dailyLimit = dailyLimitText.toIntOrNull()
                    val snoozeMinutes = snoozeMinutesText.toIntOrNull()
                    if (name.isBlank()) {
                        errorText = "名称不能为空。"
                        return@Button
                    }
                    if (delay == null || delay < 0 ||
                        cooldown == null || cooldown < 0 ||
                        reintervention == null || reintervention < 0 ||
                        dailyLimit == null || dailyLimit < 0 ||
                        snoozeMinutes == null || snoozeMinutes <= 0
                    ) {
                        errorText = "倒计时、冷却时间、再次提醒、每日上限必须大于等于 0，临时放行必须大于 0。"
                        return@Button
                    }
                    val activeStart = activeStartTime.trim()
                    val activeEnd = activeEndTime.trim()
                    if (activeStart.isBlank() != activeEnd.isBlank()) {
                        errorText = "启用开始和启用结束必须同时填写，或同时留空。"
                        return@Button
                    }
                    if (activeStart.isNotBlank() && (!isClockTimeText(activeStart) || !isClockTimeText(activeEnd))) {
                        errorText = "启用时段必须使用 HH:MM 格式，例如 09:00。"
                        return@Button
                    }
                    onConfirm(
                        initialRule.copy(
                            name = name.trim(),
                            promptTitle = promptTitle.trim().ifBlank { "先停两秒" },
                            promptBody = promptBody.trim().ifBlank { "你刚打开了 {app}。现在具体要做什么？" },
                            continueLabel = continueLabel.trim().ifBlank { "继续使用" },
                            dismissLabel = dismissLabel.trim().ifBlank { "先不用" },
                            delaySeconds = delay,
                            cooldownSeconds = cooldown,
                            reinterventionSeconds = reintervention,
                            dailyLimit = dailyLimit,
                            snoozeMinutes = snoozeMinutes,
                            activeStartTime = activeStart,
                            activeEndTime = activeEnd,
                            dismissToHome = dismissToHome,
                            enabled = enabled,
                        ),
                    )
                },
            ) {
                Text("保存")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) {
                Text("取消")
            }
        },
        title = { Text("编辑规则") },
        text = {
            Column(
                modifier = Modifier.verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Text(
                    "应用：${initialRule.packageName}",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Text(
                    "快速模板",
                    style = MaterialTheme.typography.bodyMedium,
                    fontWeight = FontWeight.Bold,
                )
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    RULE_TEMPLATES.forEach { template ->
                        FilterChip(
                            selected = false,
                            onClick = {
                                val updated = applyRuleTemplate(
                                    initialRule.copy(
                                        name = name,
                                        promptTitle = promptTitle,
                                        promptBody = promptBody,
                                        continueLabel = continueLabel,
                                        dismissLabel = dismissLabel,
                                        delaySeconds = delayText.toIntOrNull() ?: initialRule.delaySeconds,
                                        cooldownSeconds = cooldownText.toIntOrNull() ?: initialRule.cooldownSeconds,
                                        reinterventionSeconds = reinterventionText.toIntOrNull()
                                            ?: initialRule.reinterventionSeconds,
                                        dailyLimit = dailyLimitText.toIntOrNull() ?: initialRule.dailyLimit,
                                        snoozeMinutes = snoozeMinutesText.toIntOrNull() ?: initialRule.snoozeMinutes,
                                        activeStartTime = activeStartTime,
                                        activeEndTime = activeEndTime,
                                        dismissToHome = dismissToHome,
                                        enabled = enabled,
                                    ),
                                    template.id,
                                )
                                promptTitle = updated.promptTitle
                                promptBody = updated.promptBody
                                continueLabel = updated.continueLabel
                                dismissLabel = updated.dismissLabel
                                delayText = updated.delaySeconds.toString()
                                cooldownText = updated.cooldownSeconds.toString()
                                reinterventionText = updated.reinterventionSeconds.toString()
                                dailyLimitText = updated.dailyLimit.toString()
                                snoozeMinutesText = updated.snoozeMinutes.toString()
                                activeStartTime = updated.activeStartTime
                                activeEndTime = updated.activeEndTime
                                dismissToHome = updated.dismissToHome
                            },
                            label = { Text(template.label) },
                        )
                    }
                }
                OutlinedTextField(
                    value = name,
                    onValueChange = { name = it },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("名称") },
                )
                OutlinedTextField(
                    value = promptTitle,
                    onValueChange = { promptTitle = it },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("提示标题") },
                )
                OutlinedTextField(
                    value = promptBody,
                    onValueChange = { promptBody = it },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("提示正文") },
                    supportingText = { Text("支持 {app} 和 {package} 占位符。") },
                )
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(
                        value = delayText,
                        onValueChange = { delayText = it },
                        modifier = Modifier.weight(1f),
                        label = { Text("倒计时秒数") },
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    )
                    OutlinedTextField(
                        value = cooldownText,
                        onValueChange = { cooldownText = it },
                        modifier = Modifier.weight(1f),
                        label = { Text("冷却秒数") },
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    )
                }
                OutlinedTextField(
                    value = reinterventionText,
                    onValueChange = { reinterventionText = it },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("再次提醒秒数") },
                    supportingText = { Text("继续使用后仍停留在该应用，超过这个时间会再次提醒；填 0 关闭。") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                )
                OutlinedTextField(
                    value = dailyLimitText,
                    onValueChange = { dailyLimitText = it },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("每日打开次数上限") },
                    supportingText = { Text("超过后自动记录为放弃并按规则返回桌面；填 0 关闭。") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                )
                OutlinedTextField(
                    value = snoozeMinutesText,
                    onValueChange = { snoozeMinutesText = it },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("临时放行分钟数") },
                    supportingText = { Text("规则卡片上的“放行”按钮会使用这个时长。") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                )
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(
                        value = activeStartTime,
                        onValueChange = { activeStartTime = it },
                        modifier = Modifier.weight(1f),
                        label = { Text("启用开始") },
                        supportingText = { Text("HH:MM，可空") },
                    )
                    OutlinedTextField(
                        value = activeEndTime,
                        onValueChange = { activeEndTime = it },
                        modifier = Modifier.weight(1f),
                        label = { Text("启用结束") },
                        supportingText = { Text("可跨午夜") },
                    )
                }
                OutlinedTextField(
                    value = continueLabel,
                    onValueChange = { continueLabel = it },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("继续按钮文案") },
                )
                OutlinedTextField(
                    value = dismissLabel,
                    onValueChange = { dismissLabel = it },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("放弃按钮文案") },
                )

                SettingToggleRow(
                    title = "启用规则",
                    checked = enabled,
                    onCheckedChange = { enabled = it },
                )
                SettingToggleRow(
                    title = "放弃时返回桌面",
                    checked = dismissToHome,
                    onCheckedChange = { dismissToHome = it },
                )

                if (errorText.isNotBlank()) {
                    Text(errorText, color = MaterialTheme.colorScheme.error)
                }
            }
        },
    )
}

private fun activeWindowLabel(start: String, end: String): String {
    return if (start.isBlank() || end.isBlank()) {
        "全天生效"
    } else {
        "$start-$end 生效"
    }
}

private fun isClockTimeText(value: String): Boolean {
    val parts = value.split(":")
    if (parts.size != 2 || parts[0].length != 2 || parts[1].length != 2) {
        return false
    }
    val hour = parts[0].toIntOrNull() ?: return false
    val minute = parts[1].toIntOrNull() ?: return false
    return hour in 0..23 && minute in 0..59
}

@Composable
private fun SettingToggleRow(
    title: String,
    checked: Boolean,
    onCheckedChange: (Boolean) -> Unit,
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(title, modifier = Modifier.weight(1f))
        Checkbox(checked = checked, onCheckedChange = onCheckedChange)
    }
}
