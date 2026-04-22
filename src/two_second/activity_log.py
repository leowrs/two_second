from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from .models import LogEntry

UNCATEGORIZED_LABEL = "未分类"
IMPULSE_CATEGORIES = {"随便看看", "无聊/拖延"}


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

    def summarize(self) -> dict[str, Any]:
        entries = self.read_recent(limit=10_000)
        decisions = Counter(entry.decision for entry in entries)
        category_counts = Counter(
            entry.intention_category or UNCATEGORIZED_LABEL for entry in entries
        )
        target_counts = Counter(
            entry.rule_name or entry.process_name for entry in entries if entry.rule_name or entry.process_name
        )
        return {
            "total": len(entries),
            "continue": decisions.get("continue", 0),
            "dismiss": decisions.get("dismiss", 0),
            "tracked_seconds": sum(entry.duration_seconds for entry in entries),
            "top_categories": [
                {"category": category, "count": count}
                for category, count in category_counts.most_common(3)
            ],
            "top_targets": [
                {"target": target, "count": count}
                for target, count in target_counts.most_common(3)
            ],
            "impulse_opens": sum(
                1 for entry in entries if entry.intention_category in IMPULSE_CATEGORIES
            ),
        }
