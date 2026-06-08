from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, time
from enum import Enum
from numbers import Integral
from pathlib import Path
from typing import Any
from uuid import uuid4


DEFAULT_PROMPT_TITLE = "先停两秒"
DEFAULT_PROMPT_BODY = "你刚打开了 {app}。现在具体要做什么？"
DEFAULT_CONTINUE_LABEL = "继续使用"
DEFAULT_DISMISS_LABEL = "先不用"
DEFAULT_DELAY_SECONDS = 8
DEFAULT_COOLDOWN_SECONDS = 45
DEFAULT_REINTERVENTION_SECONDS = 180
SUPPORTED_INTENTION_CATEGORIES = (
    "回复消息",
    "处理工作",
    "查资料",
    "看通知",
    "随便看看",
    "无聊/拖延",
)
SESSION_OUTCOME_COMPLETED = "完成了"
SESSION_OUTCOME_DRIFTED = "跑偏了"
SESSION_OUTCOME_UNNECESSARY = "没必要打开"
SUPPORTED_SESSION_OUTCOMES = (
    SESSION_OUTCOME_COMPLETED,
    SESSION_OUTCOME_DRIFTED,
    SESSION_OUTCOME_UNNECESSARY,
)


class Decision(str, Enum):
    CONTINUE = "continue"
    DISMISS = "dismiss"


class MonitorEventKind(str, Enum):
    NEW_PROCESS = "new_process"
    FOREGROUND = "foreground"


@dataclass(slots=True)
class Rule:
    id: str
    name: str
    process_name: str
    process_path: str = ""
    prompt_title: str = DEFAULT_PROMPT_TITLE
    prompt_body: str = DEFAULT_PROMPT_BODY
    continue_label: str = DEFAULT_CONTINUE_LABEL
    dismiss_label: str = DEFAULT_DISMISS_LABEL
    delay_seconds: int = DEFAULT_DELAY_SECONDS
    cooldown_seconds: int = DEFAULT_COOLDOWN_SECONDS
    reintervention_seconds: int = DEFAULT_REINTERVENTION_SECONDS
    daily_limit: int = 0
    snooze_minutes: int = 15
    active_start_time: str = ""
    active_end_time: str = ""
    temporary_exception_until: str = ""
    kill_on_dismiss: bool = True
    enabled: bool = True

    @classmethod
    def create(cls, **kwargs: Any) -> "Rule":
        raw_rule_id = kwargs.get("id")
        rule_id = str(uuid4()) if raw_rule_id is None else str(raw_rule_id).strip()
        if not rule_id:
            raise ValueError("rule id must be non-blank")
        process_path = str(kwargs.get("process_path", "")).strip()
        process_name = str(kwargs.get("process_name", "")).strip()
        if not process_name and process_path:
            process_name = Path(process_path).name
        active_start_time = str(kwargs.get("active_start_time", "")).strip()
        active_end_time = str(kwargs.get("active_end_time", "")).strip()
        _validate_active_window(active_start_time, active_end_time)
        return cls(
            id=rule_id,
            name=str(kwargs.get("name", "")).strip() or process_name or "新规则",
            process_name=process_name,
            process_path=process_path,
            prompt_title=str(kwargs.get("prompt_title", DEFAULT_PROMPT_TITLE)),
            prompt_body=str(kwargs.get("prompt_body", DEFAULT_PROMPT_BODY)),
            continue_label=str(kwargs.get("continue_label", DEFAULT_CONTINUE_LABEL)),
            dismiss_label=str(kwargs.get("dismiss_label", DEFAULT_DISMISS_LABEL)),
            delay_seconds=_non_negative_int(kwargs.get("delay_seconds", DEFAULT_DELAY_SECONDS)),
            cooldown_seconds=_non_negative_int(kwargs.get("cooldown_seconds", DEFAULT_COOLDOWN_SECONDS)),
            reintervention_seconds=_non_negative_int(
                kwargs.get("reintervention_seconds", DEFAULT_REINTERVENTION_SECONDS)
            ),
            daily_limit=_non_negative_int(kwargs.get("daily_limit", 0)),
            snooze_minutes=_positive_int(kwargs.get("snooze_minutes", 15)),
            active_start_time=active_start_time,
            active_end_time=active_end_time,
            temporary_exception_until=str(kwargs.get("temporary_exception_until", "")).strip(),
            kill_on_dismiss=_strict_bool(kwargs.get("kill_on_dismiss", True)),
            enabled=_strict_bool(kwargs.get("enabled", True)),
        )

    def matches(self, process_name: str, process_path: str) -> bool:
        if not self.enabled:
            return False
        candidate_name = (process_name or "").strip().lower()
        candidate_path = _normalize_path(process_path)
        configured_name = (
            self.process_name.strip().lower()
            if self.process_name.strip()
            else Path(self.process_path).name.strip().lower()
        )
        if self.process_path:
            configured_path = _normalize_path(self.process_path)
            if candidate_path and configured_path and candidate_path == configured_path:
                return True
        return bool(configured_name) and candidate_name == configured_name

    def has_active_temporary_exception(self, now: datetime) -> bool:
        until = _parse_rule_datetime(self.temporary_exception_until)
        return until is not None and until > now

    def is_active_at(self, now: datetime) -> bool:
        return _is_within_active_window(self.active_start_time, self.active_end_time, now.time())

    def is_daily_limit_exceeded(self, trigger_count_today: int) -> bool:
        return self.daily_limit > 0 and trigger_count_today > self.daily_limit

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Rule":
        rule = cls.create(**data)
        if not rule.process_name.strip() and not rule.process_path.strip():
            raise ValueError("rule requires process name or path")
        if rule.temporary_exception_until and _parse_rule_datetime(rule.temporary_exception_until) is None:
            raise ValueError("temporary_exception_until must be a datetime")
        return rule


@dataclass(slots=True)
class ProcessInfo:
    pid: int
    name: str
    exe_path: str = ""

    @property
    def display_name(self) -> str:
        return self.name or Path(self.exe_path).name or f"pid {self.pid}"


def _normalize_path(value: str) -> str:
    normalized = str(value or "").strip().replace("/", "\\").lower()
    if normalized.startswith("\\\\?\\unc\\"):
        return "\\\\" + normalized[len("\\\\?\\unc\\") :]
    if normalized.startswith("\\\\?\\"):
        return normalized[len("\\\\?\\") :]
    return normalized


def _parse_rule_datetime(value: str) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone().replace(tzinfo=None)
    return parsed


def _parse_rule_time(value: str) -> time | None:
    text = str(value or "").strip()
    if not text:
        return None
    parts = text.split(":")
    if len(parts) != 2 or len(parts[0]) != 2 or len(parts[1]) != 2:
        return None
    if not parts[0].isdigit() or not parts[1].isdigit():
        return None
    try:
        parsed = time.fromisoformat(text)
    except ValueError:
        return None
    return parsed.replace(second=0, microsecond=0)


def _validate_active_window(start_text: str, end_text: str) -> None:
    if bool(start_text) != bool(end_text):
        raise ValueError("active window requires both start and end times")
    if start_text and (_parse_rule_time(start_text) is None or _parse_rule_time(end_text) is None):
        raise ValueError("active window times must use HH:MM")


def _is_within_active_window(start_text: str, end_text: str, current: time) -> bool:
    start = _parse_rule_time(start_text)
    end = _parse_rule_time(end_text)
    if start is None or end is None:
        return True
    current_minute = current.replace(second=0, microsecond=0)
    if start == end:
        return True
    if start < end:
        return start <= current_minute < end
    return current_minute >= start or current_minute < end


def _strict_int(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError("boolean is not an integer value")
    if isinstance(value, Integral):
        return int(value)
    if isinstance(value, str):
        return int(value)
    raise ValueError("value is not an integer")


def _non_negative_int(value: Any) -> int:
    parsed = _strict_int(value)
    if parsed < 0:
        raise ValueError("value must be non-negative")
    return parsed


def _positive_int(value: Any) -> int:
    parsed = _strict_int(value)
    if parsed <= 0:
        raise ValueError("value must be positive")
    return parsed


def _strict_bool(value: Any) -> bool:
    if not isinstance(value, bool):
        raise ValueError("value is not a boolean")
    return value


@dataclass(slots=True)
class InterventionRequest:
    rule: Rule
    process: ProcessInfo
    triggered_at: datetime
    effective_delay_seconds: int = 0
    trigger_count_today: int = 1


@dataclass(slots=True)
class InterventionResponse:
    decision: Decision
    intention: str = ""
    intention_category: str = ""


@dataclass(slots=True)
class MonitorEvent:
    kind: MonitorEventKind
    process: ProcessInfo
    occurred_at: datetime = field(default_factory=datetime.now)


@dataclass(slots=True)
class ActiveUsageSession:
    rule: Rule
    process: ProcessInfo
    triggered_at: datetime
    started_at: datetime
    intention: str = ""
    intention_category: str = ""
    next_reintervention_at: datetime | None = None


@dataclass(slots=True)
class LogEntry:
    timestamp: str
    rule_id: str
    rule_name: str
    process_name: str
    process_path: str
    pid: int
    decision: str
    terminated: bool
    intention: str = ""
    intention_category: str = ""
    session_outcome: str = ""
    usage_started_at: str = ""
    usage_ended_at: str = ""
    duration_seconds: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LogEntry":
        timestamp = str(data["timestamp"]).strip()
        _parse_required_datetime(timestamp, "timestamp")
        rule_id = str(data["rule_id"]).strip()
        if not rule_id:
            raise ValueError("rule_id must not be blank")
        duration_seconds = _strict_int(data.get("duration_seconds", 0))
        if duration_seconds < 0:
            raise ValueError("duration_seconds must be non-negative")
        decision = str(data["decision"]).strip()
        if decision not in {Decision.CONTINUE.value, Decision.DISMISS.value}:
            raise ValueError("decision must be continue or dismiss")
        session_outcome = str(data.get("session_outcome", "")).strip()
        if session_outcome not in SUPPORTED_SESSION_OUTCOMES:
            session_outcome = ""
        intention_category = str(data.get("intention_category", "")).strip()
        if intention_category not in SUPPORTED_INTENTION_CATEGORIES:
            intention_category = ""
        usage_started_at = str(data.get("usage_started_at", "")).strip()
        usage_ended_at = str(data.get("usage_ended_at", "")).strip()
        _validate_optional_datetime_window(usage_started_at, usage_ended_at, "usage")
        return cls(
            timestamp=timestamp,
            rule_id=rule_id,
            rule_name=str(data["rule_name"]).strip(),
            process_name=str(data["process_name"]).strip(),
            process_path=str(data.get("process_path", "")).strip(),
            pid=_strict_int(data["pid"]),
            decision=decision,
            terminated=_strict_bool(data.get("terminated", False)),
            intention=str(data.get("intention", "")).strip(),
            intention_category=intention_category,
            session_outcome=session_outcome,
            usage_started_at=usage_started_at,
            usage_ended_at=usage_ended_at,
            duration_seconds=duration_seconds,
        )


def _parse_required_datetime(value: str, field_name: str) -> datetime:
    text = str(value or "").strip()
    if not text:
        raise ValueError(f"{field_name} must be a datetime")
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(f"{field_name} must be a datetime") from error
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone().replace(tzinfo=None)
    return parsed


def _validate_optional_datetime_window(start_text: str, end_text: str, field_name: str) -> None:
    if bool(start_text) != bool(end_text):
        raise ValueError(f"{field_name} window requires both start and end datetimes")
    if not start_text:
        return
    started_at = _parse_required_datetime(start_text, f"{field_name}_started_at")
    ended_at = _parse_required_datetime(end_text, f"{field_name}_ended_at")
    if ended_at <= started_at:
        raise ValueError(f"{field_name} window end must be after start")
