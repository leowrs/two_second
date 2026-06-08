from __future__ import annotations

import os
import queue
import tkinter as tk
from datetime import datetime, timedelta
from numbers import Integral
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .activity_log import ActivityLogStore, UNCATEGORIZED_LABEL
from .config import ConfigStore
from .diagnostics import DiagnosticsLogger
from .engine import InterventionEngine, InterventionGate
from .models import (
    DEFAULT_CONTINUE_LABEL,
    DEFAULT_COOLDOWN_SECONDS,
    DEFAULT_DELAY_SECONDS,
    DEFAULT_DISMISS_LABEL,
    DEFAULT_PROMPT_BODY,
    DEFAULT_PROMPT_TITLE,
    DEFAULT_REINTERVENTION_SECONDS,
    Decision,
    InterventionRequest,
    InterventionResponse,
    MonitorEvent,
    ProcessInfo,
    Rule,
    SESSION_OUTCOME_COMPLETED,
    SESSION_OUTCOME_DRIFTED,
    SESSION_OUTCOME_UNNECESSARY,
    SUPPORTED_INTENTION_CATEGORIES,
    SUPPORTED_SESSION_OUTCOMES,
    _normalize_path,
)
from .monitor import ForegroundWindowMonitor, ProcessMonitor
from .process_control import PsutilProcessController
from .rule_packs import DEFAULT_RULE_PACK_ID, RULE_PACKS, build_rule_pack_rules
from .rule_templates import RULE_TEMPLATES, apply_rule_template, find_rule_template_by_label

QUICK_INTENTIONS = ("回一条消息", "查一条通知", "发一个文件", "处理急事")


def _format_prompt(template: str, process: ProcessInfo) -> str:
    return (
        template.replace("{app}", process.display_name).replace("{path}", process.exe_path)
        if template
        else process.display_name
    )


def _format_duration(seconds: int) -> str:
    if seconds <= 0:
        return "0秒"
    minutes, remaining = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}小时{minutes}分{remaining}秒"
    if minutes:
        return f"{minutes}分{remaining}秒"
    return f"{remaining}秒"


def _format_decision_label(decision: str, terminated: bool) -> str:
    if decision == Decision.CONTINUE.value:
        return "继续使用"
    if decision == Decision.DISMISS.value and terminated:
        return "先不用，并已关闭应用"
    if decision == Decision.DISMISS.value:
        return "先不用"
    return decision


def _format_enabled(enabled: bool) -> str:
    return "是" if enabled else "否"


def _format_rule_state(rule: Rule) -> str:
    if not rule.enabled:
        return "否"
    if rule.has_active_temporary_exception(datetime.now()):
        return "放行中"
    return "是"


def _format_active_window(rule: Rule) -> str:
    if not rule.active_start_time or not rule.active_end_time:
        return "全天"
    return f"{rule.active_start_time}-{rule.active_end_time}"


def _is_valid_time_text(value: str) -> bool:
    parts = value.strip().split(":")
    if len(parts) != 2 or len(parts[0]) != 2 or len(parts[1]) != 2:
        return False
    if not parts[0].isdigit() or not parts[1].isdigit():
        return False
    hour = int(parts[0])
    minute = int(parts[1])
    return 0 <= hour <= 23 and 0 <= minute <= 59


def _normalize_rule_target(process_name: str, process_path: str) -> tuple[str, str]:
    normalized_path = _normalize_path(process_path)
    normalized_name = process_name.strip().lower() or Path(process_path).name.strip().lower()
    return normalized_name, normalized_path


def _preserved_temporary_exception_until(
    existing_rule: Rule | None,
    process_name: str,
    process_path: str,
) -> str:
    if existing_rule is None:
        return ""
    previous_name, previous_path = _normalize_rule_target(
        existing_rule.process_name,
        existing_rule.process_path,
    )
    current_name, current_path = _normalize_rule_target(process_name, process_path)
    if previous_path:
        if current_path and previous_path == current_path:
            return existing_rule.temporary_exception_until
        return ""
    if previous_name and previous_name == current_name:
        return existing_rule.temporary_exception_until
    return ""


def _first_success_prefill_values(executable_path: str) -> dict[str, str]:
    path = Path(executable_path)
    process_name = path.name
    return {
        "name": path.stem or process_name or "新规则",
        "process_name": process_name,
        "process_path": str(path),
    }


def _is_supported_category(category: str) -> bool:
    return category in SUPPORTED_INTENTION_CATEGORIES


def _display_intention(category: str, intention: str) -> str:
    category_label = category if _is_supported_category(category) else UNCATEGORIZED_LABEL
    intention_text = intention.strip()
    return f"[{category_label}] {intention_text}" if intention_text else f"[{category_label}]"


def _safe_int(value: object, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    try:
        if isinstance(value, Integral):
            parsed = int(value)
        elif isinstance(value, str):
            parsed = int(value)
        else:
            return default
    except (TypeError, ValueError, OverflowError):
        return default
    return parsed if parsed >= 0 else default


def _summary_dict_items(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _non_negative_delay_ms(value: str, default: int = 700) -> int:
    try:
        parsed = int(value.strip())
    except ValueError:
        return default
    return parsed if parsed >= 0 else default


def _format_top_items(items: list[dict[str, object]], label_key: str, empty_label: str) -> str:
    if not items:
        return empty_label
    formatted: list[str] = []
    for item in items:
        label = str(item.get(label_key, "")).strip() or empty_label
        count = _safe_int(item.get("count", 0))
        formatted.append(f"{label}×{count}")
    return "、".join(formatted)


def _format_target_effectiveness(items: list[dict[str, object]]) -> str:
    if not items:
        return "暂无"
    formatted: list[str] = []
    for item in items:
        target = str(item.get("target", "")).strip() or "未知目标"
        continue_rate = _safe_int(item.get("continue_rate", 0))
        dismiss_rate = _safe_int(item.get("dismiss_rate", 0))
        average_duration = _format_duration(_safe_int(item.get("average_duration_seconds", 0)))
        formatted.append(f"{target} 继续{continue_rate}% 放弃{dismiss_rate}% 均时{average_duration}")
    return "；".join(formatted)


def _format_high_risk_hours(items: list[dict[str, object]]) -> str:
    if not items:
        return "暂无"
    formatted: list[str] = []
    for item in items:
        label = str(item.get("label", "")).strip() or "未知时段"
        impulse_rate = _safe_int(item.get("impulse_rate", 0))
        continue_rate = _safe_int(item.get("continue_rate", 0))
        tracked = _format_duration(_safe_int(item.get("tracked_seconds", 0)))
        formatted.append(f"{label} 冲动{impulse_rate}% 继续{continue_rate}% 记录{tracked}")
    return "；".join(formatted)


def _format_today_receipt(summary: dict[str, object]) -> str:
    return (
        f"今日已拦截 {_safe_int(summary.get('today_total', 0))} 次"
        f" | 冲动打开 {_safe_int(summary.get('today_impulse_opens', 0))} 次"
        f" | 平衡分 {_safe_int(summary.get('today_balance_score', 0))}"
    )


def _build_summary_text(summary: dict[str, object]) -> str:
    tracked_seconds = _safe_int(summary.get("tracked_seconds", 0))
    today_tracked_seconds = _safe_int(summary.get("today_tracked_seconds", 0))
    today_line = (
        f"今日 {_safe_int(summary.get('today_total', 0))} | 继续 {_safe_int(summary.get('today_continue', 0))} | "
        f"放弃 {_safe_int(summary.get('today_dismiss', 0))} | "
        f"冲动打开 {_safe_int(summary.get('today_impulse_opens', 0))} | "
        f"平衡分 {_safe_int(summary.get('today_balance_score', 0))} | "
        f"已记录 {_format_duration(today_tracked_seconds)}"
    )
    totals_line = (
        f"总计 {_safe_int(summary.get('total', 0))} | 继续 {_safe_int(summary.get('continue', 0))} | "
        f"放弃 {_safe_int(summary.get('dismiss', 0))} | 冲动打开 {_safe_int(summary.get('impulse_opens', 0))} | "
        f"已记录 {_format_duration(tracked_seconds)}"
    )
    review_line = (
        f"复盘：完成 {_safe_int(summary.get('review_completed', 0))} | "
        f"跑偏 {_safe_int(summary.get('review_drifted', 0))} | "
        f"没必要 {_safe_int(summary.get('review_unnecessary', 0))}"
    )
    top_categories_line = "高频类别：" + _format_top_items(
        _summary_dict_items(summary.get("top_categories", [])),
        "category",
        "暂无",
    )
    top_targets_line = "高频目标：" + _format_top_items(
        _summary_dict_items(summary.get("top_targets", [])),
        "target",
        "暂无",
    )
    target_effectiveness_line = "目标效果：" + _format_target_effectiveness(
        _summary_dict_items(summary.get("target_effectiveness", []))
    )
    high_risk_hours_line = "高风险时段：" + _format_high_risk_hours(
        _summary_dict_items(summary.get("high_risk_hours", []))
    )
    lines = [
        today_line,
        totals_line,
        review_line,
        top_categories_line,
        top_targets_line,
        target_effectiveness_line,
        high_risk_hours_line,
    ]
    skipped_rows = _safe_int(summary.get("skipped_rows", 0))
    if skipped_rows > 0:
        lines.append(f"数据提醒：已跳过 {skipped_rows} 条无法读取的历史记录")
    read_error = str(summary.get("read_error", "")).strip()
    if read_error:
        lines.append(f"数据提醒：历史记录暂时无法读取：{read_error}")
    write_error = str(summary.get("write_error", "")).strip()
    if write_error:
        write_error_count = _safe_int(summary.get("write_error_count", 0))
        failure_suffix = f"（已失败 {write_error_count} 次）" if write_error_count > 0 else ""
        lines.append(f"数据提醒：活动记录暂时无法写入：{write_error}{failure_suffix}")
    return "\n".join(lines)


class InterventionOverlay(tk.Toplevel):
    def __init__(self, master: tk.Tk, request: InterventionRequest) -> None:
        super().__init__(master)
        self._request = request
        self._response: InterventionResponse | None = None
        self._deadline_ms = max(0, request.effective_delay_seconds) * 1000
        self._remaining_ms = self._deadline_ms
        self._countdown_complete = request.effective_delay_seconds <= 0
        self._auto_intention = os.environ.get("TWO_SECOND_AUTO_INTENTION", "").strip()
        auto_category = os.environ.get("TWO_SECOND_AUTO_CATEGORY", "").strip()
        self._auto_category = auto_category if _is_supported_category(auto_category) else ""

        self.title("two_second")
        self.configure(bg="#0b1220")
        self.attributes("-topmost", True)
        self.attributes("-fullscreen", True)
        self.protocol("WM_DELETE_WINDOW", lambda: None)
        self.bind("<Escape>", lambda _event: None)
        self.grab_set()
        self.focus_force()

        screen_width = self.winfo_screenwidth()
        screen_height = self.winfo_screenheight()
        card_width = min(860, max(740, screen_width - 180))
        card_height = min(560, max(500, screen_height - 180))

        card = tk.Frame(self, bg="#111827", bd=0, highlightthickness=0)
        card.place(relx=0.5, rely=0.5, anchor="center", width=card_width, height=card_height)

        eyebrow = tk.Label(
            card,
            text="有意识地打开它",
            fg="#7dd3fc",
            bg="#111827",
            font=("Segoe UI", 12, "bold"),
        )
        eyebrow.pack(pady=(24, 6))

        title = tk.Label(
            card,
            text=request.rule.prompt_title,
            fg="#f9fafb",
            bg="#111827",
            font=("Segoe UI", 22, "bold"),
        )
        title.pack(padx=48, pady=(0, 12))

        body = tk.Label(
            card,
            text=_format_prompt(request.rule.prompt_body, request.process),
            fg="#d1d5db",
            bg="#111827",
            font=("Segoe UI", 14),
            wraplength=card_width - 180,
            justify="center",
        )
        body.pack(padx=48)

        app_line = tk.Label(
            card,
            text=f"目标应用：{request.process.display_name} · 今日第 {max(1, request.trigger_count_today)} 次",
            fg="#9ca3af",
            bg="#111827",
            font=("Segoe UI", 11),
        )
        app_line.pack(pady=(14, 8))

        self._countdown_var = tk.StringVar()
        countdown = tk.Label(
            card,
            textvariable=self._countdown_var,
            fg="#fbbf24",
            bg="#111827",
            font=("Segoe UI", 20, "bold"),
        )
        countdown.pack(pady=(0, 14))

        prompt = tk.Label(
            card,
            text="先选这次打开的类别，再写清楚具体要做什么。",
            fg="#e5e7eb",
            bg="#111827",
            font=("Segoe UI", 12, "bold"),
        )
        prompt.pack(anchor="w", padx=74)

        prompt_hint = tk.Label(
            card,
            text="继续前必须写下具体目标；如果决定放弃，可以只选择类别。",
            fg="#94a3b8",
            bg="#111827",
            font=("Segoe UI", 10),
            wraplength=card_width - 200,
            justify="left",
        )
        prompt_hint.pack(anchor="w", padx=74, pady=(4, 8))

        category_label = tk.Label(
            card,
            text="意图类别",
            fg="#e5e7eb",
            bg="#111827",
            font=("Segoe UI", 11, "bold"),
        )
        category_label.pack(anchor="w", padx=74)

        self._category_var = tk.StringVar()
        self._category_picker = ttk.Combobox(
            card,
            textvariable=self._category_var,
            values=SUPPORTED_INTENTION_CATEGORIES,
            state="readonly",
            font=("Segoe UI", 11),
        )
        self._category_picker.pack(padx=74, fill="x", ipady=6, pady=(4, 10))
        self._category_picker.bind("<<ComboboxSelected>>", self._handle_category_change)
        if self._auto_category:
            self._category_var.set(self._auto_category)

        detail_label = tk.Label(
            card,
            text="具体要做什么（继续前必填）",
            fg="#e5e7eb",
            bg="#111827",
            font=("Segoe UI", 11, "bold"),
        )
        detail_label.pack(anchor="w", padx=74)

        self._intention_var = tk.StringVar()
        self._intention_entry = tk.Entry(
            card,
            bg="#0f172a",
            fg="#f8fafc",
            insertbackground="#f8fafc",
            relief="flat",
            font=("Segoe UI", 11),
            textvariable=self._intention_var,
        )
        self._intention_entry.pack(padx=74, fill="x", ipady=10)
        self._intention_entry.bind("<KeyRelease>", self._handle_intention_change)
        self._intention_entry.bind("<Return>", self._handle_return_key)
        if self._auto_intention:
            self._intention_var.set(self._auto_intention)

        quick_row = tk.Frame(card, bg="#111827")
        quick_row.pack(anchor="w", padx=74, pady=(8, 0))
        for action in QUICK_INTENTIONS:
            tk.Button(
                quick_row,
                text=action,
                command=lambda value=action: self._apply_quick_intention(value),
                bg="#1f2937",
                fg="#e5e7eb",
                activebackground="#374151",
                activeforeground="#f9fafb",
                relief="flat",
                padx=10,
                pady=6,
                font=("Segoe UI", 9, "bold"),
            ).pack(side="left", padx=(0, 8))

        self._validation_var = tk.StringVar(value="先选择一个意图类别。")
        validation = tk.Label(
            card,
            textvariable=self._validation_var,
            fg="#94a3b8",
            bg="#111827",
            font=("Segoe UI", 10),
        )
        validation.pack(anchor="w", padx=74, pady=(8, 14))

        button_row = tk.Frame(card, bg="#111827")
        button_row.pack(pady=(0, 12))

        dismiss_button = tk.Button(
            button_row,
            text=request.rule.dismiss_label,
            command=lambda: self._choose(Decision.DISMISS),
            bg="#1f2937",
            fg="#f9fafb",
            activebackground="#374151",
            activeforeground="#f9fafb",
            relief="flat",
            padx=22,
            pady=10,
            font=("Segoe UI", 11, "bold"),
            width=14,
        )
        dismiss_button.grid(row=0, column=0, padx=12)

        self._continue_button = tk.Button(
            button_row,
            text=request.rule.continue_label,
            command=lambda: self._choose(Decision.CONTINUE),
            bg="#2563eb",
            fg="#ffffff",
            activebackground="#1d4ed8",
            activeforeground="#ffffff",
            relief="flat",
            padx=22,
            pady=10,
            font=("Segoe UI", 11, "bold"),
            state="disabled",
            width=14,
        )
        self._continue_button.grid(row=0, column=1, padx=12)

        footnote = tk.Label(
            card,
            text="继续后，two_second 会记录这个应用保持前台状态的时长。",
            fg="#6b7280",
            bg="#111827",
            font=("Segoe UI", 10),
            wraplength=card_width - 200,
            justify="center",
        )
        footnote.pack(padx=48, pady=(4, 0))

        self._refresh_countdown()
        self._refresh_continue_state()
        self.after(200, self._tick)

    def _current_intention(self) -> str:
        return self._intention_var.get().strip()

    def _current_category(self) -> str:
        category = self._category_var.get().strip()
        return category if _is_supported_category(category) else ""

    def _refresh_countdown(self) -> None:
        remaining_seconds = max(0, (self._remaining_ms + 999) // 1000)
        if remaining_seconds > 0:
            self._countdown_var.set(f"{remaining_seconds} 秒后可继续")
        else:
            self._countdown_var.set("现在可以继续")

    def _refresh_continue_state(self) -> None:
        category = self._current_category()
        intention = self._current_intention()
        ready = self._countdown_complete and bool(category) and bool(intention)
        self._continue_button.configure(state="normal" if ready else "disabled")
        if not category:
            self._validation_var.set("先选择一个意图类别。")
        elif not self._countdown_complete:
            remaining_seconds = max(0, (self._remaining_ms + 999) // 1000)
            self._validation_var.set(f"已选“{category}”。再等 {remaining_seconds} 秒，然后继续。")
        elif not intention:
            self._validation_var.set("继续前先写清楚当前要做的事。")
        else:
            self._validation_var.set("可以继续了。继续后会开始记录这次前台使用时长。")

    def _handle_category_change(self, _event: object) -> None:
        self._refresh_continue_state()

    def _handle_intention_change(self, _event: object) -> None:
        self._refresh_continue_state()

    def _apply_quick_intention(self, intention: str) -> None:
        self._intention_var.set(intention)
        self._refresh_continue_state()

    def _handle_return_key(self, _event: object) -> str | None:
        if str(self._continue_button.cget("state")) == "normal":
            self._choose(Decision.CONTINUE)
            return "break"
        return None

    def _tick(self) -> None:
        self.lift()
        self.attributes("-topmost", True)
        if self._countdown_complete:
            return
        self._remaining_ms = max(0, self._remaining_ms - 200)
        self._refresh_countdown()
        if self._remaining_ms <= 0:
            self._countdown_complete = True
        self._refresh_continue_state()
        if not self._countdown_complete:
            self.after(200, self._tick)

    def _choose(self, decision: Decision) -> None:
        category = self._current_category()
        intention = self._current_intention()
        if not category:
            self._validation_var.set("先选择一个意图类别，再决定是否继续。")
            return
        if decision == Decision.CONTINUE and not intention:
            self._validation_var.set("继续前先写清楚当前要做的事。")
            self._refresh_continue_state()
            return
        self._response = InterventionResponse(
            decision=decision,
            intention=intention,
            intention_category=category,
        )
        self.grab_release()
        self.destroy()

    def wait_for_result(self) -> InterventionResponse:
        self.wait_window()
        return self._response or InterventionResponse(
            decision=Decision.DISMISS,
            intention="",
            intention_category="",
        )


class SessionReviewDialog(tk.Toplevel):
    def __init__(self, master: tk.Tk, entry: object) -> None:
        super().__init__(master)
        self._result = ""
        self.title("two_second 复盘")
        self.configure(bg="#111827")
        self.attributes("-topmost", True)
        self.resizable(False, False)
        self.transient(master)
        self.protocol("WM_DELETE_WINDOW", lambda: None)
        self.grab_set()

        self.geometry("460x260")

        card = tk.Frame(self, bg="#111827", padx=28, pady=24)
        card.pack(fill="both", expand=True)

        tk.Label(
            card,
            text="这次使用结束了",
            fg="#7dd3fc",
            bg="#111827",
            font=("Segoe UI", 11, "bold"),
        ).pack(anchor="w")
        tk.Label(
            card,
            text=f"{entry.rule_name} · 已记录 {_format_duration(entry.duration_seconds)}",
            fg="#f9fafb",
            bg="#111827",
            font=("Segoe UI", 18, "bold"),
        ).pack(anchor="w", pady=(8, 10))
        tk.Label(
            card,
            text="顺手选一下，这次结果更接近哪一种？",
            fg="#d1d5db",
            bg="#111827",
            font=("Segoe UI", 11),
        ).pack(anchor="w", pady=(0, 18))

        for outcome in SUPPORTED_SESSION_OUTCOMES:
            tk.Button(
                card,
                text=outcome,
                command=lambda value=outcome: self._choose(value),
                bg="#1f2937",
                fg="#f9fafb",
                activebackground="#374151",
                activeforeground="#f9fafb",
                relief="flat",
                padx=18,
                pady=10,
                font=("Segoe UI", 11, "bold"),
            ).pack(fill="x", pady=4)

    def _choose(self, outcome: str) -> None:
        self._result = outcome
        self.grab_release()
        self.destroy()

    def wait_for_result(self) -> str:
        self.wait_window()
        return self._result


class TkInterventionGate(InterventionGate):
    def __init__(self, root: tk.Tk, diagnostics: DiagnosticsLogger | None = None) -> None:
        self.root = root
        self._diagnostics = diagnostics
        self._auto_decision = os.environ.get("TWO_SECOND_AUTO_DECISION", "").strip().lower()
        self._auto_decision_delay_ms = _non_negative_delay_ms(
            os.environ.get("TWO_SECOND_AUTO_DECISION_DELAY_MS", "700")
        )
        auto_session_outcome = os.environ.get("TWO_SECOND_AUTO_SESSION_OUTCOME", "").strip()
        self._auto_session_outcome = (
            auto_session_outcome if auto_session_outcome in SUPPORTED_SESSION_OUTCOMES else ""
        )

    def present(self, request: InterventionRequest) -> InterventionResponse:
        overlay = InterventionOverlay(self.root, request)
        self._diagnostics and self._diagnostics.log(
            "overlay_created",
            pid=request.process.pid,
            process_name=request.process.name,
            rule_name=request.rule.name,
        )
        if self._auto_decision in {"dismiss", "continue"}:
            decision = Decision.DISMISS if self._auto_decision == "dismiss" else Decision.CONTINUE
            overlay.after(self._auto_decision_delay_ms, lambda: overlay._choose(decision))
        return overlay.wait_for_result()

    def review_session(self, entry: object) -> str:
        dialog = SessionReviewDialog(self.root, entry)
        self._diagnostics and self._diagnostics.log(
            "session_review_created",
            rule_id=entry.rule_id,
            rule_name=entry.rule_name,
            pid=entry.pid,
        )
        if self._auto_session_outcome:
            dialog.after(
                self._auto_decision_delay_ms,
                lambda: dialog._choose(self._auto_session_outcome),
            )
        return dialog.wait_for_result()


class TwoSecondApp:
    def __init__(
        self,
        config_store: ConfigStore,
        log_store: ActivityLogStore,
        diagnostics: DiagnosticsLogger | None = None,
    ) -> None:
        self.config_store = config_store
        self.log_store = log_store
        self.diagnostics = diagnostics
        self.rules = self.config_store.load()
        self.selected_rule_id: str | None = None
        self._closing = False

        self.root = tk.Tk()
        self.root.title("two_second")
        self.root.geometry("1320x800")
        self.root.minsize(1180, 760)

        self.status_var = tk.StringVar(value="就绪")
        self.summary_var = tk.StringVar(value="")
        self.summary_details_var = tk.StringVar(value="")
        self.active_session_var = tk.StringVar(value="当前没有正在记录的会话")

        self._event_queue: queue.Queue[MonitorEvent] = queue.Queue()
        self._pending_process_event: MonitorEvent | None = None
        self._monitor = ProcessMonitor(
            self._event_queue.put,
            poll_interval=0.75,
            diagnostics=self.diagnostics,
        )
        self._foreground_monitor = ForegroundWindowMonitor(
            self._event_queue.put,
            poll_interval=0.35,
            diagnostics=self.diagnostics,
        )
        self._engine = InterventionEngine(
            gate=TkInterventionGate(self.root, diagnostics=self.diagnostics),
            log_store=self.log_store,
            process_controller=PsutilProcessController(),
            diagnostics=self.diagnostics,
            ignored_process_ids={os.getpid()},
        )
        self._engine.update_rules(self.rules)

        self._build_ui()
        self._refresh_rule_table()
        self.refresh_logs()
        self.root.after(250, self._drain_process_events)
        self.root.after(500, self._refresh_active_session_status)
        self.root.protocol("WM_DELETE_WINDOW", self._handle_close)

    def run(self) -> None:
        self.start_monitoring()
        self.root.mainloop()

    def _build_ui(self) -> None:
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)

        notebook = ttk.Notebook(self.root)
        notebook.grid(sticky="nsew", padx=12, pady=12)

        rules_tab = ttk.Frame(notebook, padding=12)
        activity_tab = ttk.Frame(notebook, padding=12)
        notebook.add(rules_tab, text="规则")
        notebook.add(activity_tab, text="活动记录")

        rules_tab.columnconfigure(0, weight=3)
        rules_tab.columnconfigure(1, weight=2)
        rules_tab.rowconfigure(1, weight=1)

        toolbar = ttk.Frame(rules_tab)
        toolbar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        ttk.Button(toolbar, text="新建规则", command=self.clear_form).pack(side="left")
        ttk.Button(toolbar, text="首次设置向导", command=self.start_first_success_flow).pack(side="left", padx=(8, 0))
        ttk.Button(toolbar, text="添加默认规则包", command=self.add_default_rule_pack).pack(
            side="left",
            padx=(8, 0),
        )
        ttk.Button(toolbar, text="保存规则", command=self.save_rule).pack(side="left", padx=(8, 0))
        ttk.Button(toolbar, text="删除规则", command=self.delete_rule).pack(side="left", padx=(8, 0))
        ttk.Button(toolbar, text="临时放行15分钟", command=self.snooze_rule).pack(side="left", padx=(8, 0))
        ttk.Button(toolbar, text="测试拦截", command=self.test_rule).pack(side="left", padx=(8, 0))
        self.monitor_button = ttk.Button(toolbar, text="停止监控", command=self.toggle_monitoring)
        self.monitor_button.pack(side="right")

        self.rule_table = ttk.Treeview(
            rules_tab,
            columns=("name", "process", "delay", "cooldown", "reintervention", "daily_limit", "active_window", "enabled"),
            show="headings",
            height=16,
        )
        self.rule_table.heading("name", text="名称")
        self.rule_table.heading("process", text="进程")
        self.rule_table.heading("delay", text="倒计时")
        self.rule_table.heading("cooldown", text="冷却时间")
        self.rule_table.heading("reintervention", text="再次提醒")
        self.rule_table.heading("daily_limit", text="每日上限")
        self.rule_table.heading("active_window", text="生效时段")
        self.rule_table.heading("enabled", text="启用")
        self.rule_table.column("name", width=200)
        self.rule_table.column("process", width=260)
        self.rule_table.column("delay", width=80, anchor="center")
        self.rule_table.column("cooldown", width=100, anchor="center")
        self.rule_table.column("reintervention", width=100, anchor="center")
        self.rule_table.column("daily_limit", width=90, anchor="center")
        self.rule_table.column("active_window", width=120, anchor="center")
        self.rule_table.column("enabled", width=80, anchor="center")
        self.rule_table.grid(row=1, column=0, sticky="nsew", padx=(0, 12))
        self.rule_table.bind("<<TreeviewSelect>>", self._load_selected_rule)

        form = ttk.LabelFrame(rules_tab, text="规则编辑", padding=12)
        form.grid(row=1, column=1, sticky="nsew")
        form.columnconfigure(1, weight=1)

        self.name_var = tk.StringVar()
        self.process_name_var = tk.StringVar()
        self.process_path_var = tk.StringVar()
        self.prompt_title_var = tk.StringVar(value=DEFAULT_PROMPT_TITLE)
        self.delay_var = tk.StringVar(value=str(DEFAULT_DELAY_SECONDS))
        self.cooldown_var = tk.StringVar(value=str(DEFAULT_COOLDOWN_SECONDS))
        self.reintervention_var = tk.StringVar(value=str(DEFAULT_REINTERVENTION_SECONDS))
        self.daily_limit_var = tk.StringVar(value="0")
        self.snooze_minutes_var = tk.StringVar(value="15")
        self.active_start_time_var = tk.StringVar()
        self.active_end_time_var = tk.StringVar()
        self.continue_label_var = tk.StringVar(value=DEFAULT_CONTINUE_LABEL)
        self.dismiss_label_var = tk.StringVar(value=DEFAULT_DISMISS_LABEL)
        self.template_var = tk.StringVar()
        self.enabled_var = tk.BooleanVar(value=True)
        self.kill_on_dismiss_var = tk.BooleanVar(value=True)

        row = 0
        ttk.Label(form, text="快速模板").grid(row=row, column=0, sticky="w", pady=4)
        self.template_picker = ttk.Combobox(
            form,
            textvariable=self.template_var,
            values=[template.label for template in RULE_TEMPLATES],
            state="readonly",
        )
        self.template_picker.grid(row=row, column=1, sticky="ew", pady=4)
        ttk.Button(form, text="应用模板", command=self.apply_selected_template).grid(
            row=row, column=2, padx=(8, 0)
        )
        row += 1
        for label_text, widget in [
            ("名称", ttk.Entry(form, textvariable=self.name_var)),
            ("进程名", ttk.Entry(form, textvariable=self.process_name_var)),
            ("进程路径", ttk.Entry(form, textvariable=self.process_path_var)),
            ("提示标题", ttk.Entry(form, textvariable=self.prompt_title_var)),
            ("倒计时（秒）", ttk.Entry(form, textvariable=self.delay_var)),
            ("冷却时间（秒）", ttk.Entry(form, textvariable=self.cooldown_var)),
            ("再次提醒（秒，0为关闭）", ttk.Entry(form, textvariable=self.reintervention_var)),
            ("每日上限（0为关闭）", ttk.Entry(form, textvariable=self.daily_limit_var)),
            ("临时放行（分钟）", ttk.Entry(form, textvariable=self.snooze_minutes_var)),
            ("启用开始（HH:MM，可空）", ttk.Entry(form, textvariable=self.active_start_time_var)),
            ("启用结束（HH:MM，可空）", ttk.Entry(form, textvariable=self.active_end_time_var)),
            ("继续按钮文案", ttk.Entry(form, textvariable=self.continue_label_var)),
            ("放弃按钮文案", ttk.Entry(form, textvariable=self.dismiss_label_var)),
        ]:
            ttk.Label(form, text=label_text).grid(row=row, column=0, sticky="w", pady=4)
            widget.grid(row=row, column=1, sticky="ew", pady=4)
            row += 1

        ttk.Button(form, text="选择 .exe", command=self.browse_executable).grid(
            row=2, column=2, padx=(8, 0)
        )

        ttk.Label(form, text="提示正文").grid(row=row, column=0, sticky="nw", pady=4)
        self.prompt_body_text = tk.Text(form, height=6, width=36, wrap="word")
        self.prompt_body_text.grid(row=row, column=1, columnspan=2, sticky="ew", pady=4)
        self.prompt_body_text.insert("1.0", DEFAULT_PROMPT_BODY)
        row += 1

        ttk.Checkbutton(form, text="启用规则", variable=self.enabled_var).grid(
            row=row, column=0, sticky="w", pady=6
        )
        ttk.Checkbutton(
            form,
            text="放弃时关闭应用",
            variable=self.kill_on_dismiss_var,
        ).grid(row=row, column=1, sticky="w", pady=6)
        row += 1

        example = ttk.Label(
            form,
            text="提示正文支持 {app} 和 {path}。弹窗中继续前必须选择类别并填写具体意图，放弃可只选类别。",
            foreground="#475569",
        )
        example.grid(row=row, column=0, columnspan=3, sticky="w", pady=(6, 0))

        activity_tab.columnconfigure(0, weight=1)
        activity_tab.rowconfigure(2, weight=1)
        activity_toolbar = ttk.Frame(activity_tab)
        activity_toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ttk.Button(activity_toolbar, text="刷新", command=self.refresh_logs).pack(side="left")
        ttk.Label(activity_toolbar, textvariable=self.summary_var).pack(side="right")

        summary_panel = ttk.LabelFrame(activity_tab, text="摘要", padding=10)
        summary_panel.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        ttk.Label(
            summary_panel,
            textvariable=self.summary_details_var,
            justify="left",
        ).pack(anchor="w")

        self.log_table = ttk.Treeview(
            activity_tab,
            columns=("time", "rule", "process", "intention", "decision", "review", "duration"),
            show="headings",
            height=20,
        )
        for column, title, width in [
            ("time", "时间", 170),
            ("rule", "规则", 170),
            ("process", "应用", 150),
            ("intention", "当前意图", 400),
            ("decision", "结果", 140),
            ("review", "复盘", 140),
            ("duration", "前台停留", 130),
        ]:
            self.log_table.heading(column, text=title)
            self.log_table.column(column, width=width, anchor="center" if column != "intention" else "w")
        self.log_table.grid(row=2, column=0, sticky="nsew")

        status_bar = ttk.Frame(self.root)
        status_bar.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 12))
        ttk.Label(status_bar, textvariable=self.status_var).pack(side="left")
        ttk.Label(status_bar, textvariable=self.active_session_var).pack(side="right")

    def _refresh_rule_table(self) -> None:
        for item in self.rule_table.get_children():
            self.rule_table.delete(item)
        for rule in self.rules:
            self.rule_table.insert(
                "",
                "end",
                iid=rule.id,
                values=(
                    rule.name,
                    rule.process_name or Path(rule.process_path).name,
                    _format_duration(rule.delay_seconds),
                    _format_duration(rule.cooldown_seconds),
                    _format_duration(rule.reintervention_seconds) if rule.reintervention_seconds > 0 else "关闭",
                    str(rule.daily_limit) if rule.daily_limit > 0 else "关闭",
                    _format_active_window(rule),
                    _format_rule_state(rule),
                ),
            )
        self._engine.update_rules(self.rules)

    def _load_selected_rule(self, _event: object) -> None:
        selected = self.rule_table.selection()
        if not selected:
            return
        rule_id = selected[0]
        rule = next((item for item in self.rules if item.id == rule_id), None)
        if rule is None:
            return
        self.selected_rule_id = rule.id
        self.name_var.set(rule.name)
        self.process_name_var.set(rule.process_name)
        self.process_path_var.set(rule.process_path)
        self.template_var.set("")
        self.prompt_title_var.set(rule.prompt_title)
        self.delay_var.set(str(rule.delay_seconds))
        self.cooldown_var.set(str(rule.cooldown_seconds))
        self.reintervention_var.set(str(rule.reintervention_seconds))
        self.daily_limit_var.set(str(rule.daily_limit))
        self.snooze_minutes_var.set(str(rule.snooze_minutes))
        self.active_start_time_var.set(rule.active_start_time)
        self.active_end_time_var.set(rule.active_end_time)
        self.continue_label_var.set(rule.continue_label)
        self.dismiss_label_var.set(rule.dismiss_label)
        self.enabled_var.set(rule.enabled)
        self.kill_on_dismiss_var.set(rule.kill_on_dismiss)
        self.prompt_body_text.delete("1.0", "end")
        self.prompt_body_text.insert("1.0", rule.prompt_body)
        self.status_var.set(f"正在编辑规则：{rule.name}")

    def clear_form(self) -> None:
        self.selected_rule_id = None
        self.name_var.set("")
        self.process_name_var.set("")
        self.process_path_var.set("")
        self.template_var.set("")
        self.prompt_title_var.set(DEFAULT_PROMPT_TITLE)
        self.delay_var.set(str(DEFAULT_DELAY_SECONDS))
        self.cooldown_var.set(str(DEFAULT_COOLDOWN_SECONDS))
        self.reintervention_var.set(str(DEFAULT_REINTERVENTION_SECONDS))
        self.daily_limit_var.set("0")
        self.snooze_minutes_var.set("15")
        self.active_start_time_var.set("")
        self.active_end_time_var.set("")
        self.continue_label_var.set(DEFAULT_CONTINUE_LABEL)
        self.dismiss_label_var.set(DEFAULT_DISMISS_LABEL)
        self.enabled_var.set(True)
        self.kill_on_dismiss_var.set(True)
        self.prompt_body_text.delete("1.0", "end")
        self.prompt_body_text.insert("1.0", DEFAULT_PROMPT_BODY)
        self.status_var.set("正在创建新规则")

    def browse_executable(self) -> None:
        selected = filedialog.askopenfilename(
            title="选择可执行文件",
            filetypes=[("可执行文件", "*.exe"), ("所有文件", "*.*")],
        )
        if not selected:
            return
        self.process_path_var.set(selected)
        self.process_name_var.set(Path(selected).name)
        if not self.name_var.get().strip():
            self.name_var.set(Path(selected).stem)

    def start_first_success_flow(self) -> None:
        selected = filedialog.askopenfilename(
            title="选择一个最想减少无意识打开的应用",
            filetypes=[("可执行文件", "*.exe"), ("所有文件", "*.*")],
        )
        if not selected:
            self.status_var.set("首次设置已取消。")
            return
        values = _first_success_prefill_values(selected)
        self.clear_form()
        self.name_var.set(values["name"])
        self.process_name_var.set(values["process_name"])
        self.process_path_var.set(values["process_path"])
        self.status_var.set("已填好首条规则。保存后，切到这个应用即可体验第一次拦截。")

    def add_default_rule_pack(self) -> None:
        new_rules = build_rule_pack_rules(DEFAULT_RULE_PACK_ID, self.rules)
        pack = next(item for item in RULE_PACKS if item.id == DEFAULT_RULE_PACK_ID)
        if not new_rules:
            self.status_var.set(f"{pack.label} 已经添加过，无需重复添加。")
            return
        candidate_rules = [*self.rules, *new_rules]
        if not self._try_save_rules(candidate_rules, "add_default_rule_pack"):
            return
        self.rules = candidate_rules
        self._refresh_rule_table()
        self.rule_table.selection_set(new_rules[0].id)
        self.selected_rule_id = new_rules[0].id
        self.status_var.set(f"已添加 {pack.label}：{len(new_rules)} 条规则。")

    def apply_selected_template(self) -> None:
        template = find_rule_template_by_label(self.template_var.get())
        if template is None:
            self.status_var.set("先选择一个模板，再应用。")
            return
        rule = apply_rule_template(
            Rule.create(
                name=self.name_var.get().strip() or "模板预览",
                process_name=self.process_name_var.get().strip(),
                process_path=self.process_path_var.get().strip(),
                daily_limit=self.daily_limit_var.get().strip() or 0,
                snooze_minutes=self.snooze_minutes_var.get().strip() or 15,
                active_start_time=self.active_start_time_var.get().strip(),
                active_end_time=self.active_end_time_var.get().strip(),
            ),
            template.id,
        )
        self.prompt_title_var.set(rule.prompt_title)
        self.delay_var.set(str(rule.delay_seconds))
        self.cooldown_var.set(str(rule.cooldown_seconds))
        self.reintervention_var.set(str(rule.reintervention_seconds))
        self.daily_limit_var.set(str(rule.daily_limit))
        self.snooze_minutes_var.set(str(rule.snooze_minutes))
        self.active_start_time_var.set(rule.active_start_time)
        self.active_end_time_var.set(rule.active_end_time)
        self.continue_label_var.set(rule.continue_label)
        self.dismiss_label_var.set(rule.dismiss_label)
        self.kill_on_dismiss_var.set(rule.kill_on_dismiss)
        self.prompt_body_text.delete("1.0", "end")
        self.prompt_body_text.insert("1.0", rule.prompt_body)
        self.status_var.set(f"已应用模板：{template.label}")

    def _rule_from_form(self) -> Rule:
        try:
            delay_seconds = int(self.delay_var.get().strip())
            cooldown_seconds = int(self.cooldown_var.get().strip())
            reintervention_seconds = int(self.reintervention_var.get().strip())
            daily_limit = int(self.daily_limit_var.get().strip())
            snooze_minutes = int(self.snooze_minutes_var.get().strip())
        except ValueError as error:
            raise ValueError("倒计时、冷却时间、再次提醒时间、每日上限和临时放行时长必须是整数。") from error
        if (
            delay_seconds < 0
            or cooldown_seconds < 0
            or reintervention_seconds < 0
            or daily_limit < 0
            or snooze_minutes <= 0
        ):
            raise ValueError("倒计时、冷却时间、再次提醒时间和每日上限不能小于 0，临时放行必须大于 0。")
        active_start_time = self.active_start_time_var.get().strip()
        active_end_time = self.active_end_time_var.get().strip()
        if bool(active_start_time) != bool(active_end_time):
            raise ValueError("启用开始和启用结束必须同时填写，或同时留空。")
        if active_start_time and (
            not _is_valid_time_text(active_start_time) or not _is_valid_time_text(active_end_time)
        ):
            raise ValueError("启用时段必须使用 HH:MM 格式，例如 09:00。")
        process_name = self.process_name_var.get().strip()
        process_path = self.process_path_var.get().strip()
        if not process_name and not process_path:
            raise ValueError("必须填写进程名或进程路径。")
        existing_rule = next((item for item in self.rules if item.id == self.selected_rule_id), None)
        return Rule.create(
            id=self.selected_rule_id,
            name=self.name_var.get().strip(),
            process_name=process_name,
            process_path=process_path,
            prompt_title=self.prompt_title_var.get().strip() or DEFAULT_PROMPT_TITLE,
            prompt_body=self.prompt_body_text.get("1.0", "end").strip(),
            continue_label=self.continue_label_var.get().strip() or DEFAULT_CONTINUE_LABEL,
            dismiss_label=self.dismiss_label_var.get().strip() or DEFAULT_DISMISS_LABEL,
            delay_seconds=delay_seconds,
            cooldown_seconds=cooldown_seconds,
            reintervention_seconds=reintervention_seconds,
            daily_limit=daily_limit,
            snooze_minutes=snooze_minutes,
            active_start_time=active_start_time,
            active_end_time=active_end_time,
            temporary_exception_until=_preserved_temporary_exception_until(
                existing_rule,
                process_name,
                process_path,
            ),
            enabled=self.enabled_var.get(),
            kill_on_dismiss=self.kill_on_dismiss_var.get(),
        )

    def save_rule(self) -> None:
        try:
            rule = self._rule_from_form()
        except ValueError as error:
            messagebox.showerror("规则无效", str(error), parent=self.root)
            return

        existing = next((index for index, item in enumerate(self.rules) if item.id == rule.id), None)
        candidate_rules = list(self.rules)
        if existing is None:
            candidate_rules.append(rule)
            success_status = f"已保存新规则：{rule.name}"
        else:
            candidate_rules[existing] = rule
            success_status = f"已更新规则：{rule.name}"
        if not self._try_save_rules(candidate_rules, "save_rule"):
            return
        self.rules = candidate_rules
        self.status_var.set(success_status)
        self._refresh_rule_table()
        self.rule_table.selection_set(rule.id)
        self.selected_rule_id = rule.id

    def delete_rule(self) -> None:
        if not self.selected_rule_id:
            return
        candidate_rules = [rule for rule in self.rules if rule.id != self.selected_rule_id]
        if not self._try_save_rules(candidate_rules, "delete_rule"):
            return
        self.rules = candidate_rules
        self._refresh_rule_table()
        self.clear_form()
        self.status_var.set("规则已删除")

    def snooze_rule(self) -> None:
        if not self.selected_rule_id:
            self.status_var.set("先选择一条规则，再临时放行。")
            return
        rule = next((item for item in self.rules if item.id == self.selected_rule_id), None)
        if rule is None:
            return
        until_at = datetime.now() + timedelta(minutes=max(1, rule.snooze_minutes))
        payload = rule.to_dict()
        payload["temporary_exception_until"] = until_at.isoformat(timespec="seconds")
        updated_rule = Rule.create(**payload)
        candidate_rules = [updated_rule if item.id == updated_rule.id else item for item in self.rules]
        if not self._try_save_rules(candidate_rules, "snooze_rule"):
            return
        self.rules = candidate_rules
        self._refresh_rule_table()
        self.rule_table.selection_set(updated_rule.id)
        self.selected_rule_id = updated_rule.id
        self.status_var.set(
            f"已临时放行 {max(1, rule.snooze_minutes)} 分钟：{updated_rule.name}，到 {until_at.strftime('%H:%M:%S')}"
        )

    def _try_save_rules(self, rules: list[Rule], operation: str) -> bool:
        try:
            self.config_store.save(rules)
        except OSError as error:
            reason = str(error)
            self.diagnostics and self.diagnostics.log(
                "local_data_write_failed",
                operation=operation,
                reason=reason,
            )
            self.status_var.set(f"配置暂时无法保存：{reason}。请检查数据目录权限或磁盘空间。")
            return False
        return True

    def test_rule(self) -> None:
        try:
            rule = self._rule_from_form()
        except ValueError as error:
            messagebox.showerror("规则无效", str(error), parent=self.root)
            return
        request = InterventionRequest(
            rule=rule,
            process=ProcessInfo(pid=0, name=rule.process_name or "示例应用.exe", exe_path=rule.process_path),
            triggered_at=datetime.now(),
            effective_delay_seconds=rule.delay_seconds,
            trigger_count_today=1,
        )
        response = TkInterventionGate(self.root).present(request)
        self.status_var.set(
            f"测试结果：{_format_decision_label(response.decision.value, terminated=False)}"
            + (
                f" | {_display_intention(response.intention_category, response.intention)}"
                if response.intention_category or response.intention
                else ""
            )
        )

    def refresh_logs(self) -> None:
        for item in self.log_table.get_children():
            self.log_table.delete(item)
        entries = self.log_store.read_recent(limit=200)
        for index, entry in enumerate(reversed(entries)):
            decision_label = _format_decision_label(entry.decision, entry.terminated)
            duration_label = _format_duration(entry.duration_seconds) if entry.duration_seconds else "--"
            self.log_table.insert(
                "",
                "end",
                iid=str(index),
                values=(
                    entry.timestamp,
                    entry.rule_name,
                    entry.process_name,
                    _display_intention(entry.intention_category, entry.intention),
                    decision_label,
                    entry.session_outcome or "--",
                    duration_label,
                ),
            )
        summary = self.log_store.summarize()
        self.summary_var.set(
            f"最近 {len(entries)} 条记录"
        )
        self.summary_details_var.set(_build_summary_text(summary))

    def _report_local_data_write_error(self, operation: str, error: OSError) -> None:
        reason = str(error)
        self.diagnostics and self.diagnostics.log(
            "local_data_write_failed",
            operation=operation,
            reason=reason,
        )
        self.status_var.set(f"本地数据暂时无法写入：{reason}。请检查数据目录权限或磁盘空间。")
        summary = self.log_store.summarize()
        self.summary_details_var.set(_build_summary_text(summary))

    def _drain_process_events(self) -> None:
        if getattr(self, "_closing", False):
            return
        refreshed = False
        try:
            while True:
                event = getattr(self, "_pending_process_event", None)
                if event is None:
                    event = self._event_queue.get_nowait()
                else:
                    self._pending_process_event = None
                try:
                    entries = self._engine.handle_event(event)
                except OSError as error:
                    self._pending_process_event = event
                    self._report_local_data_write_error("process_events", error)
                    break
                if entries:
                    refreshed = True
                    self.diagnostics and self.diagnostics.log(
                        "ui_intervention_recorded",
                        pid=event.process.pid,
                        process_name=event.process.name,
                        decisions=[entry.decision for entry in entries],
                    )
                    latest = entries[-1]
                    summary = self.log_store.summarize()
                    self.status_var.set(
                        f"已记录 {_format_decision_label(latest.decision, latest.terminated)}：{event.process.display_name}"
                        + (f" | {_format_duration(latest.duration_seconds)}" if latest.duration_seconds else "")
                        + f" | {_format_today_receipt(summary)}"
                    )
        except queue.Empty:
            pass

        if refreshed:
            self.refresh_logs()
        self.root.after(250, self._drain_process_events)

    def _refresh_active_session_status(self) -> None:
        if getattr(self, "_closing", False):
            return
        try:
            entries = self._engine.check_active_session(datetime.now())
        except OSError as error:
            self._report_local_data_write_error("active_session_status", error)
            self.root.after(500, self._refresh_active_session_status)
            return
        if entries:
            self.refresh_logs()
            latest = entries[-1]
            summary = self.log_store.summarize()
            self.status_var.set(
                f"已记录 {_format_decision_label(latest.decision, latest.terminated)}：{latest.process_name}"
                + (f" | {_format_duration(latest.duration_seconds)}" if latest.duration_seconds else "")
                + f" | {_format_today_receipt(summary)}"
            )
        session = self._engine.active_session
        if session is None:
            self.active_session_var.set("当前没有正在记录的会话")
        else:
            elapsed_seconds = max(0, int((datetime.now() - session.started_at).total_seconds()))
            intention_suffix = (
                f" | {_display_intention(session.intention_category, session.intention)}"
                if session.intention_category or session.intention
                else ""
            )
            self.active_session_var.set(
                f"记录中：{session.process.display_name} | {_format_duration(elapsed_seconds)}{intention_suffix}"
            )
        self.root.after(500, self._refresh_active_session_status)

    def start_monitoring(self) -> None:
        try:
            self._monitor.start()
            self._foreground_monitor.start()
        except Exception as error:
            self._stop_monitors("start_monitoring")
            self.monitor_button.configure(text="开始监控")
            reason = str(error)
            self.diagnostics and self.diagnostics.log(
                "monitoring_start_failed",
                reason=reason,
            )
            self.status_var.set(f"监控启动失败：{reason}。请查看诊断日志。")
            return
        self.monitor_button.configure(text="停止监控")
        startup_warnings = [
            warning
            for warning in (
                getattr(self._monitor, "startup_warning", ""),
                getattr(self._foreground_monitor, "startup_warning", ""),
            )
            if str(warning).strip()
        ]
        if startup_warnings:
            self.status_var.set(
                "监控已启动，但初始状态读取不完整："
                + "；".join(str(warning).strip() for warning in startup_warnings)
                + "。后续轮询会继续恢复，请查看诊断日志。"
            )
        else:
            self.status_var.set("正在监控应用启动和前台切换")

    def stop_monitoring(self) -> None:
        stop_error = self._stop_monitors("stop_monitoring")
        self.monitor_button.configure(text="开始监控")
        if stop_error:
            self.status_var.set(f"监控停止时遇到问题：{stop_error}。请查看诊断日志。")
        else:
            self.status_var.set("监控已暂停")

    def toggle_monitoring(self) -> None:
        if self._monitor.running:
            self.stop_monitoring()
        else:
            self.start_monitoring()

    def _handle_close(self) -> None:
        self._closing = True
        try:
            self._engine.finalize_active_session(datetime.now())
        except OSError as error:
            self._report_local_data_write_error("finalize_active_session", error)
        self._stop_monitors("handle_close")
        self.root.destroy()

    def _stop_monitors(self, operation: str) -> str:
        errors: list[str] = []
        for monitor in (self._monitor, self._foreground_monitor):
            try:
                monitor.stop()
            except Exception as error:
                errors.append(str(error))
        if errors:
            reason = "; ".join(errors)
            self.diagnostics and self.diagnostics.log(
                "monitoring_stop_failed",
                operation=operation,
                reason=reason,
            )
            return reason
        return ""
