from __future__ import annotations

import json
import os
from pathlib import Path

from .models import Rule


def default_data_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "TwoSecond"
    return Path.home() / ".two_second"


class ConfigStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> list[Rule]:
        if not self.path.exists():
            self.save([])
            return []
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        rules = payload.get("rules", [])
        return [Rule.from_dict(item) for item in rules]

    def save(self, rules: list[Rule]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"rules": [rule.to_dict() for rule in rules]}
        self.path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def config_path_for(data_dir: Path) -> Path:
    return data_dir / "config.json"


def logs_path_for(data_dir: Path) -> Path:
    return data_dir / "interventions.jsonl"


def diagnostics_path_for(data_dir: Path) -> Path:
    return data_dir / "diagnostics.jsonl"
