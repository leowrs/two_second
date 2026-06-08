from __future__ import annotations

import json
import tempfile
import threading
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from two_second.activity_log import ActivityLogStore
from two_second.models import LogEntry


class RecordingLock:
    def __init__(self) -> None:
        self.entered = False

    def __enter__(self):
        self.entered = True

    def __exit__(self, exc_type, exc, traceback) -> None:
        return None


class UnserializableEntry:
    def to_dict(self) -> dict[str, object]:
        return {"lock": threading.Lock()}


class ActivityLogStoreTests(unittest.TestCase):
    def test_log_entry_from_dict_defaults_missing_category_to_empty_string(self) -> None:
        entry = LogEntry.from_dict(
            {
                "timestamp": "2026-04-21T18:00:00",
                "rule_id": "rule-1",
                "rule_name": "飞书提醒",
                "process_name": "Feishu.exe",
                "process_path": "D:/Feishu/Feishu.exe",
                "pid": 1234,
                "decision": "continue",
                "terminated": False,
                "intention": "回复消息",
                "duration_seconds": 30,
            }
        )

        self.assertEqual(entry.intention_category, "")
        self.assertEqual(entry.session_outcome, "")

    def test_read_recent_supports_legacy_rows_without_category(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            path.write_text(
                json.dumps(
                    {
                        "timestamp": "2026-04-21T18:00:00",
                        "rule_id": "rule-1",
                        "rule_name": "飞书提醒",
                        "process_name": "Feishu.exe",
                        "process_path": "D:/Feishu/Feishu.exe",
                        "pid": 1234,
                        "decision": "dismiss",
                        "terminated": True,
                        "intention": "先看一下",
                    },
                    ensure_ascii=False,
                )
                + "\n",
                encoding="utf-8",
            )
            store = ActivityLogStore(path)

            entries = store.read_recent(limit=5)

            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].intention_category, "")
            self.assertEqual(entries[0].intention, "先看一下")

    def test_read_recent_returns_empty_for_non_positive_limit(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            store = ActivityLogStore(path)
            store.append(
                LogEntry(
                    timestamp="2026-04-21T18:00:00",
                    rule_id="rule-1",
                    rule_name="飞书提醒",
                    process_name="Feishu.exe",
                    process_path="D:/Feishu/Feishu.exe",
                    pid=1234,
                    decision="dismiss",
                    terminated=True,
                )
            )

            self.assertEqual(store.read_recent(limit=0), [])
            self.assertEqual(store.last_skipped_rows, 0)
            self.assertEqual(store.last_read_error, "")
            self.assertEqual(store.read_recent(limit=-1), [])
            self.assertEqual(store.last_skipped_rows, 0)
            self.assertEqual(store.last_read_error, "")

    def test_read_recent_skips_corrupt_jsonl_rows(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            valid_entry = LogEntry(
                timestamp="2026-04-21T18:00:00",
                rule_id="rule-1",
                rule_name="飞书提醒",
                process_name="Feishu.exe",
                process_path="D:/Feishu/Feishu.exe",
                pid=1234,
                decision="dismiss",
                terminated=True,
                intention="先看一下",
                intention_category="看通知",
            )
            path.write_text(
                json.dumps(valid_entry.to_dict(), ensure_ascii=False)
                + "\n"
                + '{"timestamp": "2026-04-21T18:01:00",'
                + "\n",
                encoding="utf-8",
            )
            store = ActivityLogStore(path)

            entries = store.read_recent(limit=5)

            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].rule_name, "飞书提醒")
            self.assertEqual(entries[0].intention_category, "看通知")
            self.assertEqual(store.last_skipped_rows, 1)

    def test_read_recent_skips_jsonl_rows_with_nonstandard_json_constants(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            valid_entry = LogEntry(
                timestamp="2026-04-21T18:00:00",
                rule_id="rule-1",
                rule_name="飞书提醒",
                process_name="Feishu.exe",
                process_path="D:/Feishu/Feishu.exe",
                pid=1234,
                decision="dismiss",
                terminated=True,
                intention_category="看通知",
            )
            path.write_text(
                json.dumps(valid_entry.to_dict(), ensure_ascii=False)
                + "\n"
                + '{"timestamp":"2026-04-21T18:01:00","rule_id":NaN,'
                + '"rule_name":"飞书提醒","process_name":"Feishu.exe",'
                + '"pid":4321,"decision":"continue","terminated":false}\n'
                + '{"timestamp":"2026-04-21T18:02:00","rule_id":"rule-2",'
                + '"rule_name":Infinity,"process_name":"Feishu.exe",'
                + '"pid":4322,"decision":"dismiss","terminated":false}\n'
                + '{"timestamp":"2026-04-21T18:03:00","rule_id":"rule-3",'
                + '"rule_name":"飞书提醒","process_name":-Infinity,'
                + '"pid":4323,"decision":"dismiss","terminated":false}\n',
                encoding="utf-8",
            )
            store = ActivityLogStore(path)

            entries = store.read_recent(limit=5)

            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].rule_id, "rule-1")
            self.assertEqual(store.last_skipped_rows, 3)

    def test_read_recent_limit_counts_valid_rows_after_skipping_corrupt_recent_rows(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            older_entry = LogEntry(
                timestamp="2026-04-21T18:00:00",
                rule_id="rule-1",
                rule_name="飞书提醒",
                process_name="Feishu.exe",
                process_path="D:/Feishu/Feishu.exe",
                pid=1234,
                decision="dismiss",
                terminated=True,
                intention_category="看通知",
            )
            newer_entry = LogEntry(
                timestamp="2026-04-21T18:05:00",
                rule_id="rule-2",
                rule_name="微信提醒",
                process_name="WeChat.exe",
                process_path="D:/WeChat/WeChat.exe",
                pid=2345,
                decision="continue",
                terminated=False,
                intention_category="回复消息",
            )
            path.write_text(
                json.dumps(older_entry.to_dict(), ensure_ascii=False)
                + "\n"
                + json.dumps(newer_entry.to_dict(), ensure_ascii=False)
                + "\n"
                + '{"timestamp": "2026-04-21T18:06:00",'
                + "\n",
                encoding="utf-8",
            )
            store = ActivityLogStore(path)

            entries = store.read_recent(limit=2)

            self.assertEqual([entry.rule_name for entry in entries], ["飞书提醒", "微信提醒"])
            self.assertEqual(store.last_skipped_rows, 1)

    def test_read_recent_skips_structurally_invalid_jsonl_rows(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            valid_entry = LogEntry(
                timestamp="2026-04-21T18:00:00",
                rule_id="rule-1",
                rule_name="飞书提醒",
                process_name="Feishu.exe",
                process_path="D:/Feishu/Feishu.exe",
                pid=1234,
                decision="dismiss",
                terminated=True,
                intention="先看一下",
                intention_category="看通知",
            )
            path.write_text(
                json.dumps(valid_entry.to_dict(), ensure_ascii=False)
                + "\n"
                + json.dumps({"timestamp": "2026-04-21T18:01:00"})
                + "\n"
                + json.dumps(
                    {
                        "timestamp": "2026-04-21T18:02:00",
                        "rule_id": "rule-1",
                        "rule_name": "飞书提醒",
                        "process_name": "Feishu.exe",
                        "pid": {},
                        "decision": "dismiss",
                    },
                    ensure_ascii=False,
                )
                + "\n",
                encoding="utf-8",
            )
            store = ActivityLogStore(path)

            entries = store.read_recent(limit=5)
            summary = store.summarize()

            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].rule_name, "飞书提醒")
            self.assertEqual(store.last_skipped_rows, 2)
            self.assertEqual(summary["skipped_rows"], 2)

    def test_read_recent_skips_jsonl_rows_with_blank_rule_id(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            valid_entry = LogEntry(
                timestamp="2026-04-21T18:00:00",
                rule_id="rule-1",
                rule_name="飞书提醒",
                process_name="Feishu.exe",
                process_path="D:/Feishu/Feishu.exe",
                pid=1234,
                decision="dismiss",
                terminated=True,
            )
            path.write_text(
                json.dumps(valid_entry.to_dict(), ensure_ascii=False)
                + "\n"
                + '{"timestamp":"2026-04-21T18:01:00","rule_id":"  ",'
                + '"rule_name":"飞书提醒","process_name":"Feishu.exe",'
                + '"pid":4321,"decision":"continue","terminated":false}\n',
                encoding="utf-8",
            )
            store = ActivityLogStore(path)

            entries = store.read_recent(limit=5)

            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].rule_id, "rule-1")
            self.assertEqual(store.last_skipped_rows, 1)

    def test_read_recent_trims_jsonl_rule_id(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            path.write_text(
                '{"timestamp":"2026-04-21T18:00:00","rule_id":" rule-1 ",'
                + '"rule_name":"飞书提醒","process_name":"Feishu.exe",'
                + '"pid":1234,"decision":"dismiss","terminated":true}\n',
                encoding="utf-8",
            )
            store = ActivityLogStore(path)

            entries = store.read_recent(limit=5)

            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].rule_id, "rule-1")
            self.assertEqual(store.last_skipped_rows, 0)

    def test_read_recent_skips_jsonl_rows_with_unusable_numeric_values(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            valid_entry = LogEntry(
                timestamp="2026-04-21T18:00:00",
                rule_id="rule-1",
                rule_name="飞书提醒",
                process_name="Feishu.exe",
                process_path="D:/Feishu/Feishu.exe",
                pid=1234,
                decision="dismiss",
                terminated=True,
            )
            path.write_text(
                json.dumps(valid_entry.to_dict(), ensure_ascii=False)
                + "\n"
                + '{"timestamp":"2026-04-21T18:01:00","rule_id":"rule-1",'
                + '"rule_name":"飞书提醒","process_name":"Feishu.exe",'
                + '"pid":1e999,"decision":"dismiss"}\n',
                encoding="utf-8",
            )
            store = ActivityLogStore(path)

            entries = store.read_recent(limit=5)

            self.assertEqual(len(entries), 1)
            self.assertEqual(store.last_skipped_rows, 1)

    def test_read_recent_skips_jsonl_rows_with_fractional_integer_values(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            valid_entry = LogEntry(
                timestamp="2026-04-21T18:00:00",
                rule_id="rule-1",
                rule_name="飞书提醒",
                process_name="Feishu.exe",
                process_path="D:/Feishu/Feishu.exe",
                pid=1234,
                decision="dismiss",
                terminated=True,
            )
            path.write_text(
                json.dumps(valid_entry.to_dict(), ensure_ascii=False)
                + "\n"
                + '{"timestamp":"2026-04-21T18:01:00","rule_id":"rule-1",'
                + '"rule_name":"飞书提醒","process_name":"Feishu.exe",'
                + '"pid":4321.5,"decision":"dismiss","terminated":false}\n',
                encoding="utf-8",
            )
            store = ActivityLogStore(path)

            entries = store.read_recent(limit=5)

            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].pid, 1234)
            self.assertEqual(store.last_skipped_rows, 1)

    def test_read_recent_accepts_jsonl_rows_with_string_integer_values(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            path.write_text(
                '{"timestamp":"2026-04-21T18:00:00","rule_id":"rule-1",'
                + '"rule_name":"飞书提醒","process_name":"Feishu.exe",'
                + '"pid":"1234","decision":"continue","terminated":false,'
                + '"duration_seconds":"60"}\n',
                encoding="utf-8",
            )
            store = ActivityLogStore(path)

            entries = store.read_recent(limit=5)

            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].pid, 1234)
            self.assertEqual(entries[0].duration_seconds, 60)
            self.assertEqual(store.last_skipped_rows, 0)

    def test_read_recent_skips_jsonl_rows_with_boolean_numeric_values(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            valid_entry = LogEntry(
                timestamp="2026-04-21T18:00:00",
                rule_id="rule-1",
                rule_name="飞书提醒",
                process_name="Feishu.exe",
                process_path="D:/Feishu/Feishu.exe",
                pid=1234,
                decision="dismiss",
                terminated=True,
            )
            path.write_text(
                json.dumps(valid_entry.to_dict(), ensure_ascii=False)
                + "\n"
                + '{"timestamp":"2026-04-21T18:01:00","rule_id":"rule-1",'
                + '"rule_name":"飞书提醒","process_name":"Feishu.exe",'
                + '"pid":true,"decision":"continue","duration_seconds":true}\n',
                encoding="utf-8",
            )
            store = ActivityLogStore(path)

            entries = store.read_recent(limit=5)

            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].pid, 1234)
            self.assertEqual(store.last_skipped_rows, 1)

    def test_read_recent_skips_jsonl_rows_with_string_boolean_values(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            valid_entry = LogEntry(
                timestamp="2026-04-21T18:00:00",
                rule_id="rule-1",
                rule_name="飞书提醒",
                process_name="Feishu.exe",
                process_path="D:/Feishu/Feishu.exe",
                pid=1234,
                decision="dismiss",
                terminated=False,
            )
            path.write_text(
                json.dumps(valid_entry.to_dict(), ensure_ascii=False)
                + "\n"
                + '{"timestamp":"2026-04-21T18:01:00","rule_id":"rule-1",'
                + '"rule_name":"飞书提醒","process_name":"Feishu.exe",'
                + '"pid":4321,"decision":"dismiss","terminated":"false"}\n',
                encoding="utf-8",
            )
            store = ActivityLogStore(path)

            entries = store.read_recent(limit=5)

            self.assertEqual(len(entries), 1)
            self.assertFalse(entries[0].terminated)
            self.assertEqual(store.last_skipped_rows, 1)

    def test_read_recent_skips_jsonl_rows_with_negative_duration_seconds(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            valid_entry = LogEntry(
                timestamp="2026-04-21T18:00:00",
                rule_id="rule-1",
                rule_name="飞书提醒",
                process_name="Feishu.exe",
                process_path="D:/Feishu/Feishu.exe",
                pid=1234,
                decision="continue",
                terminated=False,
                duration_seconds=30,
            )
            path.write_text(
                json.dumps(valid_entry.to_dict(), ensure_ascii=False)
                + "\n"
                + '{"timestamp":"2026-04-21T18:01:00","rule_id":"rule-1",'
                + '"rule_name":"飞书提醒","process_name":"Feishu.exe",'
                + '"pid":4321,"decision":"continue","terminated":false,'
                + '"duration_seconds":-120}\n',
                encoding="utf-8",
            )
            store = ActivityLogStore(path)

            entries = store.read_recent(limit=5)

            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].duration_seconds, 30)
            self.assertEqual(store.last_skipped_rows, 1)

    def test_read_recent_skips_jsonl_rows_with_unknown_decision(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            valid_entry = LogEntry(
                timestamp="2026-04-21T18:00:00",
                rule_id="rule-1",
                rule_name="飞书提醒",
                process_name="Feishu.exe",
                process_path="D:/Feishu/Feishu.exe",
                pid=1234,
                decision="dismiss",
                terminated=True,
            )
            path.write_text(
                json.dumps(valid_entry.to_dict(), ensure_ascii=False)
                + "\n"
                + '{"timestamp":"2026-04-21T18:01:00","rule_id":"rule-1",'
                + '"rule_name":"飞书提醒","process_name":"Feishu.exe",'
                + '"pid":4321,"decision":"maybe","terminated":false}\n',
                encoding="utf-8",
            )
            store = ActivityLogStore(path)

            entries = store.read_recent(limit=5)

            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].decision, "dismiss")
            self.assertEqual(store.last_skipped_rows, 1)

    def test_read_recent_trims_jsonl_decision(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            path.write_text(
                '{"timestamp":"2026-04-21T18:00:00","rule_id":"rule-1",'
                + '"rule_name":"飞书提醒","process_name":"Feishu.exe",'
                + '"pid":1234,"decision":" continue ","terminated":false}\n',
                encoding="utf-8",
            )
            store = ActivityLogStore(path)

            entries = store.read_recent(limit=5)

            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].decision, "continue")
            self.assertEqual(store.last_skipped_rows, 0)

    def test_read_recent_skips_jsonl_rows_with_invalid_timestamp(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            valid_entry = LogEntry(
                timestamp="2026-04-21T18:00:00",
                rule_id="rule-1",
                rule_name="飞书提醒",
                process_name="Feishu.exe",
                process_path="D:/Feishu/Feishu.exe",
                pid=1234,
                decision="dismiss",
                terminated=True,
            )
            path.write_text(
                json.dumps(valid_entry.to_dict(), ensure_ascii=False)
                + "\n"
                + '{"timestamp":"not-a-date","rule_id":"rule-1",'
                + '"rule_name":"飞书提醒","process_name":"Feishu.exe",'
                + '"pid":4321,"decision":"continue","terminated":false}\n',
                encoding="utf-8",
            )
            store = ActivityLogStore(path)

            entries = store.read_recent(limit=5)

            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].timestamp, "2026-04-21T18:00:00")
            self.assertEqual(store.last_skipped_rows, 1)

    def test_read_recent_skips_jsonl_rows_with_invalid_usage_window(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            valid_entry = LogEntry(
                timestamp="2026-04-21T18:00:00",
                rule_id="rule-1",
                rule_name="飞书提醒",
                process_name="Feishu.exe",
                process_path="D:/Feishu/Feishu.exe",
                pid=1234,
                decision="continue",
                terminated=False,
                usage_started_at="2026-04-21T18:00:05",
                usage_ended_at="2026-04-21T18:01:05",
                duration_seconds=60,
            )
            path.write_text(
                json.dumps(valid_entry.to_dict(), ensure_ascii=False)
                + "\n"
                + '{"timestamp":"2026-04-21T18:02:00","rule_id":"rule-1",'
                + '"rule_name":"飞书提醒","process_name":"Feishu.exe",'
                + '"pid":4321,"decision":"continue","terminated":false,'
                + '"usage_started_at":"2026-04-21T18:02:05"}\n'
                + '{"timestamp":"2026-04-21T18:03:00","rule_id":"rule-1",'
                + '"rule_name":"飞书提醒","process_name":"Feishu.exe",'
                + '"pid":4322,"decision":"continue","terminated":false,'
                + '"usage_started_at":"2026-04-21T18:03:05",'
                + '"usage_ended_at":"not-a-date"}\n'
                + '{"timestamp":"2026-04-21T18:04:00","rule_id":"rule-1",'
                + '"rule_name":"飞书提醒","process_name":"Feishu.exe",'
                + '"pid":4323,"decision":"continue","terminated":false,'
                + '"usage_started_at":"2026-04-21T18:04:05",'
                + '"usage_ended_at":"2026-04-21T18:04:05"}\n',
                encoding="utf-8",
            )
            store = ActivityLogStore(path)

            entries = store.read_recent(limit=5)

            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].pid, 1234)
            self.assertEqual(entries[0].duration_seconds, 60)
            self.assertEqual(store.last_skipped_rows, 3)

    def test_read_recent_trims_jsonl_datetime_fields(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            path.write_text(
                '{"timestamp":" 2026-04-21T18:00:00 ","rule_id":"rule-1",'
                + '"rule_name":"飞书提醒","process_name":"Feishu.exe",'
                + '"pid":1234,"decision":"continue","terminated":false,'
                + '"usage_started_at":" 2026-04-21T18:00:05 ",'
                + '"usage_ended_at":" 2026-04-21T18:01:05 ",'
                + '"duration_seconds":60}\n',
                encoding="utf-8",
            )
            store = ActivityLogStore(path)

            entries = store.read_recent(limit=5)

            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].timestamp, "2026-04-21T18:00:00")
            self.assertEqual(entries[0].usage_started_at, "2026-04-21T18:00:05")
            self.assertEqual(entries[0].usage_ended_at, "2026-04-21T18:01:05")
            self.assertEqual(store.last_skipped_rows, 0)

    def test_read_recent_clears_jsonl_rows_with_unknown_session_outcome(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            path.write_text(
                '{"timestamp":"2026-04-21T18:00:00","rule_id":"rule-1",'
                + '"rule_name":"飞书提醒","process_name":"Feishu.exe",'
                + '"pid":1234,"decision":"continue","terminated":false,'
                + '"session_outcome":"未知复盘"}\n',
                encoding="utf-8",
            )
            store = ActivityLogStore(path)

            entries = store.read_recent(limit=5)

            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].session_outcome, "")
            self.assertEqual(store.last_skipped_rows, 0)

    def test_read_recent_clears_jsonl_rows_with_unknown_intention_category(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            path.write_text(
                '{"timestamp":"2026-04-21T18:00:00","rule_id":"rule-1",'
                + '"rule_name":"飞书提醒","process_name":"Feishu.exe",'
                + '"pid":1234,"decision":"continue","terminated":false,'
                + '"intention":"处理旧任务","intention_category":"旧类别"}\n',
                encoding="utf-8",
            )
            store = ActivityLogStore(path)

            entries = store.read_recent(limit=5)

            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].intention, "处理旧任务")
            self.assertEqual(entries[0].intention_category, "")
            self.assertEqual(store.last_skipped_rows, 0)

    def test_read_recent_trims_jsonl_enum_text_fields(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            path.write_text(
                '{"timestamp":"2026-04-21T18:00:00","rule_id":"rule-1",'
                + '"rule_name":"飞书提醒","process_name":"Feishu.exe",'
                + '"pid":1234,"decision":"continue","terminated":false,'
                + '"intention_category":" 回复消息 ",'
                + '"session_outcome":" 完成了 "}\n',
                encoding="utf-8",
            )
            store = ActivityLogStore(path)

            entries = store.read_recent(limit=5)

            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].intention_category, "回复消息")
            self.assertEqual(entries[0].session_outcome, "完成了")
            self.assertEqual(store.last_skipped_rows, 0)

    def test_read_recent_reports_file_read_error_without_crashing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            path.write_text("", encoding="utf-8")
            store = ActivityLogStore(path)

            with patch.object(Path, "open", side_effect=OSError("locked")):
                entries = store.read_recent()

            self.assertEqual(entries, [])
            self.assertEqual(store.last_read_error, "locked")

    def test_read_recent_skips_invalid_utf8_rows_without_crashing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            path.write_bytes(
                b'{"timestamp":"2026-04-21T18:00:00","rule_id":"rule-1",'
                b'"rule_name":"Feishu","process_name":"Feishu.exe","pid":1,'
                b'"decision":"dismiss"}\n'
                b"\xe4"
            )
            store = ActivityLogStore(path)

            entries = store.read_recent()

            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].rule_id, "rule-1")
            self.assertEqual(store.last_skipped_rows, 1)
            self.assertEqual(store.last_read_error, "")

    def test_append_uses_lock_to_guard_file_write(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = ActivityLogStore(Path(temp_dir) / "interventions.jsonl")
            lock = RecordingLock()
            store._lock = lock

            store.append(
                LogEntry(
                    timestamp="2026-04-21T18:00:00",
                    rule_id="rule-1",
                    rule_name="飞书提醒",
                    process_name="Feishu.exe",
                    process_path="D:/Feishu/Feishu.exe",
                    pid=1,
                    decision="dismiss",
                    terminated=False,
                )
            )

            self.assertTrue(lock.entered)

    def test_append_records_write_error_and_reraises(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = ActivityLogStore(Path(temp_dir) / "interventions.jsonl")

            with patch.object(Path, "open", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    store.append(
                        LogEntry(
                            timestamp="2026-04-21T18:00:00",
                            rule_id="rule-1",
                            rule_name="飞书提醒",
                            process_name="Feishu.exe",
                            process_path="D:/Feishu/Feishu.exe",
                            pid=1,
                            decision="dismiss",
                            terminated=False,
                        )
                    )

            self.assertEqual(store.last_write_error, "disk full")
            self.assertEqual(store.write_error_count, 1)

    def test_append_records_serialization_error_and_reraises(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = ActivityLogStore(Path(temp_dir) / "interventions.jsonl")

            with self.assertRaises(TypeError):
                store.append(UnserializableEntry())

            self.assertIn("not JSON serializable", store.last_write_error)
            self.assertEqual(store.write_error_count, 1)

    def test_append_clears_stale_write_error_after_success(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = ActivityLogStore(Path(temp_dir) / "interventions.jsonl")

            with patch.object(Path, "open", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    store.append(
                        LogEntry(
                            timestamp="2026-04-21T18:00:00",
                            rule_id="rule-1",
                            rule_name="飞书提醒",
                            process_name="Feishu.exe",
                            process_path="D:/Feishu/Feishu.exe",
                            pid=1,
                            decision="dismiss",
                            terminated=False,
                        )
                    )

            store.append(
                LogEntry(
                    timestamp="2026-04-21T18:01:00",
                    rule_id="rule-1",
                    rule_name="飞书提醒",
                    process_name="Feishu.exe",
                    process_path="D:/Feishu/Feishu.exe",
                    pid=2,
                    decision="dismiss",
                    terminated=False,
                )
            )

            self.assertEqual(store.last_write_error, "")
            self.assertEqual(store.write_error_count, 1)

    def test_read_recent_uses_lock_to_guard_file_read(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            path.write_text("", encoding="utf-8")
            store = ActivityLogStore(path)
            lock = RecordingLock()
            store._lock = lock

            store.read_recent()

            self.assertTrue(lock.entered)

    def test_append_serializes_concurrent_writes_as_complete_jsonl_rows(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            store = ActivityLogStore(path)

            threads = [
                threading.Thread(
                    target=store.append,
                    args=(
                        LogEntry(
                            timestamp=f"2026-04-21T18:{index:02d}:00",
                            rule_id=f"rule-{index}",
                            rule_name="飞书提醒",
                            process_name="Feishu.exe",
                            process_path="D:/Feishu/Feishu.exe",
                            pid=index,
                            decision="dismiss",
                            terminated=False,
                            intention=f"第 {index} 条",
                            intention_category="看通知",
                        ),
                    ),
                )
                for index in range(20)
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()

            rows = [
                json.loads(line)
                for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]

            self.assertEqual(len(rows), 20)
            self.assertEqual({row["pid"] for row in rows}, set(range(20)))
            self.assertEqual({row["intention"] for row in rows}, {f"第 {index} 条" for index in range(20)})

    def test_summarize_reports_skipped_corrupt_rows(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            valid_entry = LogEntry(
                timestamp="2026-04-21T18:00:00",
                rule_id="rule-1",
                rule_name="飞书提醒",
                process_name="Feishu.exe",
                process_path="D:/Feishu/Feishu.exe",
                pid=1234,
                decision="dismiss",
                terminated=True,
                intention="先看一下",
                intention_category="看通知",
            )
            path.write_text(
                json.dumps(valid_entry.to_dict(), ensure_ascii=False)
                + "\n"
                + "not-json\n",
                encoding="utf-8",
            )
            store = ActivityLogStore(path)

            summary = store.summarize()

            self.assertEqual(summary["total"], 1)
            self.assertEqual(summary["skipped_rows"], 1)

    def test_summarize_reports_read_error(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "interventions.jsonl"
            path.write_text("", encoding="utf-8")
            store = ActivityLogStore(path)

            with patch.object(Path, "open", side_effect=OSError("locked")):
                summary = store.summarize()

            self.assertEqual(summary["total"], 0)
            self.assertEqual(summary["read_error"], "locked")

    def test_summarize_reports_write_error(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = ActivityLogStore(Path(temp_dir) / "interventions.jsonl")

            with patch.object(Path, "open", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    store.append(
                        LogEntry(
                            timestamp="2026-04-21T18:00:00",
                            rule_id="rule-1",
                            rule_name="飞书提醒",
                            process_name="Feishu.exe",
                            process_path="D:/Feishu/Feishu.exe",
                            pid=1,
                            decision="dismiss",
                            terminated=False,
                        )
                    )

            summary = store.summarize()

            self.assertEqual(summary["write_error"], "disk full")
            self.assertEqual(summary["write_error_count"], 1)

    def test_summarize_returns_top_categories_targets_and_impulse_opens(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = ActivityLogStore(Path(temp_dir) / "interventions.jsonl")
            entries = [
                LogEntry(
                    timestamp="2026-04-21T18:00:00",
                    rule_id="rule-1",
                    rule_name="微信",
                    process_name="WeChat.exe",
                    process_path="C:/WeChat.exe",
                    pid=1,
                    decision="continue",
                    terminated=False,
                    intention="回客户",
                    intention_category="回复消息",
                    session_outcome="完成了",
                    duration_seconds=120,
                ),
                LogEntry(
                    timestamp="2026-04-21T18:05:00",
                    rule_id="rule-1",
                    rule_name="微信",
                    process_name="WeChat.exe",
                    process_path="C:/WeChat.exe",
                    pid=2,
                    decision="dismiss",
                    terminated=True,
                    intention="看一眼",
                    intention_category="看通知",
                ),
                LogEntry(
                    timestamp="2026-04-21T18:10:00",
                    rule_id="rule-2",
                    rule_name="小红书",
                    process_name="XHS.exe",
                    process_path="C:/XHS.exe",
                    pid=3,
                    decision="dismiss",
                    terminated=True,
                    intention="随便刷刷",
                    intention_category="随便看看",
                ),
                LogEntry(
                    timestamp="2026-04-21T18:15:00",
                    rule_id="rule-2",
                    rule_name="小红书",
                    process_name="XHS.exe",
                    process_path="C:/XHS.exe",
                    pid=4,
                    decision="continue",
                    terminated=False,
                    intention="摸鱼",
                    intention_category="无聊/拖延",
                    session_outcome="跑偏了",
                    duration_seconds=15,
                ),
                LogEntry(
                    timestamp="2026-04-21T18:20:00",
                    rule_id="rule-3",
                    rule_name="浏览器",
                    process_name="Chrome.exe",
                    process_path="C:/Chrome.exe",
                    pid=5,
                    decision="continue",
                    terminated=False,
                    intention="查资料",
                    session_outcome="没必要打开",
                ),
            ]
            for entry in entries:
                store.append(entry)

            with patch("two_second.activity_log.datetime") as fake_datetime:
                fake_datetime.now.return_value = datetime(2026, 4, 21, 20, 0, 0)
                fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
                summary = store.summarize()

            self.assertEqual(summary["total"], 5)
            self.assertEqual(summary["continue"], 3)
            self.assertEqual(summary["dismiss"], 2)
            self.assertEqual(summary["tracked_seconds"], 135)
            self.assertEqual(summary["impulse_opens"], 2)
            self.assertEqual(summary["today_total"], 5)
            self.assertEqual(summary["today_continue"], 3)
            self.assertEqual(summary["today_dismiss"], 2)
            self.assertEqual(summary["today_tracked_seconds"], 135)
            self.assertEqual(summary["today_impulse_opens"], 2)
            self.assertEqual(summary["today_balance_score"], 60)
            self.assertEqual(summary["review_completed"], 1)
            self.assertEqual(summary["review_drifted"], 1)
            self.assertEqual(summary["review_unnecessary"], 1)
            self.assertEqual(
                summary["top_categories"],
                [
                    {"category": "回复消息", "count": 1},
                    {"category": "看通知", "count": 1},
                    {"category": "随便看看", "count": 1},
                ],
            )
            self.assertEqual(
                summary["top_targets"],
                [
                    {"target": "微信", "count": 2},
                    {"target": "小红书", "count": 2},
                    {"target": "浏览器", "count": 1},
                ],
            )
            self.assertEqual(
                summary["target_effectiveness"],
                [
                    {
                        "target": "小红书",
                        "total": 2,
                        "continue": 1,
                        "dismiss": 1,
                        "continue_rate": 50,
                        "dismiss_rate": 50,
                        "average_duration_seconds": 15,
                    },
                    {
                        "target": "微信",
                        "total": 2,
                        "continue": 1,
                        "dismiss": 1,
                        "continue_rate": 50,
                        "dismiss_rate": 50,
                        "average_duration_seconds": 120,
                    },
                    {
                        "target": "浏览器",
                        "total": 1,
                        "continue": 1,
                        "dismiss": 0,
                        "continue_rate": 100,
                        "dismiss_rate": 0,
                        "average_duration_seconds": 0,
                    },
                ],
            )
            self.assertEqual(
                summary["high_risk_hours"],
                [
                    {
                        "label": "18:00-18:59",
                        "total": 5,
                        "continue_rate": 60,
                        "impulse_rate": 40,
                        "tracked_seconds": 135,
                    }
                ],
            )

    def test_summarize_normalizes_whitespace_in_targets(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = ActivityLogStore(Path(temp_dir) / "interventions.jsonl")
            store.append(
                LogEntry(
                    timestamp="2026-04-21T18:00:00",
                    rule_id="rule-1",
                    rule_name="微信",
                    process_name="WeChat.exe",
                    process_path="C:/WeChat.exe",
                    pid=1,
                    decision="dismiss",
                    terminated=True,
                )
            )
            store.append(
                LogEntry(
                    timestamp="2026-04-21T18:05:00",
                    rule_id="rule-1",
                    rule_name=" 微信 ",
                    process_name="WeChat.exe",
                    process_path="C:/WeChat.exe",
                    pid=2,
                    decision="continue",
                    terminated=False,
                    duration_seconds=60,
                )
            )

            summary = store.summarize()

            self.assertEqual(summary["top_targets"], [{"target": "微信", "count": 2}])
            self.assertEqual(
                summary["target_effectiveness"],
                [
                    {
                        "target": "微信",
                        "total": 2,
                        "continue": 1,
                        "dismiss": 1,
                        "continue_rate": 50,
                        "dismiss_rate": 50,
                        "average_duration_seconds": 60,
                    }
                ],
            )

    def test_summarize_uses_uncategorized_fallback_for_legacy_entries(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = ActivityLogStore(Path(temp_dir) / "interventions.jsonl")
            store.append(
                LogEntry(
                    timestamp="2026-04-21T18:20:00",
                    rule_id="rule-3",
                    rule_name="浏览器",
                    process_name="Chrome.exe",
                    process_path="C:/Chrome.exe",
                    pid=5,
                    decision="continue",
                    terminated=False,
                    intention="查资料",
                )
            )

            with patch("two_second.activity_log.datetime") as fake_datetime:
                fake_datetime.now.return_value = datetime(2026, 4, 21, 20, 0, 0)
                fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
                summary = store.summarize()

            self.assertEqual(summary["top_categories"], [{"category": "未分类", "count": 1}])
            self.assertEqual(summary["impulse_opens"], 0)
            self.assertEqual(summary["today_total"], 1)
            self.assertEqual(summary["today_tracked_seconds"], 0)

    def test_summarize_filters_today_metrics_by_local_date(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = ActivityLogStore(Path(temp_dir) / "interventions.jsonl")
            store.append(
                LogEntry(
                    timestamp="2026-04-20T23:50:00",
                    rule_id="rule-1",
                    rule_name="微信",
                    process_name="WeChat.exe",
                    process_path="C:/WeChat.exe",
                    pid=1,
                    decision="continue",
                    terminated=False,
                    intention_category="回复消息",
                    duration_seconds=60,
                )
            )
            store.append(
                LogEntry(
                    timestamp="2026-04-21T09:00:00",
                    rule_id="rule-2",
                    rule_name="小红书",
                    process_name="XHS.exe",
                    process_path="C:/XHS.exe",
                    pid=2,
                    decision="dismiss",
                    terminated=True,
                    intention_category="无聊/拖延",
                )
            )

            with patch("two_second.activity_log.datetime") as fake_datetime:
                fake_datetime.now.return_value = datetime(2026, 4, 21, 20, 0, 0)
                fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
                summary = store.summarize()

            self.assertEqual(summary["total"], 2)
            self.assertEqual(summary["today_total"], 1)
            self.assertEqual(summary["today_continue"], 0)
            self.assertEqual(summary["today_dismiss"], 1)
            self.assertEqual(summary["today_tracked_seconds"], 0)
            self.assertEqual(summary["today_impulse_opens"], 1)

    def test_summarize_splits_cross_midnight_continue_session_into_today_bucket(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = ActivityLogStore(Path(temp_dir) / "interventions.jsonl")
            store.append(
                LogEntry(
                    timestamp="2026-04-21T23:59:50",
                    rule_id="rule-1",
                    rule_name="小红书",
                    process_name="XHS.exe",
                    process_path="C:/XHS.exe",
                    pid=1,
                    decision="continue",
                    terminated=False,
                    intention_category="无聊/拖延",
                    usage_started_at="2026-04-21T23:59:55",
                    usage_ended_at="2026-04-22T00:05:05",
                    duration_seconds=310,
                    session_outcome="完成了",
                )
            )

            with patch("two_second.activity_log.datetime") as fake_datetime:
                fake_datetime.now.return_value = datetime(2026, 4, 22, 12, 0, 0)
                fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
                fake_datetime.combine.side_effect = datetime.combine
                summary = store.summarize()

            self.assertEqual(summary["total"], 1)
            self.assertEqual(summary["tracked_seconds"], 310)
            self.assertEqual(summary["today_total"], 1)
            self.assertEqual(summary["today_continue"], 1)
            self.assertEqual(summary["today_dismiss"], 0)
            self.assertEqual(summary["today_tracked_seconds"], 305)
            self.assertEqual(summary["today_impulse_opens"], 1)
            self.assertEqual(summary["today_balance_score"], 28)
            self.assertEqual(summary["target_effectiveness"][0]["average_duration_seconds"], 310)
            self.assertEqual(summary["high_risk_hours"][0]["label"], "23:00-23:59")
            self.assertEqual(summary["review_completed"], 1)

    def test_summarize_high_risk_hours_omits_non_impulse_only_history(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = ActivityLogStore(Path(temp_dir) / "interventions.jsonl")
            store.append(
                LogEntry(
                    timestamp="2026-04-21T09:00:00",
                    rule_id="rule-1",
                    rule_name="飞书",
                    process_name="Feishu.exe",
                    process_path="C:/Feishu.exe",
                    pid=1,
                    decision="continue",
                    terminated=False,
                    intention_category="回复消息",
                    duration_seconds=60,
                )
            )
            store.append(
                LogEntry(
                    timestamp="2026-04-21T09:15:00",
                    rule_id="rule-2",
                    rule_name="浏览器",
                    process_name="Chrome.exe",
                    process_path="C:/Chrome.exe",
                    pid=2,
                    decision="dismiss",
                    terminated=True,
                    intention_category="查资料",
                )
            )

            with patch("two_second.activity_log.datetime") as fake_datetime:
                fake_datetime.now.return_value = datetime(2026, 4, 21, 20, 0, 0)
                fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
                summary = store.summarize()

            self.assertEqual(summary["high_risk_hours"], [])

    def test_summarize_high_risk_hours_rounds_fractional_rates_consistently(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            store = ActivityLogStore(Path(temp_dir) / "interventions.jsonl")
            store.append(
                LogEntry(
                    timestamp="2026-04-21T10:00:00",
                    rule_id="rule-1",
                    rule_name="小红书",
                    process_name="XHS.exe",
                    process_path="C:/XHS.exe",
                    pid=1,
                    decision="dismiss",
                    terminated=True,
                    intention_category="随便看看",
                )
            )
            store.append(
                LogEntry(
                    timestamp="2026-04-21T10:10:00",
                    rule_id="rule-2",
                    rule_name="抖音",
                    process_name="Douyin.exe",
                    process_path="C:/Douyin.exe",
                    pid=2,
                    decision="dismiss",
                    terminated=True,
                    intention_category="无聊/拖延",
                )
            )
            store.append(
                LogEntry(
                    timestamp="2026-04-21T10:20:00",
                    rule_id="rule-3",
                    rule_name="微信",
                    process_name="WeChat.exe",
                    process_path="C:/WeChat.exe",
                    pid=3,
                    decision="continue",
                    terminated=False,
                    intention_category="回复消息",
                    duration_seconds=45,
                )
            )

            with patch("two_second.activity_log.datetime") as fake_datetime:
                fake_datetime.now.return_value = datetime(2026, 4, 21, 20, 0, 0)
                fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
                summary = store.summarize()

            self.assertEqual(
                summary["high_risk_hours"],
                [
                    {
                        "label": "10:00-10:59",
                        "total": 3,
                        "continue_rate": 33,
                        "impulse_rate": 67,
                        "tracked_seconds": 45,
                    }
                ],
            )


if __name__ == "__main__":
    unittest.main()
