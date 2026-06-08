from __future__ import annotations

import json
import os
from pathlib import Path

from .models import Rule


class ConfigLoadError(RuntimeError):
    def __init__(self, path: Path, reason: str) -> None:
        self.path = path
        self.reason = reason
        super().__init__(f"无法读取配置文件 {path}: {reason}")


def default_data_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "TwoSecond"
    return Path.home() / ".two_second"


class ConfigStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.last_load_error_count = 0

    def load(self) -> list[Rule]:
        self.last_load_error_count = 0
        if not self.path.exists():
            self.save([])
            return []
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except OSError as error:
            self.last_load_error_count = 1
            raise ConfigLoadError(self.path, str(error)) from error
        except (ValueError, TypeError) as error:
            self.last_load_error_count = 1
            raise ConfigLoadError(self.path, "JSON 格式无效") from error
        if not isinstance(payload, dict):
            self.last_load_error_count = 1
            raise ConfigLoadError(self.path, "顶层配置必须是对象")
        rules = payload.get("rules", [])
        if not isinstance(rules, list):
            self.last_load_error_count = 1
            raise ConfigLoadError(self.path, "rules 必须是列表")
        loaded: list[Rule] = []
        for item in rules:
            if not isinstance(item, dict):
                self.last_load_error_count += 1
                continue
            try:
                loaded.append(Rule.from_dict(item))
            except (TypeError, ValueError, OverflowError):
                self.last_load_error_count += 1
                continue
        return loaded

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
