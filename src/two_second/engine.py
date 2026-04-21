from __future__ import annotations

from datetime import datetime, timedelta
from typing import Protocol

from .activity_log import ActivityLogStore
from .diagnostics import DiagnosticsLogger
from .models import Decision, InterventionRequest, LogEntry, ProcessInfo, Rule


class InterventionGate(Protocol):
    def present(self, request: InterventionRequest) -> Decision: ...


class ProcessController(Protocol):
    def terminate(self, process: ProcessInfo) -> bool: ...


class InterventionEngine:
    def __init__(
        self,
        gate: InterventionGate,
        log_store: ActivityLogStore,
        process_controller: ProcessController,
        diagnostics: DiagnosticsLogger | None = None,
    ) -> None:
        self._gate = gate
        self._log_store = log_store
        self._process_controller = process_controller
        self._diagnostics = diagnostics
        self._rules: list[Rule] = []
        self._last_triggered: dict[str, datetime] = {}

    def update_rules(self, rules: list[Rule]) -> None:
        self._rules = list(rules)

    def maybe_handle_process_start(self, process: ProcessInfo) -> list[LogEntry]:
        now = datetime.now()
        entries: list[LogEntry] = []
        self._diagnostics and self._diagnostics.log(
            "process_event",
            pid=process.pid,
            process_name=process.name,
            process_path=process.exe_path,
        )
        for rule in self._rules:
            if not rule.matches(process.name, process.exe_path):
                continue
            self._diagnostics and self._diagnostics.log(
                "rule_matched",
                rule_id=rule.id,
                rule_name=rule.name,
                pid=process.pid,
                process_name=process.name,
            )
            if not self._can_trigger(rule, now):
                self._diagnostics and self._diagnostics.log(
                    "rule_cooldown_blocked",
                    rule_id=rule.id,
                    rule_name=rule.name,
                    pid=process.pid,
                )
                continue
            self._last_triggered[rule.id] = now
            request = InterventionRequest(rule=rule, process=process, triggered_at=now)
            self._diagnostics and self._diagnostics.log(
                "presenting_intervention",
                rule_id=rule.id,
                rule_name=rule.name,
                pid=process.pid,
            )
            decision = self._gate.present(request)
            terminated = False
            if decision == Decision.DISMISS and rule.kill_on_dismiss:
                terminated = self._process_controller.terminate(process)
            entry = LogEntry(
                timestamp=now.isoformat(timespec="seconds"),
                rule_id=rule.id,
                rule_name=rule.name,
                process_name=process.name,
                process_path=process.exe_path,
                pid=process.pid,
                decision=decision.value,
                terminated=terminated,
            )
            self._log_store.append(entry)
            self._diagnostics and self._diagnostics.log(
                "intervention_completed",
                rule_id=rule.id,
                rule_name=rule.name,
                pid=process.pid,
                decision=decision.value,
                terminated=terminated,
            )
            entries.append(entry)
        return entries

    def _can_trigger(self, rule: Rule, now: datetime) -> bool:
        last = self._last_triggered.get(rule.id)
        if last is None:
            return True
        return now >= last + timedelta(seconds=rule.cooldown_seconds)
