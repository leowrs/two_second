from __future__ import annotations

import json
import threading
from collections import Counter
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from .models import (
    LogEntry,
    SESSION_OUTCOME_COMPLETED,
    SESSION_OUTCOME_DRIFTED,
    SESSION_OUTCOME_UNNECESSARY,
    SUPPORTED_SESSION_OUTCOMES,
)

UNCATEGORIZED_LABEL = "未分类"
IMPULSE_CATEGORIES = {"随便看看", "无聊/拖延"}


class ActivityLogStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.last_skipped_rows = 0
        self.last_read_error = ""
        self.last_write_error = ""
        self.write_error_count = 0
        self._lock = threading.Lock()

    def append(self, entry: LogEntry) -> None:
        with self._lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                line = json.dumps(entry.to_dict(), ensure_ascii=False) + "\n"
                with self.path.open("a", encoding="utf-8") as handle:
                    handle.write(line)
            except (OSError, TypeError, ValueError) as error:
                self.last_write_error = str(error)
                self.write_error_count += 1
                raise
            self.last_write_error = ""

    def read_recent(self, limit: int = 200) -> list[LogEntry]:
        self.last_skipped_rows = 0
        self.last_read_error = ""
        if limit <= 0:
            return []
        if not self.path.exists():
            return []
        try:
            with self._lock:
                lines = []
                with self.path.open("rb") as handle:
                    for raw_line in handle:
                        if not raw_line.strip():
                            continue
                        try:
                            line = raw_line.decode("utf-8").strip()
                        except UnicodeDecodeError:
                            self.last_skipped_rows += 1
                            continue
                        if line:
                            lines.append(line)
        except OSError as error:
            self.last_read_error = str(error)
            return []
        entries: list[LogEntry] = []
        for line in reversed(lines):
            try:
                entries.append(
                    LogEntry.from_dict(
                        json.loads(line, parse_constant=_reject_nonstandard_json_constant)
                    )
                )
            except (KeyError, TypeError, ValueError, OverflowError, json.JSONDecodeError):
                self.last_skipped_rows += 1
                continue
            if len(entries) >= limit:
                break
        return list(reversed(entries))

    def summarize(self) -> dict[str, Any]:
        entries = self.read_recent(limit=10_000)
        today = datetime.now().date()
        today_entries = [
            entry for entry in entries if _entry_counts_for_date(entry, today)
        ]
        decisions = Counter(entry.decision for entry in entries)
        today_decisions = Counter(entry.decision for entry in today_entries)
        today_review_counts = Counter(
            entry.session_outcome
            for entry in today_entries
            if entry.session_outcome in SUPPORTED_SESSION_OUTCOMES
        )
        category_counts = Counter(
            entry.intention_category or UNCATEGORIZED_LABEL for entry in entries
        )
        review_counts = Counter(
            entry.session_outcome
            for entry in entries
            if entry.session_outcome in SUPPORTED_SESSION_OUTCOMES
        )
        target_counts = Counter(
            entry.rule_name or entry.process_name for entry in entries if entry.rule_name or entry.process_name
        )
        target_effectiveness = _summarize_target_effectiveness(entries)
        high_risk_hours = _summarize_high_risk_hours(entries)
        return {
            "total": len(entries),
            "continue": decisions.get("continue", 0),
            "dismiss": decisions.get("dismiss", 0),
            "tracked_seconds": sum(entry.duration_seconds for entry in entries),
            "today_total": len(today_entries),
            "today_continue": today_decisions.get("continue", 0),
            "today_dismiss": today_decisions.get("dismiss", 0),
            "today_tracked_seconds": sum(
                _entry_tracked_seconds_for_date(entry, today) for entry in today_entries
            ),
            "today_balance_score": _calculate_balance_score(
                total=len(today_entries),
                dismiss=today_decisions.get("dismiss", 0),
                impulse=sum(
                    1 for entry in today_entries if entry.intention_category in IMPULSE_CATEGORIES
                ),
                review_completed=today_review_counts.get(SESSION_OUTCOME_COMPLETED, 0),
                review_unnecessary=today_review_counts.get(SESSION_OUTCOME_UNNECESSARY, 0),
                review_total=sum(today_review_counts.values()),
            ),
            "review_completed": review_counts.get(SESSION_OUTCOME_COMPLETED, 0),
            "review_drifted": review_counts.get(SESSION_OUTCOME_DRIFTED, 0),
            "review_unnecessary": review_counts.get(SESSION_OUTCOME_UNNECESSARY, 0),
            "today_impulse_opens": sum(
                1 for entry in today_entries if entry.intention_category in IMPULSE_CATEGORIES
            ),
            "top_categories": [
                {"category": category, "count": count}
                for category, count in category_counts.most_common(3)
            ],
            "top_targets": [
                {"target": target, "count": count}
                for target, count in target_counts.most_common(3)
            ],
            "target_effectiveness": target_effectiveness,
            "high_risk_hours": high_risk_hours,
            "impulse_opens": sum(
                1 for entry in entries if entry.intention_category in IMPULSE_CATEGORIES
            ),
            "skipped_rows": self.last_skipped_rows,
            "read_error": self.last_read_error,
            "write_error": self.last_write_error,
            "write_error_count": self.write_error_count,
        }


def _reject_nonstandard_json_constant(value: str) -> None:
    raise ValueError(f"unsupported JSON constant: {value}")


def _entry_counts_for_date(entry: LogEntry, target_date: date) -> bool:
    if _entry_tracked_seconds_for_date(entry, target_date) > 0:
        return True
    return _local_date_from_text(entry.timestamp) == target_date


def _entry_tracked_seconds_for_date(entry: LogEntry, target_date: date) -> int:
    if entry.duration_seconds <= 0:
        return 0
    started_at = _parse_local_datetime(entry.usage_started_at)
    ended_at = _parse_local_datetime(entry.usage_ended_at)
    if started_at is not None and ended_at is not None and ended_at > started_at:
        day_start = datetime.combine(target_date, time.min)
        day_end = day_start + timedelta(days=1)
        overlap_start = max(started_at, day_start)
        overlap_end = min(ended_at, day_end)
        if overlap_end > overlap_start:
            return int((overlap_end - overlap_start).total_seconds())
        return 0
    return entry.duration_seconds if _local_date_from_text(entry.timestamp) == target_date else 0


def _summarize_target_effectiveness(entries: list[LogEntry]) -> list[dict[str, Any]]:
    metrics: dict[str, dict[str, int]] = {}
    for entry in entries:
        target = (entry.rule_name or entry.process_name).strip()
        if not target:
            continue
        target_metrics = metrics.setdefault(
            target,
            {"total": 0, "continue": 0, "dismiss": 0, "tracked_seconds": 0},
        )
        target_metrics["total"] += 1
        if entry.decision == "continue":
            target_metrics["continue"] += 1
            target_metrics["tracked_seconds"] += entry.duration_seconds
        elif entry.decision == "dismiss":
            target_metrics["dismiss"] += 1

    ranked = sorted(
        metrics.items(),
        key=lambda item: (-item[1]["total"], item[0]),
    )[:3]
    return [
        {
            "target": target,
            "total": values["total"],
            "continue": values["continue"],
            "dismiss": values["dismiss"],
            "continue_rate": int(round((values["continue"] / values["total"]) * 100)),
            "dismiss_rate": int(round((values["dismiss"] / values["total"]) * 100)),
            "average_duration_seconds": (
                int(round(values["tracked_seconds"] / values["continue"]))
                if values["continue"] > 0
                else 0
            ),
        }
        for target, values in ranked
    ]


def _summarize_high_risk_hours(entries: list[LogEntry]) -> list[dict[str, Any]]:
    metrics: dict[int, dict[str, int]] = {}
    for entry in entries:
        hour = _local_hour_from_text(entry.timestamp)
        if hour is None:
            continue
        hour_metrics = metrics.setdefault(
            hour,
            {"total": 0, "continue": 0, "impulse": 0, "tracked_seconds": 0},
        )
        hour_metrics["total"] += 1
        if entry.decision == "continue":
            hour_metrics["continue"] += 1
            hour_metrics["tracked_seconds"] += entry.duration_seconds
        if entry.intention_category in IMPULSE_CATEGORIES:
            hour_metrics["impulse"] += 1

    ranked = sorted(
        (
            item
            for item in metrics.items()
            if item[1]["impulse"] > 0
        ),
        key=lambda item: (
            -_rounded_percentage(item[1]["impulse"], item[1]["total"]),
            -_rounded_percentage(item[1]["continue"], item[1]["total"]),
            -item[1]["total"],
            item[0],
        ),
    )[:3]
    return [
        {
            "label": f"{hour:02d}:00-{hour:02d}:59",
            "total": values["total"],
            "continue_rate": _rounded_percentage(values["continue"], values["total"]),
            "impulse_rate": _rounded_percentage(values["impulse"], values["total"]),
            "tracked_seconds": values["tracked_seconds"],
        }
        for hour, values in ranked
    ]


def _rounded_percentage(count: int, total: int) -> int:
    if total <= 0:
        return 0
    return (count * 100 + total // 2) // total


def _calculate_balance_score(
    total: int,
    dismiss: int,
    impulse: int,
    review_completed: int,
    review_unnecessary: int,
    review_total: int,
) -> int:
    if total <= 0:
        return 0
    dismiss_pct = _rounded_percentage(dismiss, total)
    focus_pct = 100 - _rounded_percentage(impulse, total)
    review_focus_pct = (
        _rounded_percentage(review_completed + review_unnecessary, review_total)
        if review_total > 0
        else 50
    )
    score = ((dismiss_pct * 35) + (focus_pct * 25) + (review_focus_pct * 25)) // 100
    score += min(total, 5) * 3
    return max(0, min(100, score))


def _local_date_from_text(value: str) -> date | None:
    parsed = _parse_local_datetime(value)
    return parsed.date() if parsed is not None else None


def _local_hour_from_text(value: str) -> int | None:
    parsed = _parse_local_datetime(value)
    return parsed.hour if parsed is not None else None


def _parse_local_datetime(value: str) -> datetime | None:
    timestamp = value.strip()
    if not timestamp:
        return None
    try:
        parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone().replace(tzinfo=None)
    return parsed
