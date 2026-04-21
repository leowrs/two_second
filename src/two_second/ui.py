from __future__ import annotations

import os
import queue
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .activity_log import ActivityLogStore
from .config import ConfigStore
from .diagnostics import DiagnosticsLogger
from .engine import InterventionEngine, InterventionGate
from .models import Decision, InterventionRequest, ProcessInfo, Rule
from .monitor import ForegroundWindowMonitor, ProcessMonitor
from .process_control import PsutilProcessController


def _format_prompt(template: str, process: ProcessInfo) -> str:
    return (
        template.replace("{app}", process.display_name).replace("{path}", process.exe_path)
        if template
        else process.display_name
    )


class InterventionOverlay(tk.Toplevel):
    def __init__(self, master: tk.Tk, request: InterventionRequest) -> None:
        super().__init__(master)
        self._request = request
        self._result: Decision | None = None
        self._deadline_ms = max(0, request.rule.delay_seconds) * 1000
        self._remaining_ms = self._deadline_ms
        self._continue_enabled = request.rule.delay_seconds <= 0

        self.title("two_second")
        self.configure(bg="#0b1220")
        self.attributes("-topmost", True)
        self.attributes("-fullscreen", True)
        self.protocol("WM_DELETE_WINDOW", lambda: None)
        self.bind("<Escape>", lambda _event: None)
        self.grab_set()
        self.focus_force()

        card = tk.Frame(self, bg="#111827", bd=0, highlightthickness=0)
        card.place(relx=0.5, rely=0.5, anchor="center", width=720, height=420)

        eyebrow = tk.Label(
            card,
            text="Launch friction",
            fg="#7dd3fc",
            bg="#111827",
            font=("Segoe UI", 12, "bold"),
        )
        eyebrow.pack(pady=(36, 8))

        title = tk.Label(
            card,
            text=request.rule.prompt_title,
            fg="#f9fafb",
            bg="#111827",
            font=("Segoe UI", 24, "bold"),
        )
        title.pack(padx=48, pady=(0, 18))

        body = tk.Label(
            card,
            text=_format_prompt(request.rule.prompt_body, request.process),
            fg="#d1d5db",
            bg="#111827",
            font=("Segoe UI", 14),
            wraplength=560,
            justify="center",
        )
        body.pack(padx=48)

        app_line = tk.Label(
            card,
            text=f"Target: {request.process.display_name}",
            fg="#9ca3af",
            bg="#111827",
            font=("Segoe UI", 11),
        )
        app_line.pack(pady=(18, 10))

        self._countdown_var = tk.StringVar()
        countdown = tk.Label(
            card,
            textvariable=self._countdown_var,
            fg="#fbbf24",
            bg="#111827",
            font=("Segoe UI", 20, "bold"),
        )
        countdown.pack(pady=(4, 24))

        button_row = tk.Frame(card, bg="#111827")
        button_row.pack(pady=(0, 16))

        dismiss_button = tk.Button(
            button_row,
            text=request.rule.dismiss_label,
            command=lambda: self._choose(Decision.DISMISS),
            bg="#1f2937",
            fg="#f9fafb",
            activebackground="#374151",
            activeforeground="#f9fafb",
            relief="flat",
            padx=26,
            pady=12,
            font=("Segoe UI", 11, "bold"),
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
            padx=26,
            pady=12,
            font=("Segoe UI", 11, "bold"),
            state="normal" if self._continue_enabled else "disabled",
        )
        self._continue_button.grid(row=0, column=1, padx=12)

        footnote = tk.Label(
            card,
            text="This MVP adds a pause before the app takes over.",
            fg="#6b7280",
            bg="#111827",
            font=("Segoe UI", 10),
        )
        footnote.pack(pady=(8, 0))

        self._refresh_countdown()
        self.after(200, self._tick)

    def _refresh_countdown(self) -> None:
        remaining_seconds = max(0, (self._remaining_ms + 999) // 1000)
        if remaining_seconds > 0:
            self._countdown_var.set(f"Continue unlocks in {remaining_seconds}s")
        else:
            self._countdown_var.set("You can continue now")

    def _tick(self) -> None:
        self.lift()
        self.attributes("-topmost", True)
        if self._continue_enabled:
            return
        self._remaining_ms = max(0, self._remaining_ms - 200)
        self._refresh_countdown()
        if self._remaining_ms <= 0:
            self._continue_enabled = True
            self._continue_button.configure(state="normal")
            return
        self.after(200, self._tick)

    def _choose(self, decision: Decision) -> None:
        self._result = decision
        self.grab_release()
        self.destroy()

    def wait_for_result(self) -> Decision:
        self.wait_window()
        return self._result or Decision.DISMISS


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

    def present(self, request: InterventionRequest) -> Decision:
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
        self.root.geometry("1180x760")
        self.root.minsize(1080, 700)

        self.status_var = tk.StringVar(value="Ready")
        self.summary_var = tk.StringVar(value="")

        self._event_queue: queue.Queue[ProcessInfo] = queue.Queue()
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
        )
        self._engine.update_rules(self.rules)

        self._build_ui()
        self._refresh_rule_table()
        self.refresh_logs()
        self.root.after(250, self._drain_process_events)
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
        notebook.add(rules_tab, text="Rules")
        notebook.add(activity_tab, text="Activity")

        rules_tab.columnconfigure(0, weight=3)
        rules_tab.columnconfigure(1, weight=2)
        rules_tab.rowconfigure(1, weight=1)

        toolbar = ttk.Frame(rules_tab)
        toolbar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        ttk.Button(toolbar, text="New Rule", command=self.clear_form).pack(side="left")
        ttk.Button(toolbar, text="Save Rule", command=self.save_rule).pack(side="left", padx=(8, 0))
        ttk.Button(toolbar, text="Delete Rule", command=self.delete_rule).pack(side="left", padx=(8, 0))
        ttk.Button(toolbar, text="Try Intervention", command=self.test_rule).pack(side="left", padx=(8, 0))
        self.monitor_button = ttk.Button(toolbar, text="Stop Monitoring", command=self.toggle_monitoring)
        self.monitor_button.pack(side="right")

        self.rule_table = ttk.Treeview(
            rules_tab,
            columns=("name", "process", "delay", "cooldown", "enabled"),
            show="headings",
            height=16,
        )
        self.rule_table.heading("name", text="Name")
        self.rule_table.heading("process", text="Process")
        self.rule_table.heading("delay", text="Delay")
        self.rule_table.heading("cooldown", text="Cooldown")
        self.rule_table.heading("enabled", text="Enabled")
        self.rule_table.column("name", width=200)
        self.rule_table.column("process", width=260)
        self.rule_table.column("delay", width=80, anchor="center")
        self.rule_table.column("cooldown", width=100, anchor="center")
        self.rule_table.column("enabled", width=80, anchor="center")
        self.rule_table.grid(row=1, column=0, sticky="nsew", padx=(0, 12))
        self.rule_table.bind("<<TreeviewSelect>>", self._load_selected_rule)

        form = ttk.LabelFrame(rules_tab, text="Rule Editor", padding=12)
        form.grid(row=1, column=1, sticky="nsew")
        form.columnconfigure(1, weight=1)

        self.name_var = tk.StringVar()
        self.process_name_var = tk.StringVar()
        self.process_path_var = tk.StringVar()
        self.prompt_title_var = tk.StringVar(value="Pause before you drift")
        self.delay_var = tk.StringVar(value="8")
        self.cooldown_var = tk.StringVar(value="45")
        self.continue_label_var = tk.StringVar(value="Continue anyway")
        self.dismiss_label_var = tk.StringVar(value="Not now")
        self.enabled_var = tk.BooleanVar(value=True)
        self.kill_on_dismiss_var = tk.BooleanVar(value=True)

        row = 0
        for label_text, widget in [
            ("Name", ttk.Entry(form, textvariable=self.name_var)),
            ("Process name", ttk.Entry(form, textvariable=self.process_name_var)),
            ("Process path", ttk.Entry(form, textvariable=self.process_path_var)),
            ("Prompt title", ttk.Entry(form, textvariable=self.prompt_title_var)),
            ("Delay seconds", ttk.Entry(form, textvariable=self.delay_var)),
            ("Cooldown seconds", ttk.Entry(form, textvariable=self.cooldown_var)),
            ("Continue label", ttk.Entry(form, textvariable=self.continue_label_var)),
            ("Dismiss label", ttk.Entry(form, textvariable=self.dismiss_label_var)),
        ]:
            ttk.Label(form, text=label_text).grid(row=row, column=0, sticky="w", pady=4)
            widget.grid(row=row, column=1, sticky="ew", pady=4)
            row += 1

        ttk.Button(form, text="Browse .exe", command=self.browse_executable).grid(
            row=2, column=2, padx=(8, 0)
        )

        ttk.Label(form, text="Prompt body").grid(row=row, column=0, sticky="nw", pady=4)
        self.prompt_body_text = tk.Text(form, height=6, width=36, wrap="word")
        self.prompt_body_text.grid(row=row, column=1, columnspan=2, sticky="ew", pady=4)
        self.prompt_body_text.insert(
            "1.0",
            "You just opened {app}. Is this worth your next few minutes?",
        )
        row += 1

        ttk.Checkbutton(form, text="Rule enabled", variable=self.enabled_var).grid(
            row=row, column=0, sticky="w", pady=6
        )
        ttk.Checkbutton(
            form,
            text="Close app when dismissed",
            variable=self.kill_on_dismiss_var,
        ).grid(row=row, column=1, sticky="w", pady=6)
        row += 1

        example = ttk.Label(
            form,
            text="Prompt body supports {app} and {path}.",
            foreground="#475569",
        )
        example.grid(row=row, column=0, columnspan=3, sticky="w", pady=(6, 0))

        activity_tab.columnconfigure(0, weight=1)
        activity_tab.rowconfigure(1, weight=1)
        activity_toolbar = ttk.Frame(activity_tab)
        activity_toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ttk.Button(activity_toolbar, text="Refresh", command=self.refresh_logs).pack(side="left")
        ttk.Label(activity_toolbar, textvariable=self.summary_var).pack(side="right")

        self.log_table = ttk.Treeview(
            activity_tab,
            columns=("time", "rule", "process", "decision", "terminated"),
            show="headings",
            height=20,
        )
        for column, title, width in [
            ("time", "Time", 170),
            ("rule", "Rule", 180),
            ("process", "Process", 180),
            ("decision", "Decision", 100),
            ("terminated", "Closed App", 100),
        ]:
            self.log_table.heading(column, text=title)
            self.log_table.column(column, width=width, anchor="center")
        self.log_table.grid(row=1, column=0, sticky="nsew")

        status_bar = ttk.Frame(self.root)
        status_bar.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 12))
        ttk.Label(status_bar, textvariable=self.status_var).pack(side="left")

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
                    f"{rule.delay_seconds}s",
                    f"{rule.cooldown_seconds}s",
                    "Yes" if rule.enabled else "No",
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
        self.status_var.set(f"Editing rule: {rule.name}")

    def clear_form(self) -> None:
        self.selected_rule_id = None
        self.name_var.set("")
        self.process_name_var.set("")
        self.process_path_var.set("")
        self.prompt_title_var.set("Pause before you drift")
        self.delay_var.set("8")
        self.cooldown_var.set("45")
        self.continue_label_var.set("Continue anyway")
        self.dismiss_label_var.set("Not now")
        self.enabled_var.set(True)
        self.kill_on_dismiss_var.set(True)
        self.prompt_body_text.delete("1.0", "end")
        self.prompt_body_text.insert(
            "1.0", "You just opened {app}. Is this worth your next few minutes?"
        )
        self.status_var.set("Creating a new rule")

    def browse_executable(self) -> None:
        selected = filedialog.askopenfilename(
            title="Select an executable",
            filetypes=[("Executable", "*.exe"), ("All files", "*.*")],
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
            raise ValueError("Delay and cooldown must be integers.") from error
        if delay_seconds < 0 or cooldown_seconds < 0:
            raise ValueError("Delay and cooldown must be zero or greater.")
        process_name = self.process_name_var.get().strip()
        process_path = self.process_path_var.get().strip()
        if not process_name and not process_path:
            raise ValueError("Process name or process path is required.")
        return Rule.create(
            id=self.selected_rule_id,
            name=self.name_var.get().strip(),
            process_name=process_name,
            process_path=process_path,
            prompt_title=self.prompt_title_var.get().strip() or "Pause",
            prompt_body=self.prompt_body_text.get("1.0", "end").strip(),
            continue_label=self.continue_label_var.get().strip() or "Continue",
            dismiss_label=self.dismiss_label_var.get().strip() or "Not now",
            delay_seconds=delay_seconds,
            cooldown_seconds=cooldown_seconds,
            enabled=self.enabled_var.get(),
            kill_on_dismiss=self.kill_on_dismiss_var.get(),
        )

    def save_rule(self) -> None:
        try:
            rule = self._rule_from_form()
        except ValueError as error:
            messagebox.showerror("Invalid rule", str(error), parent=self.root)
            return

        existing = next((index for index, item in enumerate(self.rules) if item.id == rule.id), None)
        if existing is None:
            self.rules.append(rule)
            self.status_var.set(f"Saved new rule: {rule.name}")
        else:
            self.rules[existing] = rule
            self.status_var.set(f"Updated rule: {rule.name}")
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
        self.status_var.set("Rule deleted")

    def test_rule(self) -> None:
        try:
            rule = self._rule_from_form()
        except ValueError as error:
            messagebox.showerror("Invalid rule", str(error), parent=self.root)
            return
        request = InterventionRequest(
            rule=rule,
            process=ProcessInfo(pid=0, name=rule.process_name or "demo.exe", exe_path=rule.process_path),
            triggered_at=__import__("datetime").datetime.now(),
        )
        decision = TkInterventionGate(self.root).present(request)
        self.status_var.set(f"Test intervention result: {decision.value}")

    def refresh_logs(self) -> None:
        for item in self.log_table.get_children():
            self.log_table.delete(item)
        entries = self.log_store.read_recent(limit=200)
        for index, entry in enumerate(reversed(entries)):
            self.log_table.insert(
                "",
                "end",
                iid=str(index),
                values=(
                    entry.timestamp,
                    entry.rule_name,
                    entry.process_name,
                    entry.decision,
                    "Yes" if entry.terminated else "No",
                ),
            )
        summary = self.log_store.summarize()
        self.summary_var.set(
            f"Total {summary['total']} | Continue {summary['continue']} | Dismiss {summary['dismiss']}"
        )

    def _drain_process_events(self) -> None:
        refreshed = False
        try:
            while True:
                process = self._event_queue.get_nowait()
                entries = self._engine.maybe_handle_process_start(process)
                if entries:
                    refreshed = True
                    self.diagnostics and self.diagnostics.log(
                        "ui_intervention_recorded",
                        pid=process.pid,
                        process_name=process.name,
                        decisions=[entry.decision for entry in entries],
                    )
                    self.status_var.set(
                        f"Intervention triggered for {process.display_name} ({entries[-1].decision})"
                    )
        except queue.Empty:
            pass

        if refreshed:
            self.refresh_logs()
        self.root.after(250, self._drain_process_events)

    def start_monitoring(self) -> None:
        self._monitor.start()
        self._foreground_monitor.start()
        self.monitor_button.configure(text="Stop Monitoring")
        self.status_var.set("Monitoring launches and foreground app changes")

    def stop_monitoring(self) -> None:
        self._monitor.stop()
        self._foreground_monitor.stop()
        self.monitor_button.configure(text="Start Monitoring")
        self.status_var.set("Monitoring paused")

    def toggle_monitoring(self) -> None:
        if self._monitor.running:
            self.stop_monitoring()
        else:
            self.start_monitoring()

    def _handle_close(self) -> None:
        self._monitor.stop()
        self._foreground_monitor.stop()
        self.root.destroy()
