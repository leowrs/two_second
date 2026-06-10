from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Protocol

from .activity_log import ActivityLogStore
from .config import write_json_atomically
from .diagnostics import DiagnosticsLogger
from .models import (
    ActiveUsageSession,
    Decision,
    InterventionRequest,
    InterventionResponse,
    LogEntry,
    MonitorEvent,
    MonitorEventKind,
    ProcessInfo,
    Rule,
    SUPPORTED_SESSION_OUTCOMES,
    _strict_int,
)


class InterventionGate(Protocol):
    def present(self, request: InterventionRequest) -> InterventionResponse: ...
    def review_session(self, entry: LogEntry) -> str: ...


class ProcessController(Protocol):
    def terminate(self, process: ProcessInfo) -> bool: ...


@dataclass(frozen=True, slots=True)
class TriggerCountUpdate:
    trigger_date: date
    counts: dict[str, int]
    trigger_count_today: int


@dataclass(frozen=True, slots=True)
class PersistedTriggerCounts:
    counts: dict[str, int]
    needs_rebuild: bool = False


class InterventionEngine:
    def __init__(
        self,
        gate: InterventionGate,
        log_store: ActivityLogStore,
        process_controller: ProcessController,
        diagnostics: DiagnosticsLogger | None = None,
        ignored_process_ids: set[int] | None = None,
    ) -> None:
        self._gate = gate
        self._log_store = log_store
        self._process_controller = process_controller
        self._diagnostics = diagnostics
        self._ignored_process_ids = ignored_process_ids or set()
        self._rules: list[Rule] = []
        self._last_triggered: dict[str, datetime] = {}
        self._trigger_state_path = self._log_store.path.with_name("trigger_state.json")
        self._daily_trigger_date = datetime.now().date()
        self._daily_trigger_counts: dict[str, int] = {}
        self._active_session: ActiveUsageSession | None = None
        self._pending_session_entry: LogEntry | None = None
        self._restore_daily_trigger_counts(self._daily_trigger_date)

    @property
    def active_session(self) -> ActiveUsageSession | None:
        return self._active_session

    def update_rules(self, rules: list[Rule]) -> None:
        self._rules = list(rules)

    def handle_event(self, event: MonitorEvent) -> list[LogEntry]:
        entries: list[LogEntry] = []
        now = event.occurred_at
        self._diagnostics and self._diagnostics.log(
            "process_event",
            kind=event.kind.value,
            pid=event.process.pid,
            process_name=event.process.name,
            process_path=event.process.exe_path,
        )

        if event.kind == MonitorEventKind.FOREGROUND:
            if self._pending_session_entry is not None:
                session_entry = self._pending_session_entry
                try:
                    self._log_store.append(session_entry)
                except Exception:
                    raise
                self._active_session = None
                self._pending_session_entry = None
                entries.append(session_entry)
            if event.process.pid in self._ignored_process_ids:
                return entries
            if self._active_session is not None and event.process.pid == self._active_session.process.pid:
                return entries
            session_entry = self._end_active_session_if_needed(event.process, now)
            if session_entry is not None:
                session_entry = self._apply_session_review(session_entry)
                try:
                    self._log_store.append(session_entry)
                except Exception:
                    self._pending_session_entry = session_entry
                    if self._active_session is not None:
                        self._active_session = replace(
                            self._active_session,
                            next_reintervention_at=_next_reintervention_at(
                                self._active_session.rule,
                                now,
                            ),
                        )
                    raise
                self._active_session = None
                self._pending_session_entry = None
                entries.append(session_entry)

            matched_rule = self._find_matching_rule(event.process, now)
            if matched_rule is None:
                return entries

            self._diagnostics and self._diagnostics.log(
                "rule_matched",
                rule_id=matched_rule.id,
                rule_name=matched_rule.name,
                pid=event.process.pid,
                process_name=event.process.name,
            )
            if not self._can_trigger(matched_rule, now):
                self._diagnostics and self._diagnostics.log(
                    "rule_cooldown_blocked",
                    rule_id=matched_rule.id,
                    rule_name=matched_rule.name,
                    pid=event.process.pid,
                )
                return entries

            trigger_update = self._prepare_next_trigger_count(matched_rule.id, now)
            trigger_count_today = trigger_update.trigger_count_today
            request = InterventionRequest(
                rule=matched_rule,
                process=event.process,
                triggered_at=now,
                effective_delay_seconds=_progressive_delay_seconds(
                    matched_rule.delay_seconds,
                    trigger_count_today,
                ),
                trigger_count_today=trigger_count_today,
            )
            if matched_rule.is_daily_limit_exceeded(trigger_count_today):
                self._diagnostics and self._diagnostics.log(
                    "rule_daily_limit_blocked",
                    rule_id=matched_rule.id,
                    rule_name=matched_rule.name,
                    pid=event.process.pid,
                    trigger_count_today=trigger_count_today,
                    daily_limit=matched_rule.daily_limit,
                )
                response_entries = self._apply_response(
                    request,
                    InterventionResponse(
                        decision=Decision.DISMISS,
                        intention="已达到每日上限",
                        intention_category="无聊/拖延",
                    ),
                    now,
                )
                self._commit_completed_trigger(trigger_update, matched_rule.id, now)
                return entries + response_entries
            self._diagnostics and self._diagnostics.log(
                "presenting_intervention",
                rule_id=matched_rule.id,
                rule_name=matched_rule.name,
                pid=event.process.pid,
                effective_delay_seconds=request.effective_delay_seconds,
                trigger_count_today=trigger_count_today,
            )
            response = self._gate.present(request)
            responded_at = datetime.now()
            response_entries = self._apply_committed_response(
                trigger_update,
                request,
                response,
                responded_at,
            )
            if response.decision == Decision.CONTINUE:
                self._last_triggered[matched_rule.id] = now
            return entries + response_entries

        return entries

    def check_active_session(self, now: datetime | None = None) -> list[LogEntry]:
        if self._pending_session_entry is not None:
            return []
        session = self._active_session
        if session is None:
            return []
        checked_at = now or datetime.now()
        next_at = session.next_reintervention_at
        if next_at is None or checked_at < next_at:
            return []

        trigger_update = self._prepare_next_trigger_count(session.rule.id, checked_at)
        trigger_count_today = trigger_update.trigger_count_today
        request = InterventionRequest(
            rule=session.rule,
            process=session.process,
            triggered_at=checked_at,
            effective_delay_seconds=_progressive_delay_seconds(
                session.rule.delay_seconds,
                trigger_count_today,
            ),
            trigger_count_today=trigger_count_today,
        )
        self._diagnostics and self._diagnostics.log(
            "presenting_reintervention",
            rule_id=session.rule.id,
            rule_name=session.rule.name,
            pid=session.process.pid,
            effective_delay_seconds=request.effective_delay_seconds,
            trigger_count_today=trigger_count_today,
        )
        response = self._gate.present(request)
        responded_at = datetime.now()
        entries = self._apply_committed_reintervention_response(
            trigger_update,
            request,
            response,
            responded_at,
        )
        if response.decision == Decision.CONTINUE:
            self._last_triggered[session.rule.id] = checked_at
        return entries

    def finalize_active_session(
        self,
        now: datetime | None = None,
        *,
        review: bool = False,
    ) -> list[LogEntry]:
        finalized_at = now or datetime.now()
        has_pending_entry = self._pending_session_entry is not None
        session_entry = self._pending_session_entry or self._finish_active_session(finalized_at)
        if session_entry is None:
            return []
        if review and not has_pending_entry:
            session_entry = self._apply_session_review(session_entry)
        try:
            self._log_store.append(session_entry)
        except Exception:
            self._pending_session_entry = session_entry
            if self._active_session is not None:
                self._active_session = replace(
                    self._active_session,
                    next_reintervention_at=_next_reintervention_at(
                        self._active_session.rule,
                        finalized_at,
                    ),
                )
            raise
        self._active_session = None
        self._pending_session_entry = None
        return [session_entry]

    def _find_matching_rule(self, process: ProcessInfo, now: datetime) -> Rule | None:
        for rule in self._rules:
            if (
                rule.matches(process.name, process.exe_path)
                and rule.is_active_at(now)
                and not rule.has_active_temporary_exception(now)
            ):
                return rule
        return None

    def _apply_response(
        self,
        request: InterventionRequest,
        response: InterventionResponse,
        responded_at: datetime,
    ) -> list[LogEntry]:
        if response.decision == Decision.CONTINUE:
            session_start = responded_at if responded_at >= request.triggered_at else request.triggered_at
            self._active_session = ActiveUsageSession(
                rule=request.rule,
                process=request.process,
                triggered_at=request.triggered_at,
                started_at=session_start,
                intention=response.intention,
                intention_category=response.intention_category,
                next_reintervention_at=_next_reintervention_at(request.rule, session_start),
            )
            self._diagnostics and self._diagnostics.log(
                "usage_session_started",
                rule_id=request.rule.id,
                rule_name=request.rule.name,
                pid=request.process.pid,
                intention=response.intention,
                started_at=session_start.isoformat(timespec="seconds"),
            )
            return []

        terminated = False
        if response.decision == Decision.DISMISS and request.rule.kill_on_dismiss:
            try:
                terminated = self._process_controller.terminate(request.process)
            except Exception as error:
                self._diagnostics and self._diagnostics.log(
                    "process_terminate_failed",
                    rule_id=request.rule.id,
                    rule_name=request.rule.name,
                    pid=request.process.pid,
                    process_name=request.process.name,
                    reason=str(error),
                )
                terminated = False
        entry = LogEntry(
            timestamp=request.triggered_at.isoformat(timespec="seconds"),
            rule_id=request.rule.id,
            rule_name=request.rule.name,
            process_name=request.process.name,
            process_path=request.process.exe_path,
            pid=request.process.pid,
            decision=response.decision.value,
            terminated=terminated,
            intention=response.intention,
            intention_category=response.intention_category,
        )
        self._diagnostics and self._diagnostics.log(
            "intervention_completed",
            rule_id=request.rule.id,
            rule_name=request.rule.name,
            pid=request.process.pid,
            decision=response.decision.value,
            terminated=terminated,
            intention=response.intention,
        )
        self._log_store.append(entry)
        return [entry]

    def _apply_committed_response(
        self,
        trigger_update: TriggerCountUpdate,
        request: InterventionRequest,
        response: InterventionResponse,
        responded_at: datetime,
    ) -> list[LogEntry]:
        if response.decision == Decision.CONTINUE:
            entries = self._apply_response(request, response, responded_at)
            self._last_triggered[request.rule.id] = request.triggered_at
            self._daily_trigger_date = trigger_update.trigger_date
            self._daily_trigger_counts = dict(trigger_update.counts)
            self._persist_daily_trigger_counts(trigger_update.trigger_date, trigger_update.counts)
            return entries
        try:
            entries = self._apply_response(request, response, responded_at)
        except Exception:
            self._commit_completed_trigger(trigger_update, request.rule.id, request.triggered_at)
            raise
        self._commit_completed_trigger(trigger_update, request.rule.id, request.triggered_at)
        return entries

    def _apply_reintervention_response(
        self,
        request: InterventionRequest,
        response: InterventionResponse,
        responded_at: datetime,
    ) -> list[LogEntry]:
        if response.decision == Decision.CONTINUE:
            if self._active_session is not None:
                self._active_session = replace(
                    self._active_session,
                    intention=response.intention,
                    intention_category=response.intention_category,
                    next_reintervention_at=_next_reintervention_at(request.rule, responded_at),
                )
            self._diagnostics and self._diagnostics.log(
                "usage_session_reintervention_continued",
                rule_id=request.rule.id,
                rule_name=request.rule.name,
                pid=request.process.pid,
                intention=response.intention,
            )
            return []

        entries: list[LogEntry] = []
        session_entry = self._finish_active_session(responded_at)
        if session_entry is not None:
            session_entry = self._apply_session_review(session_entry)
            try:
                self._log_store.append(session_entry)
            except Exception:
                self._pending_session_entry = session_entry
                if self._active_session is not None:
                    self._active_session = replace(
                        self._active_session,
                        next_reintervention_at=_next_reintervention_at(request.rule, responded_at),
                    )
                raise
            self._active_session = None
            self._pending_session_entry = None
            entries.append(session_entry)
        return entries + self._apply_response(request, response, responded_at)

    def _apply_committed_reintervention_response(
        self,
        trigger_update: TriggerCountUpdate,
        request: InterventionRequest,
        response: InterventionResponse,
        responded_at: datetime,
    ) -> list[LogEntry]:
        if response.decision == Decision.CONTINUE:
            entries = self._apply_reintervention_response(request, response, responded_at)
            self._last_triggered[request.rule.id] = request.triggered_at
            self._daily_trigger_date = trigger_update.trigger_date
            self._daily_trigger_counts = dict(trigger_update.counts)
            self._persist_daily_trigger_counts(trigger_update.trigger_date, trigger_update.counts)
            return entries
        try:
            entries = self._apply_reintervention_response(request, response, responded_at)
        except Exception:
            self._commit_completed_trigger(trigger_update, request.rule.id, request.triggered_at)
            raise
        self._commit_completed_trigger(trigger_update, request.rule.id, request.triggered_at)
        return entries

    def _end_active_session_if_needed(self, current_process: ProcessInfo, now) -> LogEntry | None:
        if self._active_session is None:
            return None
        if current_process.pid == self._active_session.process.pid:
            return None

        return self._finish_active_session(now)

    def _finish_active_session(self, now: datetime) -> LogEntry | None:
        if self._active_session is None:
            return None
        session = self._active_session
        elapsed_seconds = max(0.0, (now - session.started_at).total_seconds())
        duration_seconds = int(round(elapsed_seconds))
        if elapsed_seconds > 0 and duration_seconds == 0:
            duration_seconds = 1
        entry = LogEntry(
            timestamp=session.triggered_at.isoformat(timespec="seconds"),
            rule_id=session.rule.id,
            rule_name=session.rule.name,
            process_name=session.process.name,
            process_path=session.process.exe_path,
            pid=session.process.pid,
            decision=Decision.CONTINUE.value,
            terminated=False,
            intention=session.intention,
            intention_category=session.intention_category,
            usage_started_at=session.started_at.isoformat(timespec="seconds"),
            usage_ended_at=now.isoformat(timespec="seconds"),
            duration_seconds=duration_seconds,
        )
        self._diagnostics and self._diagnostics.log(
            "usage_session_completed",
            rule_id=session.rule.id,
            rule_name=session.rule.name,
            pid=session.process.pid,
            intention=session.intention,
            duration_seconds=duration_seconds,
            ended_at=now.isoformat(timespec="seconds"),
        )
        return entry

    def _apply_session_review(self, entry: LogEntry) -> LogEntry:
        outcome = self._gate.review_session(entry).strip()
        if outcome not in SUPPORTED_SESSION_OUTCOMES:
            return entry
        reviewed_entry = replace(entry, session_outcome=outcome)
        self._diagnostics and self._diagnostics.log(
            "usage_session_reviewed",
            rule_id=entry.rule_id,
            rule_name=entry.rule_name,
            pid=entry.pid,
            session_outcome=outcome,
        )
        return reviewed_entry

    def _can_trigger(self, rule: Rule, now) -> bool:
        last = self._last_triggered.get(rule.id)
        if last is None:
            return True
        return now >= last + timedelta(seconds=rule.cooldown_seconds)

    def _prepare_next_trigger_count(self, rule_id: str, now: datetime) -> TriggerCountUpdate:
        if self._daily_trigger_date != now.date():
            self._restore_daily_trigger_counts(now.date())
        next_count = self._daily_trigger_counts.get(rule_id, 0) + 1
        next_counts = {**self._daily_trigger_counts, rule_id: next_count}
        self._persist_daily_trigger_counts(
            self._daily_trigger_date,
            self._daily_trigger_counts,
            pending_counts=next_counts,
        )
        return TriggerCountUpdate(
            trigger_date=self._daily_trigger_date,
            counts=next_counts,
            trigger_count_today=next_count,
        )

    def _commit_trigger_count_update(
        self,
        update: TriggerCountUpdate,
    ) -> None:
        self._persist_daily_trigger_counts(update.trigger_date, update.counts)
        self._daily_trigger_date = update.trigger_date
        self._daily_trigger_counts = dict(update.counts)

    def _commit_completed_trigger(
        self,
        update: TriggerCountUpdate,
        rule_id: str,
        triggered_at: datetime,
    ) -> None:
        self._last_triggered[rule_id] = triggered_at
        self._daily_trigger_date = update.trigger_date
        self._daily_trigger_counts = dict(update.counts)
        self._persist_daily_trigger_counts(update.trigger_date, update.counts)

    def _restore_daily_trigger_counts(self, target_date: date) -> None:
        persisted = self._load_persisted_daily_trigger_counts(target_date)
        if persisted is not None and not persisted.needs_rebuild:
            self._daily_trigger_date = target_date
            self._daily_trigger_counts = persisted.counts
            return
        restored_counts: dict[str, int] = dict(persisted.counts) if persisted is not None else {}
        log_counts: dict[str, int] = {}
        entries = self._log_store.read_recent(limit=10_000)
        if self._log_store.last_read_error:
            self._daily_trigger_date = target_date
            self._daily_trigger_counts = restored_counts
            return
        for entry in entries:
            if _entry_local_date(entry.timestamp) != target_date:
                continue
            log_counts[entry.rule_id] = log_counts.get(entry.rule_id, 0) + 1
        for rule_id, count in log_counts.items():
            restored_counts[rule_id] = max(restored_counts.get(rule_id, 0), count)
        self._persist_daily_trigger_counts(target_date, restored_counts)
        self._daily_trigger_date = target_date
        self._daily_trigger_counts = restored_counts

    def _load_persisted_daily_trigger_counts(self, target_date: date) -> PersistedTriggerCounts | None:
        if not self._trigger_state_path.exists():
            return None
        try:
            payload = json.loads(self._trigger_state_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return None
        if str(payload.get("date", "")).strip() != target_date.isoformat():
            return None
        raw_counts = payload.get("counts")
        if not isinstance(raw_counts, dict):
            return None
        counts: dict[str, int] = {}
        for rule_id, count in raw_counts.items():
            try:
                parsed_count = _strict_int(count)
            except (TypeError, ValueError, OverflowError):
                continue
            if parsed_count < 0:
                continue
            counts[str(rule_id)] = parsed_count
        return PersistedTriggerCounts(
            counts=counts,
            needs_rebuild="pending_counts" in payload,
        )

    def _persist_daily_trigger_counts(
        self,
        trigger_date: date,
        counts: dict[str, int],
        *,
        pending_counts: dict[str, int] | None = None,
    ) -> None:
        payload = {
            "date": trigger_date.isoformat(),
            "counts": counts,
        }
        if pending_counts is not None:
            payload["pending_counts"] = pending_counts
        write_json_atomically(self._trigger_state_path, payload)


def _progressive_delay_seconds(base_delay_seconds: int, trigger_count_today: int) -> int:
    safe_base_delay = max(0, base_delay_seconds)
    if trigger_count_today <= 1:
        return safe_base_delay
    extra_seconds = min(12, max(0, trigger_count_today - 1) * 4)
    return safe_base_delay + extra_seconds


def _next_reintervention_at(rule: Rule, started_at: datetime) -> datetime | None:
    if rule.reintervention_seconds <= 0:
        return None
    return started_at + timedelta(seconds=rule.reintervention_seconds)


def _entry_local_date(timestamp: str) -> date | None:
    value = timestamp.strip()
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone().replace(tzinfo=None)
    return parsed.date()
