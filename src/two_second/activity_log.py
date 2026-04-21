from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from .models import LogEntry


class ActivityLogStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def append(self, entry: LogEntry) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry.to_dict(), ensure_ascii=False) + "\n")

    def read_recent(self, limit: int = 200) -> list[LogEntry]:
        if not self.path.exists():
            return []
        with self.path.open("r", encoding="utf-8") as handle:
            lines = [line.strip() for line in handle if line.strip()]
        return [LogEntry.from_dict(json.loads(line)) for line in lines[-limit:]]

    def summarize(self) -> dict[str, int]:
        entries = self.read_recent(limit=10_000)
        decisions = Counter(entry.decision for entry in entries)
        return {
            "total": len(entries),
            "continue": decisions.get("continue", 0),
            "dismiss": decisions.get("dismiss", 0),
            "tracked_seconds": sum(entry.duration_seconds for entry in entries),
        }
