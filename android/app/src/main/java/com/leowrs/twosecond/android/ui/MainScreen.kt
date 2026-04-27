package com.leowrs.twosecond.android.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Android
import androidx.compose.material.icons.rounded.ArrowForward
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Delete
import androidx.compose.material.icons.rounded.MoreVert
import androidx.compose.material.icons.rounded.NotificationsActive
import androidx.compose.material.icons.rounded.Shield
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.AssistChip
import androidx.compose.material3.AssistChipDefaults
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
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
import java.time.Instant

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
    var showSystemNotes by rememberSaveable { mutableStateOf(false) }
    var editingRule by remember { mutableStateOf<AppRule?>(null) }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = {
            TopAppBar(
                title = {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        MinimalMark()
                        Spacer(modifier = Modifier.width(10.dp))
                        Text(
                            text = "two_second",
                            style = MaterialTheme.typography.titleLarge,
                            fontWeight = FontWeight.SemiBold,
                            color = MaterialTheme.colorScheme.onBackground,
                        )
                    }
                },
                actions = {
                    IconButton(onClick = { showSystemNotes = true }) {
                        Icon(Icons.Rounded.MoreVert, contentDescription = "系统说明")
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = MaterialTheme.colorScheme.background,
                    scrolledContainerColor = MaterialTheme.colorScheme.background,
                ),
            )
        },
    ) { padding ->
        LazyColumn(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding),
            contentPadding = PaddingValues(start = 18.dp, end = 18.dp, top = 8.dp, bottom = 32.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            item {
                QuietHero(
                    isEnabled = uiState.isAccessibilityServiceEnabled,
                    onOpenAccessibilitySettings = onOpenAccessibilitySettings,
                )
            }

            item {
                TodayFocusCard(summary = uiState.summary)
            }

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
                SectionTitle(
                    title = "规则",
                    subtitle = "只拦截真正容易顺手打开的应用。",
                    trailing = {
                        TextButton(onClick = { showPicker = true }) {
                            Text("添加")
                        }
                    },
                )
            }

            item {
                RulesPanel(
                    rules = uiState.rules,
                    onToggleRule = onToggleRule,
                    onEditRule = { editingRule = it },
                    onSnoozeRule = onSnoozeRule,
                    onDeleteRule = onDeleteRule,
                    onAddFirstRule = { showPicker = true },
                )
            }

            item {
                SectionTitle(
                    title = "最近活动",
                    subtitle = "用于复盘，不用于制造焦虑。",
                    trailing = {
                        TextButton(onClick = onClearLogs, enabled = uiState.logs.isNotEmpty()) {
                            Text("清空")
                        }
                    },
                )
            }

            item {
                RecentActivityPanel(logs = uiState.logs)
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

        if (showSystemNotes) {
            SystemNotesDialog(onDismiss = { showSystemNotes = false })
        }
    }
}

@Composable
private fun MinimalMark() {
    Box(
        modifier = Modifier
            .size(32.dp)
            .clip(RoundedCornerShape(8.dp))
            .background(MaterialTheme.colorScheme.primary.copy(alpha = 0.10f))
            .border(
                width = 1.dp,
                color = MaterialTheme.colorScheme.primary.copy(alpha = 0.24f),
                shape = RoundedCornerShape(8.dp),
            ),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = "2",
            style = MaterialTheme.typography.titleMedium,
            fontWeight = FontWeight.Bold,
            color = MaterialTheme.colorScheme.primary,
        )
    }
}

@Composable
private fun QuietHero(
    isEnabled: Boolean,
    onOpenAccessibilitySettings: () -> Unit,
) {
    QuietCard {
        Column(
            modifier = Modifier.padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                IconBadge(
                    icon = Icons.Rounded.Shield,
                    tint = if (isEnabled) FocusSage else FocusAmber,
                )
                Spacer(modifier = Modifier.width(14.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = if (isEnabled) "辅助服务已开启" else "先开启辅助服务",
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Text(
                        text = if (isEnabled) "打开受控应用前，会先停一下。"
                        else "Android 端需要它来识别应用入口。",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                StatusPill(
                    text = if (isEnabled) "运行中" else "待开启",
                    selected = isEnabled,
                )
            }

            Text(
                text = "不是锁住你，而是在冲动打开之前，给自己一个清醒的间隔。",
                style = MaterialTheme.typography.headlineSmall,
                fontWeight = FontWeight.Bold,
                color = MaterialTheme.colorScheme.onSurface,
            )

            OutlinedButton(
                onClick = onOpenAccessibilitySettings,
                shape = RoundedCornerShape(8.dp),
                border = androidx.compose.foundation.BorderStroke(
                    width = 1.dp,
                    color = MaterialTheme.colorScheme.outline.copy(alpha = 0.58f),
                ),
            ) {
                Text(if (isEnabled) "查看系统权限" else "去开启")
                Spacer(modifier = Modifier.width(8.dp))
                Icon(Icons.Rounded.ArrowForward, contentDescription = null, modifier = Modifier.size(18.dp))
            }
        }
    }
}

@Composable
private fun TodayFocusCard(summary: AppSummary) {
    QuietCard {
        Column(
            modifier = Modifier.padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(18.dp),
        ) {
            Row(verticalAlignment = Alignment.Bottom) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = "今日",
                        style = MaterialTheme.typography.labelLarge,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    Text(
                        text = summary.todayBalanceScore.toString(),
                        style = MaterialTheme.typography.displayLarge,
                        fontWeight = FontWeight.Bold,
                        color = MaterialTheme.colorScheme.onSurface,
                    )
                    Text(
                        text = "专注平衡分",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                Column(
                    horizontalAlignment = Alignment.End,
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    MetricLine("拦截", "${summary.todayTotal} 次")
                    MetricLine("放弃", "${summary.todayDismissCount} 次")
                    MetricLine("专注", formatDuration(summary.todayTrackedSeconds))
                }
            }

            Surface(
                color = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.62f),
                shape = RoundedCornerShape(8.dp),
            ) {
                Text(
                    text = focusNudge(summary),
                    modifier = Modifier.padding(horizontal = 14.dp, vertical = 12.dp),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

private fun focusNudge(summary: AppSummary): String {
    return when {
        summary.todayTotal == 0 -> "今天还没有触发拦截。保持安静，不需要制造数据。"
        summary.todayImpulseOpenCount == 0 -> "目前没有记录到冲动打开。继续保持这个节奏。"
        summary.todayDismissCount >= summary.todayContinueCount -> "你已经多次在入口处停了下来，这比强制锁定更重要。"
        else -> "今天有 ${summary.todayImpulseOpenCount} 次冲动打开，下一次先写清楚目的。"
    }
}

@Composable
private fun MetricLine(label: String, value: String) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Spacer(modifier = Modifier.width(8.dp))
        Text(
            text = value,
            style = MaterialTheme.typography.titleMedium,
            fontWeight = FontWeight.SemiBold,
            color = MaterialTheme.colorScheme.onSurface,
        )
    }
}

@Composable
private fun FirstSuccessCard(onStart: () -> Unit) {
    QuietCard {
        Column(
            modifier = Modifier.padding(18.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text("先只选一个应用", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            Text(
                text = "不要一次配置太多。先从最容易顺手打开的那个开始。",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Button(onClick = onStart, shape = RoundedCornerShape(8.dp)) {
                Text("选择第一个应用")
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

    QuietCard {
        Row(
            modifier = Modifier.padding(18.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconBadge(icon = Icons.Rounded.Android, tint = MaterialTheme.colorScheme.primary)
            Spacer(modifier = Modifier.width(14.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(pack.label, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                Text(
                    text = "找到 ${candidateRules.size} 个可用目标，建议先少量开启。",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            TextButton(onClick = { onAddRules(candidateRules) }) {
                Text("添加")
            }
        }
    }
}

@Composable
private fun RulesPanel(
    rules: List<AppRule>,
    onToggleRule: (String, Boolean) -> Unit,
    onEditRule: (AppRule) -> Unit,
    onSnoozeRule: (String) -> Unit,
    onDeleteRule: (String) -> Unit,
    onAddFirstRule: () -> Unit,
) {
    QuietCard {
        if (rules.isEmpty()) {
            EmptyState(
                title = "还没有规则",
                body = "添加一个应用后，two_second 才会在入口处介入。",
                actionLabel = "添加规则",
                onAction = onAddFirstRule,
            )
            return@QuietCard
        }

        Column {
            rules.forEachIndexed { index, rule ->
                RuleRow(
                    rule = rule,
                    onToggleEnabled = { enabled -> onToggleRule(rule.id, enabled) },
                    onEdit = { onEditRule(rule) },
                    onSnooze = { onSnoozeRule(rule.id) },
                    onDelete = { onDeleteRule(rule.id) },
                )
                if (index < rules.lastIndex) {
                    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.65f))
                }
            }
        }
    }
}

@Composable
private fun RuleRow(
    rule: AppRule,
    onToggleEnabled: (Boolean) -> Unit,
    onEdit: () -> Unit,
    onSnooze: () -> Unit,
    onDelete: () -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onEdit)
            .padding(horizontal = 16.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            AppInitial(name = rule.name)
            Spacer(modifier = Modifier.width(12.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = rule.name,
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Text(
                    text = rule.packageName,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Switch(
                checked = rule.enabled,
                onCheckedChange = onToggleEnabled,
                colors = SwitchDefaults.colors(
                    checkedThumbColor = Color.White,
                    checkedTrackColor = MaterialTheme.colorScheme.primary,
                ),
            )
        }

        FlowRow(
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            SummaryChip("等 ${rule.delaySeconds} 秒")
            SummaryChip("冷却 ${rule.cooldownSeconds} 秒")
            if (rule.dailyLimit > 0) {
                SummaryChip("每天 ${rule.dailyLimit} 次")
            }
            SummaryChip(activeWindowLabel(rule.activeStartTime, rule.activeEndTime))
            if (rule.hasActiveTemporaryException(Instant.now())) {
                SummaryChip("放行到 ${formatTimestamp(rule.temporaryExceptionUntil)}")
            }
        }

        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.End,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            TextButton(onClick = onSnooze) {
                Text("放行 ${rule.snoozeMinutes} 分钟")
            }
            IconButton(onClick = onDelete) {
                Icon(Icons.Rounded.Delete, contentDescription = "删除规则")
            }
        }
    }
}

@Composable
private fun RecentActivityPanel(logs: List<UsageLogEntry>) {
    QuietCard {
        if (logs.isEmpty()) {
            EmptyState(
                title = "还没有活动",
                body = "第一次触发拦截后，这里会记录你做出的选择。",
            )
            return@QuietCard
        }

        Column(modifier = Modifier.padding(vertical = 4.dp)) {
            logs.take(5).forEachIndexed { index, entry ->
                LogRow(entry = entry)
                if (index < minOf(logs.size, 5) - 1) {
                    HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.65f))
                }
            }
        }
    }
}

@Composable
private fun LogRow(entry: UsageLogEntry) {
    val continued = entry.decision == "continue"
    Row(
        modifier = Modifier.padding(horizontal = 16.dp, vertical = 13.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        IconBadge(
            icon = if (continued) Icons.Rounded.Check else Icons.Rounded.Close,
            tint = if (continued) FocusSage else FocusCoral,
            compact = true,
        )
        Spacer(modifier = Modifier.width(12.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = if (continued) "继续使用了 ${entry.appLabel.ifBlank { entry.ruleName }}"
                else "退出了 ${entry.appLabel.ifBlank { entry.ruleName }}",
                style = MaterialTheme.typography.bodyLarge,
                fontWeight = FontWeight.SemiBold,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Text(
                text = buildLogSubtitle(entry),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }
        Spacer(modifier = Modifier.width(10.dp))
        Text(
            text = formatTimestamp(entry.timestamp),
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

private fun buildLogSubtitle(entry: UsageLogEntry): String {
    val parts = mutableListOf(IntentionCategories.displayLabelFor(entry.intentionCategory))
    if (entry.durationSeconds > 0) {
        parts += formatDuration(entry.durationSeconds)
    }
    if (entry.sessionOutcome.isNotBlank()) {
        parts += entry.sessionOutcome
    }
    return parts.joinToString(" · ")
}

@Composable
private fun SectionTitle(
    title: String,
    subtitle: String,
    trailing: (@Composable () -> Unit)? = null,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(top = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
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
private fun SummaryChip(text: String) {
    AssistChip(
        onClick = {},
        label = { Text(text, style = MaterialTheme.typography.labelMedium) },
        colors = AssistChipDefaults.assistChipColors(
            containerColor = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.72f),
            labelColor = MaterialTheme.colorScheme.onSurfaceVariant,
        ),
        border = null,
        shape = RoundedCornerShape(8.dp),
    )
}

@Composable
private fun StatusPill(text: String, selected: Boolean) {
    Surface(
        color = if (selected) FocusSage.copy(alpha = 0.14f) else FocusAmber.copy(alpha = 0.16f),
        shape = RoundedCornerShape(8.dp),
    ) {
        Text(
            text = text,
            modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp),
            style = MaterialTheme.typography.labelMedium,
            fontWeight = FontWeight.SemiBold,
            color = if (selected) FocusSage else FocusAmber,
        )
    }
}

@Composable
private fun AppInitial(name: String) {
    val label = name.trim().take(1).ifBlank { "?" }
    Box(
        modifier = Modifier
            .size(42.dp)
            .clip(RoundedCornerShape(8.dp))
            .background(MaterialTheme.colorScheme.surfaceVariant),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.titleMedium,
            fontWeight = FontWeight.Bold,
            color = MaterialTheme.colorScheme.primary,
        )
    }
}

@Composable
private fun IconBadge(
    icon: ImageVector,
    tint: Color,
    compact: Boolean = false,
) {
    val size = if (compact) 34.dp else 46.dp
    val iconSize = if (compact) 18.dp else 24.dp
    Box(
        modifier = Modifier
            .size(size)
            .clip(if (compact) CircleShape else RoundedCornerShape(8.dp))
            .background(tint.copy(alpha = 0.12f)),
        contentAlignment = Alignment.Center,
    ) {
        Icon(icon, contentDescription = null, tint = tint, modifier = Modifier.size(iconSize))
    }
}

@Composable
private fun EmptyState(
    title: String,
    body: String,
    actionLabel: String? = null,
    onAction: (() -> Unit)? = null,
) {
    Column(
        modifier = Modifier.padding(18.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text(title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
        Text(
            body,
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        if (actionLabel != null && onAction != null) {
            OutlinedButton(onClick = onAction, shape = RoundedCornerShape(8.dp)) {
                Text(actionLabel)
            }
        }
    }
}

@Composable
private fun QuietCard(content: @Composable () -> Unit) {
    Surface(
        modifier = Modifier.fillMaxWidth(),
        color = MaterialTheme.colorScheme.surface,
        shape = RoundedCornerShape(8.dp),
        tonalElevation = 0.dp,
        shadowElevation = 0.dp,
        border = androidx.compose.foundation.BorderStroke(
            width = 1.dp,
            color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.78f),
        ),
        content = content,
    )
}

@Composable
private fun SystemNotesDialog(onDismiss: () -> Unit) {
    AlertDialog(
        onDismissRequest = onDismiss,
        confirmButton = {
            TextButton(onClick = onDismiss) {
                Text("知道了")
            }
        },
        icon = { Icon(Icons.Rounded.NotificationsActive, contentDescription = null) },
        title = { Text("Android 端边界") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("检测依赖无障碍服务，不会直接枚举或结束第三方进程。")
                Text("放弃时可返回桌面；不同 ROM 的前台事件稳定性可能不同。")
                Text("规则和活动记录保存在本机 DataStore。")
            }
        },
    )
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
                .padding(horizontal = 18.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Text(
                "选择应用",
                style = MaterialTheme.typography.headlineSmall,
                fontWeight = FontWeight.Bold,
            )
            OutlinedTextField(
                value = query,
                onValueChange = { query = it },
                modifier = Modifier.fillMaxWidth(),
                label = { Text("搜索应用名或包名") },
                singleLine = true,
            )
            LazyColumn(
                modifier = Modifier.fillMaxWidth(),
                contentPadding = PaddingValues(bottom = 28.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                items(filteredApps.take(200), key = { it.packageName }) { app ->
                    QuietCard {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable { onSelectApp(app) }
                                .padding(14.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            AppInitial(app.label)
                            Spacer(modifier = Modifier.width(12.dp))
                            Column(modifier = Modifier.weight(1f)) {
                                Text(app.label, fontWeight = FontWeight.SemiBold, maxLines = 1)
                                Text(
                                    app.packageName,
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                )
                            }
                            Icon(Icons.Rounded.ArrowForward, contentDescription = null, modifier = Modifier.size(18.dp))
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
                        errorText = "时间和次数必须填写为有效数字。"
                        return@Button
                    }
                    val activeStart = activeStartTime.trim()
                    val activeEnd = activeEndTime.trim()
                    if (activeStart.isBlank() != activeEnd.isBlank()) {
                        errorText = "启用开始和结束必须同时填写，或同时留空。"
                        return@Button
                    }
                    if (activeStart.isNotBlank() && (!isClockTimeText(activeStart) || !isClockTimeText(activeEnd))) {
                        errorText = "启用时段必须使用 HH:MM 格式。"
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
                shape = RoundedCornerShape(8.dp),
            ) {
                Text("保存")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) {
                Text("取消")
            }
        },
        title = { Text("规则设置") },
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
                Text("模板", style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold)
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
                            shape = RoundedCornerShape(8.dp),
                        )
                    }
                }
                OutlinedTextField(
                    value = name,
                    onValueChange = { name = it },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("名称") },
                    singleLine = true,
                )
                OutlinedTextField(
                    value = promptTitle,
                    onValueChange = { promptTitle = it },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("提示标题") },
                    singleLine = true,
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
                        label = { Text("等待秒数") },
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
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                )
                OutlinedTextField(
                    value = dailyLimitText,
                    onValueChange = { dailyLimitText = it },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("每日打开次数上限") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                )
                OutlinedTextField(
                    value = snoozeMinutesText,
                    onValueChange = { snoozeMinutesText = it },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("临时放行分钟数") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                )
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(
                        value = activeStartTime,
                        onValueChange = { activeStartTime = it },
                        modifier = Modifier.weight(1f),
                        label = { Text("开始") },
                        supportingText = { Text("HH:MM，可空") },
                    )
                    OutlinedTextField(
                        value = activeEndTime,
                        onValueChange = { activeEndTime = it },
                        modifier = Modifier.weight(1f),
                        label = { Text("结束") },
                        supportingText = { Text("可跨午夜") },
                    )
                }
                OutlinedTextField(
                    value = continueLabel,
                    onValueChange = { continueLabel = it },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("继续按钮文案") },
                    singleLine = true,
                )
                OutlinedTextField(
                    value = dismissLabel,
                    onValueChange = { dismissLabel = it },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("放弃按钮文案") },
                    singleLine = true,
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
        "全天"
    } else {
        "$start-$end"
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

private val FocusSage = Color(0xFF2F7D6B)
private val FocusAmber = Color(0xFF9B6A21)
private val FocusCoral = Color(0xFFD46052)
