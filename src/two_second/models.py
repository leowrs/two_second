from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any
from uuid import uuid4


DEFAULT_PROMPT_TITLE = "Pause before you drift"
DEFAULT_PROMPT_BODY = "You just opened {app}. Is this worth your next few minutes?"
DEFAULT_CONTINUE_LABEL = "Continue anyway"
DEFAULT_DISMISS_LABEL = "Not now"
DEFAULT_DELAY_SECONDS = 8
DEFAULT_COOLDOWN_SECONDS = 45


class Decision(str, Enum):
    CONTINUE = "continue"
    DISMISS = "dismiss"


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
    kill_on_dismiss: bool = True
    enabled: bool = True

    @classmethod
    def create(cls, **kwargs: Any) -> "Rule":
        process_path = str(kwargs.get("process_path", "")).strip()
        process_name = str(kwargs.get("process_name", "")).strip()
        if not process_name and process_path:
            process_name = Path(process_path).name
        return cls(
            id=str(kwargs.get("id") or uuid4()),
            name=str(kwargs.get("name", "")).strip() or process_name or "New Rule",
            process_name=process_name,
            process_path=process_path,
            prompt_title=str(kwargs.get("prompt_title", DEFAULT_PROMPT_TITLE)),
            prompt_body=str(kwargs.get("prompt_body", DEFAULT_PROMPT_BODY)),
            continue_label=str(kwargs.get("continue_label", DEFAULT_CONTINUE_LABEL)),
            dismiss_label=str(kwargs.get("dismiss_label", DEFAULT_DISMISS_LABEL)),
            delay_seconds=int(kwargs.get("delay_seconds", DEFAULT_DELAY_SECONDS)),
            cooldown_seconds=int(kwargs.get("cooldown_seconds", DEFAULT_COOLDOWN_SECONDS)),
            kill_on_dismiss=bool(kwargs.get("kill_on_dismiss", True)),
            enabled=bool(kwargs.get("enabled", True)),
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

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Rule":
        return cls.create(**data)


@dataclass(slots=True)
class ProcessInfo:
    pid: int
    name: str
    exe_path: str = ""

    @property
    def display_name(self) -> str:
        return self.name or Path(self.exe_path).name or f"pid {self.pid}"


def _normalize_path(value: str) -> str:
    return str(value or "").strip().replace("/", "\\").lower()


@dataclass(slots=True)
class InterventionRequest:
    rule: Rule
    process: ProcessInfo
    triggered_at: datetime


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

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LogEntry":
        return cls(
            timestamp=str(data["timestamp"]),
            rule_id=str(data["rule_id"]),
            rule_name=str(data["rule_name"]),
            process_name=str(data["process_name"]),
            process_path=str(data.get("process_path", "")),
            pid=int(data["pid"]),
            decision=str(data["decision"]),
            terminated=bool(data.get("terminated", False)),
        )
