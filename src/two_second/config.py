from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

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
        self.last_migration_error = ""

    def load(self) -> list[Rule]:
        self.last_load_error_count = 0
        self.last_migration_error = ""
        if not self.path.exists():
            try:
                self.save([])
            except OSError as error:
                self.last_load_error_count = 1
                raise ConfigLoadError(self.path, str(error)) from error
            return []
        try:
            payload = json.loads(
                self.path.read_text(encoding="utf-8"),
                parse_constant=_mark_nonstandard_json_constant,
            )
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
        migrated_rules: list[Any] = [dict(item) if isinstance(item, dict) else item for item in rules]
        needs_migration = False
        for index, item in enumerate(rules):
            if not isinstance(item, dict):
                self.last_load_error_count += 1
                continue
            if _contains_nonstandard_json_constant(item):
                self.last_load_error_count += 1
                continue
            raw_rule_id = item.get("id", None)
            rule_data = dict(item)
            if raw_rule_id is None:
                rule_data["id"] = _stable_rule_id_for(index, item)
            try:
                rule = Rule.from_dict(rule_data)
            except (TypeError, ValueError, OverflowError):
                self.last_load_error_count += 1
                continue
            loaded.append(rule)
            if raw_rule_id is None or str(raw_rule_id).strip() != rule.id:
                migrated_item = dict(item)
                migrated_item["id"] = rule.id
                needs_migration = True
                migrated_rules[index] = migrated_item
        if needs_migration and self.last_load_error_count == 0:
            try:
                write_json_atomically(self.path, {"rules": migrated_rules}, indent=2)
            except OSError as error:
                self.last_migration_error = str(error)
        return loaded

    def save(self, rules: list[Rule]) -> None:
        payload = {"rules": [rule.to_dict() for rule in rules]}
        write_json_atomically(self.path, payload, indent=2)


def write_json_atomically(path: Path, payload: Any, *, indent: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            delete=False,
            dir=path.parent,
            prefix=f"{path.name}.",
            suffix=".tmp",
            encoding="utf-8",
        ) as handle:
            temp_path = Path(handle.name)
            handle.write(json.dumps(payload, indent=indent, ensure_ascii=False))
            handle.flush()
            os.fsync(handle.fileno())
        temp_path.replace(path)
    except Exception:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
        raise


_NONSTANDARD_JSON_CONSTANT = object()


def _mark_nonstandard_json_constant(value: str) -> object:
    return _NONSTANDARD_JSON_CONSTANT


def _contains_nonstandard_json_constant(value: Any) -> bool:
    if value is _NONSTANDARD_JSON_CONSTANT:
        return True
    if isinstance(value, dict):
        return any(_contains_nonstandard_json_constant(item) for item in value.values())
    if isinstance(value, list):
        return any(_contains_nonstandard_json_constant(item) for item in value)
    return False


def _stable_rule_id_for(index: int, item: dict[str, Any]) -> str:
    fingerprint = json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return str(uuid5(NAMESPACE_URL, f"two_second:rule:{index}:{fingerprint}"))


def config_path_for(data_dir: Path) -> Path:
    return data_dir / "config.json"


def logs_path_for(data_dir: Path) -> Path:
    return data_dir / "interventions.jsonl"


def diagnostics_path_for(data_dir: Path) -> Path:
    return data_dir / "diagnostics.jsonl"
