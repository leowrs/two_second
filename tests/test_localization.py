from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from two_second.__main__ import build_parser
from two_second.activity_log import ActivityLogStore
from two_second.config import ConfigLoadError, ConfigStore, default_data_dir
from two_second.models import LogEntry, Rule, SUPPORTED_INTENTION_CATEGORIES
from two_second.ui import _format_duration


class LocalizationTests(unittest.TestCase):
    def test_rule_defaults_use_chinese_copy(self) -> None:
        default_rule = Rule.create()
        self.assertEqual(default_rule.name, "新规则")
        self.assertEqual(default_rule.prompt_title, "先停两秒")
        self.assertEqual(default_rule.prompt_body, "你刚打开了 {app}。现在具体要做什么？")
        self.assertEqual(default_rule.continue_label, "继续使用")
        self.assertEqual(default_rule.dismiss_label, "先不用")
        self.assertEqual(default_rule.reintervention_seconds, 180)

    def test_rule_create_trims_explicit_rule_id(self) -> None:
        rule = Rule.create(id="  rule-1  ", process_name="WeChat.exe")

        self.assertEqual(rule.id, "rule-1")

    def test_rule_create_rejects_explicit_blank_rule_id(self) -> None:
        with self.assertRaisesRegex(ValueError, "rule id"):
            Rule.create(id="   ", process_name="WeChat.exe")

    def test_supported_intention_categories_use_chinese_copy(self) -> None:
        self.assertEqual(
            SUPPORTED_INTENTION_CATEGORIES,
            ("回复消息", "处理工作", "查资料", "看通知", "随便看看", "无聊/拖延"),
        )

    def test_config_store_persists_chinese_text_readably(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            store = ConfigStore(path)
            store.save(
                [
                    Rule.create(
                        name="飞书提醒",
                        process_name="Feishu.exe",
                        prompt_title="先停一下",
                        prompt_body="你刚打开了 {app}。现在要完成什么？",
                        continue_label="继续使用",
                        dismiss_label="先不用",
                    )
                ]
            )

            text = path.read_text(encoding="utf-8")
            self.assertIn("飞书提醒", text)
            self.assertIn("先停一下", text)
            self.assertNotIn("\\u98de\\u4e66", text)

            loaded = store.load()
            self.assertEqual(loaded[0].name, "飞书提醒")
            self.assertEqual(loaded[0].prompt_body, "你刚打开了 {app}。现在要完成什么？")

    def test_config_store_failed_replace_keeps_existing_config_readable(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            store = ConfigStore(path)
            store.save([Rule.create(name="旧规则", process_name="Old.exe")])

            with patch("two_second.config.Path.replace", side_effect=OSError("replace failed")):
                with self.assertRaises(OSError):
                    store.save([Rule.create(name="新规则", process_name="New.exe")])

            loaded = store.load()
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].name, "旧规则")
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["rules"][0]["name"], "旧规则")
            self.assertEqual(list(path.parent.glob("config.json.*.tmp")), [])

    def test_config_store_load_raises_for_corrupt_json(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text('{"rules": [', encoding="utf-8")
            store = ConfigStore(path)

            with self.assertRaises(ConfigLoadError) as raised:
                store.load()

            self.assertEqual(store.last_load_error_count, 1)
            self.assertEqual(raised.exception.path, path)

    def test_config_store_load_wraps_missing_config_initial_write_failure(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            store = ConfigStore(path)

            with patch("two_second.config.write_json_atomically", side_effect=OSError("disk full")):
                with self.assertRaises(ConfigLoadError) as raised:
                    store.load()

            self.assertEqual(store.last_load_error_count, 1)
            self.assertEqual(raised.exception.path, path)
            self.assertIn("disk full", raised.exception.reason)

    def test_config_store_load_reports_invalid_utf8_as_invalid_json(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_bytes(b'{"rules": []}\n\xe4')
            store = ConfigStore(path)

            with self.assertRaises(ConfigLoadError) as raised:
                store.load()

            self.assertEqual(store.last_load_error_count, 1)
            self.assertEqual(raised.exception.reason, "JSON 格式无效")

    def test_config_store_load_raises_for_non_object_payload(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text("[]", encoding="utf-8")
            store = ConfigStore(path)

            with self.assertRaises(ConfigLoadError):
                store.load()

            self.assertEqual(store.last_load_error_count, 1)

    def test_config_store_load_raises_for_non_list_rules(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text('{"rules": {}}', encoding="utf-8")
            store = ConfigStore(path)

            with self.assertRaises(ConfigLoadError):
                store.load()

            self.assertEqual(store.last_load_error_count, 1)

    def test_config_store_load_skips_invalid_rule_rows(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text(
                """
{
  "rules": [
    {
      "name": "飞书提醒",
      "process_name": "Feishu.exe"
    },
    "not-a-rule"
  ]
}
""".strip(),
                encoding="utf-8",
            )
            store = ConfigStore(path)

            loaded = store.load()

            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].name, "飞书提醒")
            self.assertEqual(store.last_load_error_count, 1)

    def test_config_store_load_skips_rule_rows_with_nonstandard_json_constants(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text(
                """
{
  "rules": [
    {
      "name": "飞书提醒",
      "process_name": "Feishu.exe"
    },
    {
      "name": NaN,
      "process_name": "Broken.exe"
    },
    {
      "name": "坏规则",
      "process_name": Infinity
    },
    {
      "name": "另一个坏规则",
      "process_name": -Infinity
    }
  ]
}
""".strip(),
                encoding="utf-8",
            )
            store = ConfigStore(path)

            loaded = store.load()

            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].name, "飞书提醒")
            self.assertEqual(store.last_load_error_count, 3)

    def test_config_store_load_skips_rule_rows_with_unusable_numeric_values(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text(
                """
{
  "rules": [
    {
      "name": "飞书提醒",
      "process_name": "Feishu.exe"
    },
    {
      "name": "坏规则",
      "process_name": "Broken.exe",
      "delay_seconds": 1e999
    }
  ]
}
""".strip(),
                encoding="utf-8",
            )
            store = ConfigStore(path)

            loaded = store.load()

            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].name, "飞书提醒")
            self.assertEqual(store.last_load_error_count, 1)

    def test_config_store_load_skips_rule_rows_with_fractional_integer_fields(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text(
                """
{
  "rules": [
    {
      "name": "飞书提醒",
      "process_name": "Feishu.exe"
    },
    {
      "name": "坏规则",
      "process_name": "Broken.exe",
      "delay_seconds": 1.5
    }
  ]
}
""".strip(),
                encoding="utf-8",
            )
            store = ConfigStore(path)

            loaded = store.load()

            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].name, "飞书提醒")
            self.assertEqual(store.last_load_error_count, 1)

    def test_config_store_load_preserves_rule_rows_with_string_integer_fields(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text(
                """
{
  "rules": [
    {
      "name": "飞书提醒",
      "process_name": "Feishu.exe",
      "delay_seconds": "12",
      "cooldown_seconds": "34",
      "daily_limit": "2"
    }
  ]
}
""".strip(),
                encoding="utf-8",
            )
            store = ConfigStore(path)

            loaded = store.load()

            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].delay_seconds, 12)
            self.assertEqual(loaded[0].cooldown_seconds, 34)
            self.assertEqual(loaded[0].daily_limit, 2)
            self.assertEqual(store.last_load_error_count, 0)

    def test_config_store_load_skips_rule_rows_with_boolean_numeric_values(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text(
                """
{
  "rules": [
    {
      "name": "飞书提醒",
      "process_name": "Feishu.exe"
    },
    {
      "name": "坏规则",
      "process_name": "Broken.exe",
      "delay_seconds": true,
      "daily_limit": false
    }
  ]
}
""".strip(),
                encoding="utf-8",
            )
            store = ConfigStore(path)

            loaded = store.load()

            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].name, "飞书提醒")
            self.assertEqual(store.last_load_error_count, 1)

    def test_config_store_load_skips_rule_rows_with_string_boolean_values(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text(
                """
{
  "rules": [
    {
      "name": "飞书提醒",
      "process_name": "Feishu.exe"
    },
    {
      "name": "坏规则",
      "process_name": "Broken.exe",
      "enabled": "false",
      "kill_on_dismiss": "false"
    }
  ]
}
""".strip(),
                encoding="utf-8",
            )
            store = ConfigStore(path)

            loaded = store.load()

            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].name, "飞书提醒")
            self.assertEqual(store.last_load_error_count, 1)

    def test_config_store_load_skips_rule_rows_with_out_of_range_numeric_values(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text(
                """
{
  "rules": [
    {
      "name": "飞书提醒",
      "process_name": "Feishu.exe"
    },
    {
      "name": "坏规则",
      "process_name": "Broken.exe",
      "delay_seconds": -1,
      "cooldown_seconds": -1,
      "reintervention_seconds": -1,
      "daily_limit": -1,
      "snooze_minutes": 0
    }
  ]
}
""".strip(),
                encoding="utf-8",
            )
            store = ConfigStore(path)

            loaded = store.load()

            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].name, "飞书提醒")
            self.assertEqual(store.last_load_error_count, 1)

    def test_config_store_load_skips_rule_rows_with_invalid_active_windows(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text(
                """
{
  "rules": [
    {
      "name": "飞书提醒",
      "process_name": "Feishu.exe"
    },
    {
      "name": "单边时间",
      "process_name": "OneSided.exe",
      "active_start_time": "09:00"
    },
    {
      "name": "坏格式",
      "process_name": "Broken.exe",
      "active_start_time": "9:00",
      "active_end_time": "18:00"
    }
  ]
}
""".strip(),
                encoding="utf-8",
            )
            store = ConfigStore(path)

            loaded = store.load()

            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].name, "飞书提醒")
            self.assertEqual(store.last_load_error_count, 2)

    def test_config_store_load_skips_rule_rows_without_process_target(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text(
                """
{
  "rules": [
    {
      "name": "飞书提醒",
      "process_name": "Feishu.exe"
    },
    {
      "name": "无目标规则",
      "process_name": " ",
      "process_path": " "
    }
  ]
}
""".strip(),
                encoding="utf-8",
            )
            store = ConfigStore(path)

            loaded = store.load()

            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].name, "飞书提醒")
            self.assertEqual(store.last_load_error_count, 1)

    def test_config_store_load_skips_rule_rows_with_blank_rule_id(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text(
                """
{
  "rules": [
    {
      "name": "飞书提醒",
      "process_name": "Feishu.exe"
    },
    {
      "id": "   ",
      "name": "坏规则",
      "process_name": "Broken.exe"
    }
  ]
}
""".strip(),
                encoding="utf-8",
            )
            store = ConfigStore(path)

            loaded = store.load()

            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].name, "飞书提醒")
            self.assertEqual(store.last_load_error_count, 1)

    def test_config_store_load_migrates_missing_rule_id_once(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text(
                """
{
  "rules": [
    {
      "name": "飞书提醒",
      "process_name": "Feishu.exe"
    }
  ]
}
""".strip(),
                encoding="utf-8",
            )
            first_store = ConfigStore(path)
            second_store = ConfigStore(path)

            first_loaded = first_store.load()
            persisted_after_first_load = json.loads(path.read_text(encoding="utf-8"))
            second_loaded = second_store.load()

            self.assertEqual(first_store.last_load_error_count, 0)
            self.assertEqual(second_store.last_load_error_count, 0)
            self.assertEqual(len(first_loaded), 1)
            self.assertEqual(len(second_loaded), 1)
            self.assertTrue(first_loaded[0].id.strip())
            self.assertEqual(second_loaded[0].id, first_loaded[0].id)
            self.assertEqual(persisted_after_first_load["rules"][0]["id"], first_loaded[0].id)

    def test_config_store_load_uses_stable_id_when_migration_is_not_written(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            original_text = """
{
  "rules": [
    {
      "name": "飞书提醒",
      "process_name": "Feishu.exe"
    },
    {
      "id": "   ",
      "name": "坏规则",
      "process_name": "Broken.exe"
    }
  ]
}
""".strip()
            path.write_text(original_text, encoding="utf-8")
            first_store = ConfigStore(path)
            second_store = ConfigStore(path)

            first_loaded = first_store.load()
            persisted_after_first_load = path.read_text(encoding="utf-8")
            second_loaded = second_store.load()

            self.assertEqual(first_store.last_load_error_count, 1)
            self.assertEqual(second_store.last_load_error_count, 1)
            self.assertEqual(len(first_loaded), 1)
            self.assertEqual(len(second_loaded), 1)
            self.assertEqual(second_loaded[0].id, first_loaded[0].id)
            self.assertEqual(persisted_after_first_load, original_text)

    def test_config_store_load_keeps_readable_rules_when_migration_write_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            original_text = """
{
  "rules": [
    {
      "name": "飞书提醒",
      "process_name": "Feishu.exe"
    }
  ]
}
""".strip()
            path.write_text(original_text, encoding="utf-8")
            first_store = ConfigStore(path)
            second_store = ConfigStore(path)

            with patch("two_second.config.write_json_atomically", side_effect=OSError("disk full")):
                first_loaded = first_store.load()
            persisted_after_failed_migration = path.read_text(encoding="utf-8")
            second_loaded = second_store.load()

            self.assertEqual(first_store.last_load_error_count, 0)
            self.assertIn("disk full", first_store.last_migration_error)
            self.assertEqual(second_store.last_load_error_count, 0)
            self.assertEqual(second_store.last_migration_error, "")
            self.assertEqual(len(first_loaded), 1)
            self.assertEqual(len(second_loaded), 1)
            self.assertEqual(second_loaded[0].id, first_loaded[0].id)
            self.assertEqual(persisted_after_failed_migration, original_text)

    def test_config_store_load_skips_rule_rows_with_invalid_temporary_exception(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text(
                """
{
  "rules": [
    {
      "name": "飞书提醒",
      "process_name": "Feishu.exe"
    },
    {
      "name": "坏临时例外",
      "process_name": "Broken.exe",
      "temporary_exception_until": "not-a-datetime"
    },
    {
      "name": "有效临时例外",
      "process_name": "WeChat.exe",
      "temporary_exception_until": "2026-04-22T10:15:00"
    }
  ]
}
""".strip(),
                encoding="utf-8",
            )
            store = ConfigStore(path)

            loaded = store.load()

            self.assertEqual([rule.name for rule in loaded], ["飞书提醒", "有效临时例外"])
            self.assertEqual(loaded[1].temporary_exception_until, "2026-04-22T10:15:00")
            self.assertEqual(store.last_load_error_count, 1)

    def test_config_store_load_preserves_valid_cross_midnight_active_window(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "config.json"
            path.write_text(
                """
{
  "rules": [
    {
      "name": "短视频",
      "process_name": "Douyin.exe",
      "active_start_time": "22:00",
      "active_end_time": "07:00"
    }
  ]
}
""".strip(),
                encoding="utf-8",
            )
            store = ConfigStore(path)

            loaded = store.load()

            self.assertEqual(len(loaded), 1)
            self.assertEqual(store.last_load_error_count, 0)
            self.assertEqual(loaded[0].active_start_time, "22:00")
            self.assertEqual(loaded[0].active_end_time, "07:00")
            self.assertTrue(loaded[0].is_active_at(datetime(2026, 4, 21, 23, 30, 0)))
            self.assertFalse(loaded[0].is_active_at(datetime(2026, 4, 21, 12, 0, 0)))

    def test_activity_log_store_persists_chinese_text_readably(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            store = ActivityLogStore(path)
            store.append(
                LogEntry(
                    timestamp="2026-04-21T18:00:00",
                    rule_id="rule-1",
                    rule_name="飞书提醒",
                    process_name="Feishu.exe",
                    process_path="D:\\Feishu\\app\\Feishu.exe",
                    pid=1234,
                    decision="continue",
                    terminated=False,
                    intention="回复一条紧急消息",
                    intention_category="回复消息",
                    usage_started_at="2026-04-21T18:00:05",
                    usage_ended_at="2026-04-21T18:01:05",
                    duration_seconds=60,
                )
            )

            text = path.read_text(encoding="utf-8")
            self.assertIn("飞书提醒", text)
            self.assertIn("回复一条紧急消息", text)
            self.assertIn("回复消息", text)
            self.assertNotIn("\\u56de\\u590d", text)

            loaded = store.read_recent(limit=1)
            self.assertEqual(loaded[0].intention, "回复一条紧急消息")
            self.assertEqual(loaded[0].intention_category, "回复消息")

    def test_cli_help_uses_chinese_copy(self) -> None:
        help_text = build_parser().format_help()
        self.assertIn("Windows 桌面版", help_text)
        self.assertIn("配置与日志目录", help_text)

    def test_cli_help_shows_actual_default_data_dir_when_appdata_is_missing(self) -> None:
        with patch.dict("two_second.config.os.environ", {}, clear=False) as environ:
            environ.pop("APPDATA", None)
            expected_default = default_data_dir()
            help_text = build_parser().format_help()

        self.assertEqual(expected_default, Path.home() / ".two_second")
        self.assertIn(str(expected_default), help_text)
        self.assertNotIn("%APPDATA%", help_text)

    def test_format_duration_uses_chinese_units(self) -> None:
        self.assertEqual(_format_duration(0), "0秒")
        self.assertEqual(_format_duration(59), "59秒")
        self.assertEqual(_format_duration(61), "1分1秒")
        self.assertEqual(_format_duration(3661), "1小时1分1秒")


if __name__ == "__main__":
    unittest.main()
