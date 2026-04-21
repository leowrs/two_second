from __future__ import annotations

import os
import queue
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .activity_log import ActivityLogStore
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
    Decision,
    InterventionRequest,
    InterventionResponse,
    MonitorEvent,
    ProcessInfo,
    Rule,
)
from .monitor import ForegroundWindowMonitor, ProcessMonitor
from .process_control import PsutilProcessController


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


class InterventionOverlay(tk.Toplevel):
    def __init__(self, master: tk.Tk, request: InterventionRequest) -> None:
        super().__init__(master)
        self._request = request
        self._response: InterventionResponse | None = None
        self._deadline_ms = max(0, request.rule.delay_seconds) * 1000
        self._remaining_ms = self._deadline_ms
        self._countdown_complete = request.rule.delay_seconds <= 0
        self._auto_intention = os.environ.get("TWO_SECOND_AUTO_INTENTION", "").strip()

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
        card_height = min(500, max(420, screen_height - 220))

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
            text=f"目标应用：{request.process.display_name}",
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
            text="你现在打开这个应用，具体要完成什么？",
            fg="#e5e7eb",
            bg="#111827",
            font=("Segoe UI", 12, "bold"),
        )
        prompt.pack(anchor="w", padx=74)

        prompt_hint = tk.Label(
            card,
            text="例如：回复一条消息、发送一个文件、看一条通知，或进入一个会议。",
            fg="#94a3b8",
            bg="#111827",
            font=("Segoe UI", 10),
            wraplength=card_width - 200,
            justify="left",
        )
        prompt_hint.pack(anchor="w", padx=74, pady=(4, 8))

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

        self._validation_var = tk.StringVar(value="继续前先写清楚当前要做的事。")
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

    def _refresh_countdown(self) -> None:
        remaining_seconds = max(0, (self._remaining_ms + 999) // 1000)
        if remaining_seconds > 0:
            self._countdown_var.set(f"{remaining_seconds} 秒后可继续")
        else:
            self._countdown_var.set("现在可以继续")

    def _refresh_continue_state(self) -> None:
        intention = self._current_intention()
        ready = self._countdown_complete and bool(intention)
        self._continue_button.configure(state="normal" if ready else "disabled")
        if not intention:
            self._validation_var.set("继续前先写清楚当前要做的事。")
        elif not self._countdown_complete:
            remaining_seconds = max(0, (self._remaining_ms + 999) // 1000)
            self._validation_var.set(f"再等 {remaining_seconds} 秒，然后带着这个目标继续。")
        else:
            self._validation_var.set("可以继续了。继续后会开始记录这次前台使用时长。")

    def _handle_intention_change(self, _event: object) -> None:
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
        intention = self._current_intention()
        if decision == Decision.CONTINUE and not intention:
            self._validation_var.set("继续前需要先说明你要做什么。")
            return
        self._response = InterventionResponse(decision=decision, intention=intention)
        self.grab_release()
        self.destroy()

    def wait_for_result(self) -> InterventionResponse:
        self.wait_window()
        return self._response or InterventionResponse(decision=Decision.DISMISS, intention="")


class TkInterventionGate(InterventionGate):
    def __init__(self, root: tk.Tk, diagnostics: DiagnosticsLogger | None = None) -> None:
        self.root = root
        self._diagnostics = diagnostics
        self._auto_decision = os.environ.get("TWO_SECOND_AUTO_DECISION", "").strip().lower()
        try:
            self._auto_decision_delay_ms = int(
                os.environ.get("TWO_SECOND_AUTO_DECISION_DELAY_MS", "700").strip()
            )
        except ValueError:
            self._auto_decision_delay_ms = 700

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

        self.root = tk.Tk()
        self.root.title("two_second")
        self.root.geometry("1320x800")
        self.root.minsize(1180, 760)

        self.status_var = tk.StringVar(value="就绪")
        self.summary_var = tk.StringVar(value="")
        self.active_session_var = tk.StringVar(value="当前没有正在记录的会话")

        self._event_queue: queue.Queue[MonitorEvent] = queue.Queue()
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
        ttk.Button(toolbar, text="保存规则", command=self.save_rule).pack(side="left", padx=(8, 0))
        ttk.Button(toolbar, text="删除规则", command=self.delete_rule).pack(side="left", padx=(8, 0))
        ttk.Button(toolbar, text="测试拦截", command=self.test_rule).pack(side="left", padx=(8, 0))
        self.monitor_button = ttk.Button(toolbar, text="停止监控", command=self.toggle_monitoring)
        self.monitor_button.pack(side="right")

        self.rule_table = ttk.Treeview(
            rules_tab,
            columns=("name", "process", "delay", "cooldown", "enabled"),
            show="headings",
            height=16,
        )
        self.rule_table.heading("name", text="名称")
        self.rule_table.heading("process", text="进程")
        self.rule_table.heading("delay", text="倒计时")
        self.rule_table.heading("cooldown", text="冷却时间")
        self.rule_table.heading("enabled", text="启用")
        self.rule_table.column("name", width=200)
        self.rule_table.column("process", width=260)
        self.rule_table.column("delay", width=80, anchor="center")
        self.rule_table.column("cooldown", width=100, anchor="center")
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
        self.continue_label_var = tk.StringVar(value=DEFAULT_CONTINUE_LABEL)
        self.dismiss_label_var = tk.StringVar(value=DEFAULT_DISMISS_LABEL)
        self.enabled_var = tk.BooleanVar(value=True)
        self.kill_on_dismiss_var = tk.BooleanVar(value=True)

        row = 0
        for label_text, widget in [
            ("名称", ttk.Entry(form, textvariable=self.name_var)),
            ("进程名", ttk.Entry(form, textvariable=self.process_name_var)),
            ("进程路径", ttk.Entry(form, textvariable=self.process_path_var)),
            ("提示标题", ttk.Entry(form, textvariable=self.prompt_title_var)),
            ("倒计时（秒）", ttk.Entry(form, textvariable=self.delay_var)),
            ("冷却时间（秒）", ttk.Entry(form, textvariable=self.cooldown_var)),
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
            text="提示正文支持 {app} 和 {path}。弹窗中继续前必须填写当前意图。",
            foreground="#475569",
        )
        example.grid(row=row, column=0, columnspan=3, sticky="w", pady=(6, 0))

        activity_tab.columnconfigure(0, weight=1)
        activity_tab.rowconfigure(1, weight=1)
        activity_toolbar = ttk.Frame(activity_tab)
        activity_toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ttk.Button(activity_toolbar, text="刷新", command=self.refresh_logs).pack(side="left")
        ttk.Label(activity_toolbar, textvariable=self.summary_var).pack(side="right")

        self.log_table = ttk.Treeview(
            activity_tab,
            columns=("time", "rule", "process", "intention", "decision", "duration"),
            show="headings",
            height=20,
        )
        for column, title, width in [
            ("time", "时间", 170),
            ("rule", "规则", 170),
            ("process", "应用", 150),
            ("intention", "当前意图", 400),
            ("decision", "结果", 140),
            ("duration", "前台停留", 130),
        ]:
            self.log_table.heading(column, text=title)
            self.log_table.column(column, width=width, anchor="center" if column != "intention" else "w")
        self.log_table.grid(row=1, column=0, sticky="nsew")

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
                    _format_enabled(rule.enabled),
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
        self.prompt_title_var.set(rule.prompt_title)
        self.delay_var.set(str(rule.delay_seconds))
        self.cooldown_var.set(str(rule.cooldown_seconds))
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
        self.prompt_title_var.set(DEFAULT_PROMPT_TITLE)
        self.delay_var.set(str(DEFAULT_DELAY_SECONDS))
        self.cooldown_var.set(str(DEFAULT_COOLDOWN_SECONDS))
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

    def _rule_from_form(self) -> Rule:
        try:
            delay_seconds = int(self.delay_var.get().strip())
            cooldown_seconds = int(self.cooldown_var.get().strip())
        except ValueError as error:
            raise ValueError("倒计时和冷却时间必须是整数。") from error
        if delay_seconds < 0 or cooldown_seconds < 0:
            raise ValueError("倒计时和冷却时间不能小于 0。")
        process_name = self.process_name_var.get().strip()
        process_path = self.process_path_var.get().strip()
        if not process_name and not process_path:
            raise ValueError("必须填写进程名或进程路径。")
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
        if existing is None:
            self.rules.append(rule)
            self.status_var.set(f"已保存新规则：{rule.name}")
        else:
            self.rules[existing] = rule
            self.status_var.set(f"已更新规则：{rule.name}")
        self.config_store.save(self.rules)
        self._refresh_rule_table()
        self.rule_table.selection_set(rule.id)
        self.selected_rule_id = rule.id

    def delete_rule(self) -> None:
        if not self.selected_rule_id:
            return
        self.rules = [rule for rule in self.rules if rule.id != self.selected_rule_id]
        self.config_store.save(self.rules)
        self._refresh_rule_table()
        self.clear_form()
        self.status_var.set("规则已删除")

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
        )
        response = TkInterventionGate(self.root).present(request)
        self.status_var.set(
            f"测试结果：{_format_decision_label(response.decision.value, terminated=False)}"
            + (f" | 意图：{response.intention}" if response.intention else "")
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
                    entry.intention or "--",
                    decision_label,
                    duration_label,
                ),
            )
        summary = self.log_store.summarize()
        self.summary_var.set(
            f"总计 {summary['total']} | 继续 {summary['continue']} | 放弃 {summary['dismiss']} | 已记录 {_format_duration(summary['tracked_seconds'])}"
        )

    def _drain_process_events(self) -> None:
        refreshed = False
        try:
            while True:
                event = self._event_queue.get_nowait()
                entries = self._engine.handle_event(event)
                if entries:
                    refreshed = True
                    self.diagnostics and self.diagnostics.log(
                        "ui_intervention_recorded",
                        pid=event.process.pid,
                        process_name=event.process.name,
                        decisions=[entry.decision for entry in entries],
                    )
                    latest = entries[-1]
                    self.status_var.set(
                        f"已记录 {_format_decision_label(latest.decision, latest.terminated)}：{event.process.display_name}"
                        + (f" | {_format_duration(latest.duration_seconds)}" if latest.duration_seconds else "")
                    )
        except queue.Empty:
            pass

        if refreshed:
            self.refresh_logs()
        self.root.after(250, self._drain_process_events)

    def _refresh_active_session_status(self) -> None:
        session = self._engine.active_session
        if session is None:
            self.active_session_var.set("当前没有正在记录的会话")
        else:
            elapsed_seconds = max(0, int((datetime.now() - session.started_at).total_seconds()))
            intention_suffix = f" | {session.intention}" if session.intention else ""
            self.active_session_var.set(
                f"记录中：{session.process.display_name} | {_format_duration(elapsed_seconds)}{intention_suffix}"
            )
        self.root.after(500, self._refresh_active_session_status)

    def start_monitoring(self) -> None:
        self._monitor.start()
        self._foreground_monitor.start()
        self.monitor_button.configure(text="停止监控")
        self.status_var.set("正在监控应用启动和前台切换")

    def stop_monitoring(self) -> None:
        self._monitor.stop()
        self._foreground_monitor.stop()
        self.monitor_button.configure(text="开始监控")
        self.status_var.set("监控已暂停")

    def toggle_monitoring(self) -> None:
        if self._monitor.running:
            self.stop_monitoring()
        else:
            self.start_monitoring()

    def _handle_close(self) -> None:
        self._monitor.stop()
        self._foreground_monitor.stop()
        self.root.destroy()
