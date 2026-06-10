from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from two_second.activity_log import ActivityLogStore
from two_second.engine import InterventionEngine
from two_second.models import (
    Decision,
    InterventionRequest,
    InterventionResponse,
    MonitorEvent,
    MonitorEventKind,
    ProcessInfo,
    Rule,
)
from two_second.monitor import ForegroundWindowMonitor, detect_new_processes


class RecordingGate:
    def __init__(self, response: InterventionResponse, review_outcome: str = "") -> None:
        self.response = response
        self.review_outcome = review_outcome
        self.calls: list[InterventionRequest] = []
        self.review_calls: list[object] = []

    def present(self, request: InterventionRequest) -> InterventionResponse:
        self.calls.append(request)
        return self.response

    def review_session(self, entry: object) -> str:
        self.review_calls.append(entry)
        return self.review_outcome


class FailingGate:
    def __init__(self) -> None:
        self.calls: list[InterventionRequest] = []

    def present(self, request: InterventionRequest) -> InterventionResponse:
        self.calls.append(request)
        raise RuntimeError("overlay failed")

    def review_session(self, entry: object) -> str:
        return ""


class FakeController:
    def __init__(self) -> None:
        self.terminated: list[int] = []

    def terminate(self, process: ProcessInfo) -> bool:
        self.terminated.append(process.pid)
        return True


class RaisingController:
    def terminate(self, process: ProcessInfo) -> bool:
        raise RuntimeError("controller failed")


class RecordingDiagnostics:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, object]]] = []

    def log(self, event: str, **payload: object) -> bool:
        self.events.append((event, payload))
        return True


class EngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.log_store = ActivityLogStore(Path(self.temp_dir.name) / "interventions.jsonl")

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_rule_matching_is_case_insensitive(self) -> None:
        rule = Rule.create(name="Discord", process_name="Discord.exe")
        self.assertTrue(rule.matches("discord.exe", ""))
        self.assertFalse(rule.matches("slack.exe", ""))

    def test_rule_falls_back_to_process_name_when_saved_path_is_stale(self) -> None:
        rule = Rule.create(
            name="Feishu",
            process_name="Feishu.exe",
            process_path="D:/Feishu/Feishu.exe",
        )
        self.assertTrue(rule.matches("Feishu.exe", "D:\\Feishu\\app\\Feishu.exe"))
        self.assertFalse(rule.matches("Slack.exe", "D:\\Feishu\\app\\Feishu.exe"))

    def test_rule_path_match_accepts_windows_extended_path_prefix(self) -> None:
        rule = Rule.create(
            name="Feishu",
            process_name="",
            process_path="C:/Apps/Feishu/Feishu.exe",
        )

        self.assertTrue(rule.matches("", r"\\?\C:\Apps\Feishu\Feishu.exe"))

    def test_engine_logs_and_terminates_dismissed_process(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.DISMISS,
                intention="Check one status",
                intention_category="看通知",
            )
        )
        controller = FakeController()
        engine = InterventionEngine(gate=gate, log_store=self.log_store, process_controller=controller)
        engine.update_rules([Rule.create(name="Notepad", process_name="notepad.exe", cooldown_seconds=999)])

        event = MonitorEvent(
            kind=MonitorEventKind.FOREGROUND,
            process=ProcessInfo(pid=42, name="notepad.exe"),
            occurred_at=datetime(2026, 4, 21, 10, 0, 0),
        )
        entries = engine.handle_event(event)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].decision, "dismiss")
        self.assertEqual(entries[0].intention, "Check one status")
        self.assertEqual(entries[0].intention_category, "看通知")
        self.assertEqual(gate.review_calls, [])
        self.assertEqual(controller.terminated, [42])

        second_entries = engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=43, name="notepad.exe"),
                occurred_at=datetime(2026, 4, 21, 10, 0, 10),
            )
        )
        self.assertEqual(second_entries, [])

    def test_engine_records_dismiss_when_process_controller_raises(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.DISMISS,
                intention="Check one status",
                intention_category="看通知",
            )
        )
        diagnostics = RecordingDiagnostics()
        rule = Rule.create(name="Notepad", process_name="notepad.exe", cooldown_seconds=999)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 9, 0, 0)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine = InterventionEngine(
                gate=gate,
                log_store=self.log_store,
                process_controller=RaisingController(),
                diagnostics=diagnostics,
            )
        engine.update_rules([rule])

        entries = engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=42, name="notepad.exe"),
                occurred_at=datetime(2026, 4, 21, 10, 0, 0),
            )
        )

        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].decision, "dismiss")
        self.assertFalse(entries[0].terminated)
        self.assertEqual(self.log_store.read_recent()[0].terminated, False)
        self.assertIn(
            (
                "process_terminate_failed",
                {
                    "rule_id": rule.id,
                    "rule_name": "Notepad",
                    "pid": 42,
                    "process_name": "notepad.exe",
                    "reason": "controller failed",
                },
            ),
            diagnostics.events,
        )

        retry_entries = engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=43, name="notepad.exe"),
                occurred_at=datetime(2026, 4, 21, 10, 0, 10),
            )
        )
        self.assertEqual(retry_entries, [])

    def test_engine_records_intention_and_duration_when_session_ends(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.CONTINUE,
                intention="Reply to one message",
                intention_category="回复消息",
            ),
            review_outcome="完成了",
        )
        controller = FakeController()
        engine = InterventionEngine(gate=gate, log_store=self.log_store, process_controller=controller)
        engine.update_rules([Rule.create(name="Feishu", process_name="Feishu.exe", cooldown_seconds=0)])

        start = datetime(2026, 4, 21, 11, 0, 0)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = start + timedelta(seconds=5)
            first_entries = engine.handle_event(
                MonitorEvent(
                    kind=MonitorEventKind.FOREGROUND,
                    process=ProcessInfo(pid=100, name="Feishu.exe", exe_path="D:\\Feishu\\app\\Feishu.exe"),
                    occurred_at=start,
                )
            )
        self.assertEqual(first_entries, [])
        self.assertIsNotNone(engine.active_session)
        self.assertEqual(engine.active_session.intention, "Reply to one message")
        self.assertEqual(engine.active_session.intention_category, "回复消息")

        end = start + timedelta(seconds=95)
        second_entries = engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=200, name="Code.exe", exe_path="C:\\Code.exe"),
                occurred_at=end,
            )
        )
        self.assertEqual(len(second_entries), 1)
        session_entry = second_entries[0]
        self.assertEqual(session_entry.decision, "continue")
        self.assertEqual(session_entry.intention, "Reply to one message")
        self.assertEqual(session_entry.intention_category, "回复消息")
        self.assertEqual(session_entry.session_outcome, "完成了")
        self.assertEqual(session_entry.duration_seconds, 90)
        self.assertEqual(session_entry.usage_started_at, "2026-04-21T11:00:05")
        self.assertEqual(session_entry.usage_ended_at, "2026-04-21T11:01:35")
        self.assertEqual(len(gate.review_calls), 1)
        self.assertIsNone(engine.active_session)

    def test_engine_finalize_active_session_records_duration_on_shutdown_without_review(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.CONTINUE,
                intention="Reply to one message",
                intention_category="回复消息",
            ),
            review_outcome="完成了",
        )
        engine = InterventionEngine(
            gate=gate,
            log_store=self.log_store,
            process_controller=FakeController(),
        )
        engine.update_rules([Rule.create(name="Feishu", process_name="Feishu.exe", cooldown_seconds=0)])

        start = datetime(2026, 4, 21, 11, 0, 0)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = start + timedelta(seconds=5)
            engine.handle_event(
                MonitorEvent(
                    kind=MonitorEventKind.FOREGROUND,
                    process=ProcessInfo(pid=100, name="Feishu.exe"),
                    occurred_at=start,
                )
            )

        entries = engine.finalize_active_session(start + timedelta(seconds=65))

        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].decision, "continue")
        self.assertEqual(entries[0].duration_seconds, 60)
        self.assertEqual(entries[0].session_outcome, "")
        self.assertEqual(gate.review_calls, [])
        self.assertIsNone(engine.active_session)
        self.assertEqual(self.log_store.read_recent()[0].duration_seconds, 60)

    def test_engine_keeps_active_session_when_completion_log_append_fails(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.CONTINUE,
                intention="Reply to one message",
                intention_category="回复消息",
            ),
            review_outcome="完成了",
        )
        rule = Rule.create(name="Feishu", process_name="Feishu.exe", cooldown_seconds=999)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 11, 0, 5)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine = InterventionEngine(
                gate=gate,
                log_store=self.log_store,
                process_controller=FakeController(),
            )
        engine.update_rules([rule])
        start = datetime(2026, 4, 21, 11, 0, 0)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = start + timedelta(seconds=5)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine.handle_event(
                MonitorEvent(
                    kind=MonitorEventKind.FOREGROUND,
                    process=ProcessInfo(pid=100, name="Feishu.exe"),
                    occurred_at=start,
                )
            )

        with patch.object(self.log_store, "append", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                engine.handle_event(
                    MonitorEvent(
                        kind=MonitorEventKind.FOREGROUND,
                        process=ProcessInfo(pid=200, name="Code.exe"),
                        occurred_at=start + timedelta(seconds=95),
                    )
                )

        self.assertIsNotNone(engine.active_session)
        assert engine.active_session is not None
        self.assertEqual(engine.active_session.process.pid, 100)
        self.assertEqual(self.log_store.read_recent(), [])

        retry_entries = engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=201, name="Code.exe"),
                occurred_at=start + timedelta(seconds=125),
            )
        )

        self.assertEqual(len(retry_entries), 1)
        self.assertEqual(retry_entries[0].decision, "continue")
        self.assertEqual(retry_entries[0].duration_seconds, 90)
        self.assertIsNone(engine.active_session)

    def test_engine_finalize_after_failed_session_end_uses_original_foreground_switch_time(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.CONTINUE,
                intention="Reply to one message",
                intention_category="回复消息",
            )
        )
        rule = Rule.create(name="Feishu", process_name="Feishu.exe", cooldown_seconds=999)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 11, 0, 5)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine = InterventionEngine(
                gate=gate,
                log_store=self.log_store,
                process_controller=FakeController(),
            )
        engine.update_rules([rule])
        start = datetime(2026, 4, 21, 11, 0, 0)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = start + timedelta(seconds=5)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine.handle_event(
                MonitorEvent(
                    kind=MonitorEventKind.FOREGROUND,
                    process=ProcessInfo(pid=100, name="Feishu.exe"),
                    occurred_at=start,
                )
            )

        switched_at = start + timedelta(seconds=95)
        with patch.object(self.log_store, "append", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                engine.handle_event(
                    MonitorEvent(
                        kind=MonitorEventKind.FOREGROUND,
                        process=ProcessInfo(pid=200, name="Code.exe"),
                        occurred_at=switched_at,
                    )
                )

        close_entries = engine.finalize_active_session(start + timedelta(seconds=300))

        self.assertEqual(len(close_entries), 1)
        self.assertEqual(close_entries[0].usage_ended_at, switched_at.isoformat(timespec="seconds"))
        self.assertEqual(close_entries[0].duration_seconds, 90)
        self.assertIsNone(engine.active_session)

    def test_engine_finalize_pending_reviewed_session_entry_does_not_review_twice(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.CONTINUE,
                intention="Reply to one message",
                intention_category="回复消息",
            ),
            review_outcome="完成了",
        )
        rule = Rule.create(name="Feishu", process_name="Feishu.exe", cooldown_seconds=0)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 11, 0, 5)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine = InterventionEngine(
                gate=gate,
                log_store=self.log_store,
                process_controller=FakeController(),
            )
        engine.update_rules([rule])
        start = datetime(2026, 4, 21, 11, 0, 0)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = start + timedelta(seconds=5)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine.handle_event(
                MonitorEvent(
                    kind=MonitorEventKind.FOREGROUND,
                    process=ProcessInfo(pid=100, name="Feishu.exe"),
                    occurred_at=start,
                )
            )

        switched_at = start + timedelta(seconds=95)
        with patch.object(self.log_store, "append", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                engine.handle_event(
                    MonitorEvent(
                        kind=MonitorEventKind.FOREGROUND,
                        process=ProcessInfo(pid=200, name="Code.exe"),
                        occurred_at=switched_at,
                    )
                )

        close_entries = engine.finalize_active_session(start + timedelta(seconds=300), review=True)

        self.assertEqual(len(gate.review_calls), 1)
        self.assertEqual(close_entries[0].session_outcome, "完成了")

    def test_engine_retry_pending_reviewed_session_event_does_not_review_twice(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.CONTINUE,
                intention="Reply to one message",
                intention_category="回复消息",
            ),
            review_outcome="完成了",
        )
        rule = Rule.create(name="Feishu", process_name="Feishu.exe", cooldown_seconds=0)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 11, 0, 5)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine = InterventionEngine(
                gate=gate,
                log_store=self.log_store,
                process_controller=FakeController(),
            )
        engine.update_rules([rule])
        start = datetime(2026, 4, 21, 11, 0, 0)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = start + timedelta(seconds=5)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine.handle_event(
                MonitorEvent(
                    kind=MonitorEventKind.FOREGROUND,
                    process=ProcessInfo(pid=100, name="Feishu.exe"),
                    occurred_at=start,
                )
            )

        retry_event = MonitorEvent(
            kind=MonitorEventKind.FOREGROUND,
            process=ProcessInfo(pid=200, name="Code.exe"),
            occurred_at=start + timedelta(seconds=95),
        )
        with patch.object(self.log_store, "append", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                engine.handle_event(retry_event)

        retry_entries = engine.handle_event(retry_event)

        self.assertEqual(len(gate.review_calls), 1)
        self.assertEqual(len(retry_entries), 1)
        self.assertEqual(retry_entries[0].session_outcome, "完成了")

    def test_engine_retry_pending_session_then_processes_current_matching_event(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.CONTINUE,
                intention="Reply to one message",
                intention_category="回复消息",
            ),
            review_outcome="完成了",
        )
        feishu_rule = Rule.create(name="Feishu", process_name="Feishu.exe", cooldown_seconds=0)
        code_rule = Rule.create(name="Code", process_name="Code.exe", cooldown_seconds=0)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 11, 0, 5)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine = InterventionEngine(
                gate=gate,
                log_store=self.log_store,
                process_controller=FakeController(),
            )
        engine.update_rules([feishu_rule, code_rule])
        start = datetime(2026, 4, 21, 11, 0, 0)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = start + timedelta(seconds=5)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine.handle_event(
                MonitorEvent(
                    kind=MonitorEventKind.FOREGROUND,
                    process=ProcessInfo(pid=100, name="Feishu.exe"),
                    occurred_at=start,
                )
            )

        retry_event = MonitorEvent(
            kind=MonitorEventKind.FOREGROUND,
            process=ProcessInfo(pid=200, name="Code.exe"),
            occurred_at=start + timedelta(seconds=95),
        )
        with patch.object(self.log_store, "append", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                engine.handle_event(retry_event)

        gate.response = InterventionResponse(
            decision=Decision.DISMISS,
            intention="回到当前任务",
            intention_category="工作/学习",
        )
        retry_entries = engine.handle_event(retry_event)

        self.assertEqual([entry.rule_id for entry in retry_entries], [feishu_rule.id, code_rule.id])
        self.assertEqual([entry.decision for entry in retry_entries], ["continue", "dismiss"])
        self.assertEqual(len(gate.review_calls), 1)
        self.assertEqual(len(gate.calls), 2)

    def test_engine_same_process_foreground_retries_pending_session_entry(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.CONTINUE,
                intention="Reply to one message",
                intention_category="回复消息",
            ),
            review_outcome="完成了",
        )
        rule = Rule.create(name="Feishu", process_name="Feishu.exe", cooldown_seconds=999)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 11, 0, 5)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine = InterventionEngine(
                gate=gate,
                log_store=self.log_store,
                process_controller=FakeController(),
            )
        engine.update_rules([rule])
        start = datetime(2026, 4, 21, 11, 0, 0)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = start + timedelta(seconds=5)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine.handle_event(
                MonitorEvent(
                    kind=MonitorEventKind.FOREGROUND,
                    process=ProcessInfo(pid=100, name="Feishu.exe"),
                    occurred_at=start,
                )
            )

        with patch.object(self.log_store, "append", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                engine.handle_event(
                    MonitorEvent(
                        kind=MonitorEventKind.FOREGROUND,
                        process=ProcessInfo(pid=200, name="Code.exe"),
                        occurred_at=start + timedelta(seconds=95),
                    )
                )

        retry_entries = engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=100, name="Feishu.exe"),
                occurred_at=start + timedelta(seconds=125),
            )
        )

        self.assertEqual(len(retry_entries), 1)
        self.assertEqual(retry_entries[0].decision, "continue")
        self.assertEqual(retry_entries[0].duration_seconds, 90)
        self.assertEqual(retry_entries[0].session_outcome, "完成了")
        self.assertEqual(len(gate.calls), 1)
        self.assertIsNone(engine.active_session)

    def test_engine_ignored_foreground_retries_pending_session_entry(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.CONTINUE,
                intention="Reply to one message",
                intention_category="回复消息",
            ),
            review_outcome="完成了",
        )
        rule = Rule.create(name="Feishu", process_name="Feishu.exe", cooldown_seconds=999)
        ignored_pid = 999
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 11, 0, 5)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine = InterventionEngine(
                gate=gate,
                log_store=self.log_store,
                process_controller=FakeController(),
                ignored_process_ids={ignored_pid},
            )
        engine.update_rules([rule])
        start = datetime(2026, 4, 21, 11, 0, 0)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = start + timedelta(seconds=5)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine.handle_event(
                MonitorEvent(
                    kind=MonitorEventKind.FOREGROUND,
                    process=ProcessInfo(pid=100, name="Feishu.exe"),
                    occurred_at=start,
                )
            )

        with patch.object(self.log_store, "append", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                engine.handle_event(
                    MonitorEvent(
                        kind=MonitorEventKind.FOREGROUND,
                        process=ProcessInfo(pid=200, name="Code.exe"),
                        occurred_at=start + timedelta(seconds=95),
                    )
                )

        retry_entries = engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=ignored_pid, name="two_second.exe"),
                occurred_at=start + timedelta(seconds=125),
            )
        )

        self.assertEqual(len(retry_entries), 1)
        self.assertEqual(retry_entries[0].decision, "continue")
        self.assertEqual(retry_entries[0].duration_seconds, 90)
        self.assertEqual(len(gate.calls), 1)
        self.assertIsNone(engine.active_session)

    def test_engine_pending_session_end_does_not_present_reintervention_before_retry(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.CONTINUE,
                intention="Reply to one message",
                intention_category="回复消息",
            )
        )
        rule = Rule.create(
            name="Feishu",
            process_name="Feishu.exe",
            cooldown_seconds=0,
            reintervention_seconds=60,
        )
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 11, 0, 5)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine = InterventionEngine(
                gate=gate,
                log_store=self.log_store,
                process_controller=FakeController(),
            )
        engine.update_rules([rule])
        start = datetime(2026, 4, 21, 11, 0, 0)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = start + timedelta(seconds=5)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine.handle_event(
                MonitorEvent(
                    kind=MonitorEventKind.FOREGROUND,
                    process=ProcessInfo(pid=100, name="Feishu.exe"),
                    occurred_at=start,
                )
            )

        switched_at = start + timedelta(seconds=95)
        with patch.object(self.log_store, "append", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                engine.handle_event(
                    MonitorEvent(
                        kind=MonitorEventKind.FOREGROUND,
                        process=ProcessInfo(pid=200, name="Code.exe"),
                        occurred_at=switched_at,
                    )
                )

        entries = engine.check_active_session(switched_at + timedelta(seconds=61))

        self.assertEqual(entries, [])
        self.assertEqual(len(gate.calls), 1)

    def test_engine_completion_log_append_failure_snoozes_reintervention_retry(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.CONTINUE,
                intention="Reply to one message",
                intention_category="回复消息",
            )
        )
        rule = Rule.create(
            name="Feishu",
            process_name="Feishu.exe",
            cooldown_seconds=0,
            reintervention_seconds=60,
        )
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 11, 0, 5)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine = InterventionEngine(
                gate=gate,
                log_store=self.log_store,
                process_controller=FakeController(),
            )
        engine.update_rules([rule])
        start = datetime(2026, 4, 21, 11, 0, 0)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = start + timedelta(seconds=5)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine.handle_event(
                MonitorEvent(
                    kind=MonitorEventKind.FOREGROUND,
                    process=ProcessInfo(pid=100, name="Feishu.exe"),
                    occurred_at=start,
                )
            )

        with patch.object(self.log_store, "append", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                engine.handle_event(
                    MonitorEvent(
                        kind=MonitorEventKind.FOREGROUND,
                        process=ProcessInfo(pid=200, name="Code.exe"),
                        occurred_at=start + timedelta(seconds=95),
                    )
                )

        assert engine.active_session is not None
        self.assertEqual(
            engine.active_session.next_reintervention_at,
            start + timedelta(seconds=155),
        )

        retry_too_soon = engine.check_active_session(start + timedelta(seconds=100))

        self.assertEqual(retry_too_soon, [])
        self.assertEqual(len(gate.calls), 1)

    def test_engine_continue_commit_failure_keeps_session_and_avoids_duplicate_prompt_on_retry(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.CONTINUE,
                intention="Reply to one message",
                intention_category="回复消息",
            )
        )
        rule = Rule.create(name="Feishu", process_name="Feishu.exe", cooldown_seconds=0)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 11, 0, 5)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine = InterventionEngine(
                gate=gate,
                log_store=self.log_store,
                process_controller=FakeController(),
            )
        engine.update_rules([rule])
        event = MonitorEvent(
            kind=MonitorEventKind.FOREGROUND,
            process=ProcessInfo(pid=100, name="Feishu.exe"),
            occurred_at=datetime(2026, 4, 21, 11, 0, 0),
        )

        with patch.object(
            engine,
            "_persist_daily_trigger_counts",
            side_effect=[
                None,
                OSError("replace failed"),
            ],
        ):
            with self.assertRaises(OSError):
                engine.handle_event(event)

        self.assertIsNotNone(engine.active_session)
        self.assertEqual(len(gate.calls), 1)

        retry_entries = engine.handle_event(event)

        self.assertEqual(retry_entries, [])
        self.assertEqual(len(gate.calls), 1)

    def test_engine_reintervention_continue_commit_failure_snoozes_retry_prompt(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.CONTINUE,
                intention="Reply to one message",
                intention_category="回复消息",
            )
        )
        rule = Rule.create(
            name="Feishu",
            process_name="Feishu.exe",
            cooldown_seconds=0,
            reintervention_seconds=60,
        )
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 11, 0, 5)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine = InterventionEngine(
                gate=gate,
                log_store=self.log_store,
                process_controller=FakeController(),
            )
        engine.update_rules([rule])
        start = datetime(2026, 4, 21, 11, 0, 0)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = start + timedelta(seconds=5)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine.handle_event(
                MonitorEvent(
                    kind=MonitorEventKind.FOREGROUND,
                    process=ProcessInfo(pid=100, name="Feishu.exe"),
                    occurred_at=start,
                )
            )

        gate.response = InterventionResponse(
            decision=Decision.CONTINUE,
            intention="Continue one more focused reply",
            intention_category="回复消息",
        )
        checked_at = start + timedelta(seconds=65)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = checked_at + timedelta(seconds=1)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            with patch.object(
                engine,
                "_persist_daily_trigger_counts",
                side_effect=[
                    None,
                    OSError("replace failed"),
                ],
            ):
                with self.assertRaises(OSError):
                    engine.check_active_session(checked_at)

        assert engine.active_session is not None
        self.assertEqual(engine.active_session.intention, "Continue one more focused reply")
        self.assertEqual(
            engine.active_session.next_reintervention_at,
            checked_at + timedelta(seconds=61),
        )
        self.assertEqual(len(gate.calls), 2)

        retry_too_soon = engine.check_active_session(checked_at + timedelta(seconds=10))

        self.assertEqual(retry_too_soon, [])
        self.assertEqual(len(gate.calls), 2)

    def test_engine_presents_reintervention_for_long_active_session(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.CONTINUE,
                intention="继续回复这一条",
                intention_category="回复消息",
            )
        )
        engine = InterventionEngine(gate=gate, log_store=self.log_store, process_controller=FakeController())
        engine.update_rules(
            [
                Rule.create(
                    name="Feishu",
                    process_name="Feishu.exe",
                    cooldown_seconds=0,
                    reintervention_seconds=180,
                )
            ]
        )

        start = datetime(2026, 4, 21, 11, 0, 0)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = start
            engine.handle_event(
                MonitorEvent(
                    kind=MonitorEventKind.FOREGROUND,
                    process=ProcessInfo(pid=100, name="Feishu.exe"),
                    occurred_at=start,
                )
            )
        self.assertEqual(len(gate.calls), 1)

        early_entries = engine.check_active_session(start + timedelta(seconds=179))
        self.assertEqual(early_entries, [])
        self.assertEqual(len(gate.calls), 1)

        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = start + timedelta(seconds=181)
            entries = engine.check_active_session(start + timedelta(seconds=180))

        self.assertEqual(entries, [])
        self.assertEqual(len(gate.calls), 2)
        self.assertIsNotNone(engine.active_session)
        assert engine.active_session is not None
        self.assertEqual(engine.active_session.intention, "继续回复这一条")
        self.assertEqual(
            engine.active_session.next_reintervention_at,
            start + timedelta(seconds=361),
        )

    def test_engine_reintervention_dismiss_logs_session_and_dismisses_process(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.CONTINUE,
                intention="回一条消息",
                intention_category="回复消息",
            ),
            review_outcome="完成了",
        )
        controller = FakeController()
        rule = Rule.create(
            name="Feishu",
            process_name="Feishu.exe",
            cooldown_seconds=0,
            reintervention_seconds=60,
        )
        engine = InterventionEngine(gate=gate, log_store=self.log_store, process_controller=controller)
        engine.update_rules([rule])

        start = datetime(2026, 4, 21, 11, 0, 0)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = start
            engine.handle_event(
                MonitorEvent(
                    kind=MonitorEventKind.FOREGROUND,
                    process=ProcessInfo(pid=100, name="Feishu.exe"),
                    occurred_at=start,
                )
            )

        gate.response = InterventionResponse(
            decision=Decision.DISMISS,
            intention="不继续了",
            intention_category="无聊/拖延",
        )
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = start + timedelta(seconds=65)
            entries = engine.check_active_session(start + timedelta(seconds=60))

        self.assertEqual([entry.decision for entry in entries], ["continue", "dismiss"])
        self.assertEqual(entries[0].duration_seconds, 65)
        self.assertEqual(entries[0].session_outcome, "完成了")
        self.assertEqual(entries[1].intention, "不继续了")
        self.assertEqual(controller.terminated, [100])
        self.assertIsNone(engine.active_session)

    def test_engine_reintervention_dismiss_keeps_session_when_session_log_append_fails(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.CONTINUE,
                intention="回一条消息",
                intention_category="回复消息",
            ),
            review_outcome="完成了",
        )
        controller = FakeController()
        rule = Rule.create(
            name="Feishu",
            process_name="Feishu.exe",
            cooldown_seconds=0,
            reintervention_seconds=60,
        )
        engine = InterventionEngine(gate=gate, log_store=self.log_store, process_controller=controller)
        engine.update_rules([rule])

        start = datetime(2026, 4, 21, 11, 0, 0)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = start
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine.handle_event(
                MonitorEvent(
                    kind=MonitorEventKind.FOREGROUND,
                    process=ProcessInfo(pid=100, name="Feishu.exe"),
                    occurred_at=start,
                )
            )

        gate.response = InterventionResponse(
            decision=Decision.DISMISS,
            intention="不继续了",
            intention_category="无聊/拖延",
        )
        with patch.object(self.log_store, "append", side_effect=OSError("disk full")):
            with patch("two_second.engine.datetime") as fake_datetime:
                fake_datetime.now.return_value = start + timedelta(seconds=65)
                fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
                with self.assertRaises(OSError):
                    engine.check_active_session(start + timedelta(seconds=60))

        self.assertIsNotNone(engine.active_session)
        assert engine.active_session is not None
        self.assertEqual(engine.active_session.process.pid, 100)
        self.assertEqual(controller.terminated, [])
        self.assertEqual(self.log_store.read_recent(), [])

    def test_engine_reintervention_dismiss_log_failure_snoozes_retry_prompt(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.CONTINUE,
                intention="回一条消息",
                intention_category="回复消息",
            )
        )
        rule = Rule.create(
            name="Feishu",
            process_name="Feishu.exe",
            cooldown_seconds=0,
            reintervention_seconds=60,
        )
        engine = InterventionEngine(gate=gate, log_store=self.log_store, process_controller=FakeController())
        engine.update_rules([rule])

        start = datetime(2026, 4, 21, 11, 0, 0)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = start
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine.handle_event(
                MonitorEvent(
                    kind=MonitorEventKind.FOREGROUND,
                    process=ProcessInfo(pid=100, name="Feishu.exe"),
                    occurred_at=start,
                )
            )

        gate.response = InterventionResponse(
            decision=Decision.DISMISS,
            intention="不继续了",
            intention_category="无聊/拖延",
        )
        with patch.object(self.log_store, "append", side_effect=OSError("disk full")):
            with patch("two_second.engine.datetime") as fake_datetime:
                fake_datetime.now.return_value = start + timedelta(seconds=65)
                fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
                with self.assertRaises(OSError):
                    engine.check_active_session(start + timedelta(seconds=60))

        assert engine.active_session is not None
        self.assertEqual(
            engine.active_session.next_reintervention_at,
            start + timedelta(seconds=125),
        )

        retry_too_soon = engine.check_active_session(start + timedelta(seconds=61))

        self.assertEqual(retry_too_soon, [])
        self.assertEqual(len(gate.calls), 2)

    def test_engine_skips_rule_during_temporary_exception_window(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.DISMISS,
                intention="",
                intention_category="看通知",
            )
        )
        engine = InterventionEngine(gate=gate, log_store=self.log_store, process_controller=FakeController())
        engine.update_rules(
            [
                Rule.create(
                    name="微信",
                    process_name="WeChat.exe",
                    cooldown_seconds=0,
                    temporary_exception_until="2026-04-21T10:15:00",
                )
            ]
        )

        blocked_entries = engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=88, name="WeChat.exe"),
                occurred_at=datetime(2026, 4, 21, 10, 0, 0),
            )
        )
        allowed_entries = engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=89, name="WeChat.exe"),
                occurred_at=datetime(2026, 4, 21, 10, 20, 0),
            )
        )

        self.assertEqual(blocked_entries, [])
        self.assertEqual(len(allowed_entries), 1)
        self.assertEqual(len(gate.calls), 1)

    def test_engine_skips_rule_outside_active_time_window(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.DISMISS,
                intention="",
                intention_category="看通知",
            )
        )
        engine = InterventionEngine(gate=gate, log_store=self.log_store, process_controller=FakeController())
        engine.update_rules(
            [
                Rule.create(
                    name="微信",
                    process_name="WeChat.exe",
                    cooldown_seconds=0,
                    active_start_time="09:00",
                    active_end_time="18:00",
                )
            ]
        )

        blocked_entries = engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=88, name="WeChat.exe"),
                occurred_at=datetime(2026, 4, 21, 8, 59, 0),
            )
        )
        allowed_entries = engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=89, name="WeChat.exe"),
                occurred_at=datetime(2026, 4, 21, 9, 0, 0),
            )
        )

        self.assertEqual(blocked_entries, [])
        self.assertEqual(len(allowed_entries), 1)
        self.assertEqual(len(gate.calls), 1)

    def test_rule_active_window_supports_cross_midnight(self) -> None:
        rule = Rule.create(
            name="短视频",
            process_name="Douyin.exe",
            active_start_time="22:00",
            active_end_time="07:00",
        )

        self.assertTrue(rule.is_active_at(datetime(2026, 4, 21, 23, 30, 0)))
        self.assertTrue(rule.is_active_at(datetime(2026, 4, 22, 6, 59, 0)))
        self.assertFalse(rule.is_active_at(datetime(2026, 4, 22, 12, 0, 0)))

    def test_engine_auto_dismisses_after_daily_limit_is_exceeded(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.DISMISS,
                intention="第一次先不用",
                intention_category="看通知",
            )
        )
        controller = FakeController()
        engine = InterventionEngine(gate=gate, log_store=self.log_store, process_controller=controller)
        engine.update_rules(
            [
                Rule.create(
                    name="微信",
                    process_name="WeChat.exe",
                    cooldown_seconds=0,
                    daily_limit=1,
                )
            ]
        )

        first_entries = engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=88, name="WeChat.exe"),
                occurred_at=datetime(2026, 4, 21, 10, 0, 0),
            )
        )
        second_entries = engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=89, name="WeChat.exe"),
                occurred_at=datetime(2026, 4, 21, 10, 5, 0),
            )
        )

        self.assertEqual(len(first_entries), 1)
        self.assertEqual(len(second_entries), 1)
        self.assertEqual(second_entries[0].decision, "dismiss")
        self.assertEqual(second_entries[0].intention, "已达到每日上限")
        self.assertEqual(second_entries[0].intention_category, "无聊/拖延")
        self.assertEqual(len(gate.calls), 1)
        self.assertEqual(controller.terminated, [88, 89])

    def test_engine_progressively_increases_delay_for_repeat_triggers_same_day(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.DISMISS,
                intention="",
                intention_category="看通知",
            )
        )
        controller = FakeController()
        rule = Rule.create(name="微信", process_name="WeChat.exe", delay_seconds=8, cooldown_seconds=0)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 8, 55, 0)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine = InterventionEngine(gate=gate, log_store=self.log_store, process_controller=controller)
        engine.update_rules([rule])

        first = MonitorEvent(
            kind=MonitorEventKind.FOREGROUND,
            process=ProcessInfo(pid=1, name="WeChat.exe"),
            occurred_at=datetime(2026, 4, 21, 9, 0, 0),
        )
        second = MonitorEvent(
            kind=MonitorEventKind.FOREGROUND,
            process=ProcessInfo(pid=2, name="WeChat.exe"),
            occurred_at=datetime(2026, 4, 21, 9, 5, 0),
        )
        third = MonitorEvent(
            kind=MonitorEventKind.FOREGROUND,
            process=ProcessInfo(pid=3, name="WeChat.exe"),
            occurred_at=datetime(2026, 4, 21, 9, 10, 0),
        )
        fourth = MonitorEvent(
            kind=MonitorEventKind.FOREGROUND,
            process=ProcessInfo(pid=4, name="WeChat.exe"),
            occurred_at=datetime(2026, 4, 22, 9, 0, 0),
        )

        engine.handle_event(first)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 9, 6, 0)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            restarted_engine = InterventionEngine(
                gate=gate,
                log_store=self.log_store,
                process_controller=controller,
            )
        restarted_engine.update_rules([rule])
        restarted_engine.handle_event(second)
        restarted_engine.handle_event(third)
        restarted_engine.handle_event(fourth)

        self.assertEqual(
            [request.effective_delay_seconds for request in gate.calls],
            [8, 12, 16, 8],
        )
        self.assertEqual(
            [request.trigger_count_today for request in gate.calls],
            [1, 2, 3, 1],
        )

    def test_engine_restores_progressive_delay_after_restart_before_continue_session_ends(self) -> None:
        continue_gate = RecordingGate(
            InterventionResponse(
                decision=Decision.CONTINUE,
                intention="回一条消息",
                intention_category="回复消息",
            )
        )
        rule = Rule.create(name="微信", process_name="WeChat.exe", delay_seconds=8, cooldown_seconds=0)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 9, 0, 5)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            first_engine = InterventionEngine(
                gate=continue_gate,
                log_store=self.log_store,
                process_controller=FakeController(),
            )
        first_engine.update_rules([rule])
        first_engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=10, name="WeChat.exe"),
                occurred_at=datetime(2026, 4, 21, 9, 0, 0),
            )
        )

        restart_gate = RecordingGate(
            InterventionResponse(
                decision=Decision.DISMISS,
                intention="",
                intention_category="看通知",
            )
        )
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 9, 10, 0)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            restarted_engine = InterventionEngine(
                gate=restart_gate,
                log_store=self.log_store,
                process_controller=FakeController(),
            )
        restarted_engine.update_rules([rule])
        restarted_engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=11, name="WeChat.exe"),
                occurred_at=datetime(2026, 4, 21, 9, 10, 0),
            )
        )

        self.assertEqual(continue_gate.calls[0].effective_delay_seconds, 8)
        self.assertEqual(restart_gate.calls[0].effective_delay_seconds, 12)
        self.assertEqual(restart_gate.calls[0].trigger_count_today, 2)

    def test_engine_failed_trigger_state_replace_keeps_previous_state_readable(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.DISMISS,
                intention="",
                intention_category="看通知",
            )
        )
        rule = Rule.create(name="微信", process_name="WeChat.exe", delay_seconds=8, cooldown_seconds=0)
        state_path = Path(self.temp_dir.name) / "trigger_state.json"
        state_path.write_text(
            json.dumps(
                {
                    "date": "2026-04-21",
                    "counts": {rule.id: 1},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 9, 5, 0)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine = InterventionEngine(
                gate=gate,
                log_store=self.log_store,
                process_controller=FakeController(),
            )
        engine.update_rules([rule])

        with patch("two_second.engine.Path.replace", side_effect=OSError("replace failed")):
            with self.assertRaises(OSError):
                engine.handle_event(
                    MonitorEvent(
                        kind=MonitorEventKind.FOREGROUND,
                        process=ProcessInfo(pid=12, name="WeChat.exe"),
                        occurred_at=datetime(2026, 4, 21, 9, 10, 0),
                    )
                )

        self.assertEqual(json.loads(state_path.read_text(encoding="utf-8"))["counts"], {rule.id: 1})
        self.assertEqual(list(state_path.parent.glob("trigger_state.json.*.tmp")), [])

        engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=13, name="WeChat.exe"),
                occurred_at=datetime(2026, 4, 21, 9, 11, 0),
            )
        )

        self.assertEqual(len(gate.calls), 1)
        self.assertEqual(gate.calls[0].trigger_count_today, 2)
        self.assertEqual(gate.calls[0].effective_delay_seconds, 12)

    def test_engine_gate_failure_does_not_commit_trigger_state_count(self) -> None:
        gate = FailingGate()
        rule = Rule.create(name="微信", process_name="WeChat.exe", delay_seconds=8, cooldown_seconds=0)
        state_path = Path(self.temp_dir.name) / "trigger_state.json"
        state_path.write_text(
            json.dumps(
                {
                    "date": "2026-04-21",
                    "counts": {rule.id: 1},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 9, 5, 0)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine = InterventionEngine(
                gate=gate,
                log_store=self.log_store,
                process_controller=FakeController(),
            )
        engine.update_rules([rule])

        with self.assertRaises(RuntimeError):
            engine.handle_event(
                MonitorEvent(
                    kind=MonitorEventKind.FOREGROUND,
                    process=ProcessInfo(pid=12, name="WeChat.exe"),
                    occurred_at=datetime(2026, 4, 21, 9, 10, 0),
                )
            )

        self.assertEqual(len(gate.calls), 1)
        self.assertEqual(gate.calls[0].trigger_count_today, 2)
        persisted = json.loads(state_path.read_text(encoding="utf-8"))
        self.assertEqual(persisted["counts"], {rule.id: 1})
        self.assertEqual(engine._daily_trigger_counts, {rule.id: 1})
        self.assertEqual(self.log_store.read_recent(), [])

        retry_gate = RecordingGate(
            InterventionResponse(
                decision=Decision.DISMISS,
                intention="",
                intention_category="看通知",
            )
        )
        engine._gate = retry_gate
        engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=13, name="WeChat.exe"),
                occurred_at=datetime(2026, 4, 21, 9, 11, 0),
            )
        )

        self.assertEqual(retry_gate.calls[0].trigger_count_today, 2)
        self.assertEqual(json.loads(state_path.read_text(encoding="utf-8"))["counts"], {rule.id: 2})

    def test_engine_ignores_boolean_trigger_state_counts(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.DISMISS,
                intention="",
                intention_category="看通知",
            )
        )
        rule = Rule.create(name="微信", process_name="WeChat.exe", delay_seconds=8, cooldown_seconds=0)
        state_path = Path(self.temp_dir.name) / "trigger_state.json"
        state_path.write_text(
            json.dumps(
                {
                    "date": "2026-04-21",
                    "counts": {rule.id: True},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 9, 5, 0)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine = InterventionEngine(
                gate=gate,
                log_store=self.log_store,
                process_controller=FakeController(),
            )
        engine.update_rules([rule])

        self.assertEqual(engine._daily_trigger_counts, {})

        engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=13, name="WeChat.exe"),
                occurred_at=datetime(2026, 4, 21, 9, 10, 0),
            )
        )

        self.assertEqual(gate.calls[0].trigger_count_today, 1)
        self.assertEqual(gate.calls[0].effective_delay_seconds, 8)
        self.assertEqual(json.loads(state_path.read_text(encoding="utf-8"))["counts"], {rule.id: 1})

    def test_engine_ignores_negative_trigger_state_counts(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.DISMISS,
                intention="",
                intention_category="看通知",
            )
        )
        rule = Rule.create(name="微信", process_name="WeChat.exe", delay_seconds=8, cooldown_seconds=0)
        state_path = Path(self.temp_dir.name) / "trigger_state.json"
        state_path.write_text(
            json.dumps(
                {
                    "date": "2026-04-21",
                    "counts": {rule.id: -1},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 9, 5, 0)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine = InterventionEngine(
                gate=gate,
                log_store=self.log_store,
                process_controller=FakeController(),
            )
        engine.update_rules([rule])

        self.assertEqual(engine._daily_trigger_counts, {})

        engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=13, name="WeChat.exe"),
                occurred_at=datetime(2026, 4, 21, 9, 10, 0),
            )
        )

        self.assertEqual(gate.calls[0].trigger_count_today, 1)
        self.assertEqual(gate.calls[0].effective_delay_seconds, 8)
        self.assertEqual(json.loads(state_path.read_text(encoding="utf-8"))["counts"], {rule.id: 1})

    def test_engine_ignores_nonfinite_trigger_state_counts(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.DISMISS,
                intention="",
                intention_category="看通知",
            )
        )
        rule = Rule.create(name="微信", process_name="WeChat.exe", delay_seconds=8, cooldown_seconds=0)
        state_path = Path(self.temp_dir.name) / "trigger_state.json"
        state_path.write_text(
            """
{
  "date": "2026-04-21",
  "counts": {
    "bad-nan": NaN,
    "bad-positive": Infinity,
    "bad-negative": -Infinity
  }
}
""".strip(),
            encoding="utf-8",
        )

        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 9, 5, 0)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine = InterventionEngine(
                gate=gate,
                log_store=self.log_store,
                process_controller=FakeController(),
            )
        engine.update_rules([rule])

        self.assertEqual(engine._daily_trigger_counts, {})

        engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=13, name="WeChat.exe"),
                occurred_at=datetime(2026, 4, 21, 9, 10, 0),
            )
        )

        self.assertEqual(gate.calls[0].trigger_count_today, 1)
        self.assertEqual(gate.calls[0].effective_delay_seconds, 8)
        self.assertEqual(json.loads(state_path.read_text(encoding="utf-8"))["counts"], {rule.id: 1})

    def test_engine_post_dismiss_commit_failure_keeps_memory_count_and_cooldown(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.DISMISS,
                intention="",
                intention_category="看通知",
            )
        )
        rule = Rule.create(name="微信", process_name="WeChat.exe", delay_seconds=8, cooldown_seconds=999)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 9, 0, 0)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine = InterventionEngine(
                gate=gate,
                log_store=self.log_store,
                process_controller=FakeController(),
            )
        engine.update_rules([rule])

        call_count = 0
        original_persist = InterventionEngine._persist_daily_trigger_counts

        def fail_second_persist(self_engine, trigger_date, counts, *, pending_counts=None):
            nonlocal call_count
            call_count += 1
            if call_count == 2:
                raise OSError("replace failed")
            return original_persist(
                self_engine,
                trigger_date,
                counts,
                pending_counts=pending_counts,
            )

        with patch.object(InterventionEngine, "_persist_daily_trigger_counts", fail_second_persist):
            with self.assertRaises(OSError):
                engine.handle_event(
                    MonitorEvent(
                        kind=MonitorEventKind.FOREGROUND,
                        process=ProcessInfo(pid=12, name="WeChat.exe"),
                        occurred_at=datetime(2026, 4, 21, 9, 10, 0),
                    )
                )

        self.assertEqual(engine._daily_trigger_counts, {rule.id: 1})
        self.assertEqual(len(self.log_store.read_recent()), 1)
        self.assertEqual(len(gate.calls), 1)

        retry_entries = engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=13, name="WeChat.exe"),
                occurred_at=datetime(2026, 4, 21, 9, 10, 10),
            )
        )

        self.assertEqual(retry_entries, [])
        self.assertEqual(len(gate.calls), 1)

    def test_engine_log_append_failure_after_dismiss_side_effect_keeps_memory_count_and_cooldown(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.DISMISS,
                intention="",
                intention_category="看通知",
            )
        )
        controller = FakeController()
        rule = Rule.create(name="微信", process_name="WeChat.exe", delay_seconds=8, cooldown_seconds=999)
        state_path = Path(self.temp_dir.name) / "trigger_state.json"
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 9, 0, 0)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine = InterventionEngine(
                gate=gate,
                log_store=self.log_store,
                process_controller=controller,
            )
        engine.update_rules([rule])

        with patch.object(self.log_store, "append", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                engine.handle_event(
                    MonitorEvent(
                        kind=MonitorEventKind.FOREGROUND,
                        process=ProcessInfo(pid=12, name="WeChat.exe"),
                        occurred_at=datetime(2026, 4, 21, 9, 10, 0),
                    )
                )

        self.assertEqual(controller.terminated, [12])
        self.assertEqual(engine._daily_trigger_counts, {rule.id: 1})
        self.assertEqual(json.loads(state_path.read_text(encoding="utf-8"))["counts"], {rule.id: 1})
        self.assertEqual(len(self.log_store.read_recent()), 0)
        self.assertEqual(len(gate.calls), 1)

        retry_entries = engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=13, name="WeChat.exe"),
                occurred_at=datetime(2026, 4, 21, 9, 10, 10),
            )
        )

        self.assertEqual(retry_entries, [])
        self.assertEqual(len(gate.calls), 1)

    def test_engine_log_append_failure_after_non_kill_dismiss_still_keeps_cooldown(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.DISMISS,
                intention="",
                intention_category="看通知",
            )
        )
        rule = Rule.create(
            name="微信",
            process_name="WeChat.exe",
            cooldown_seconds=999,
            kill_on_dismiss=False,
        )
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 9, 0, 0)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine = InterventionEngine(
                gate=gate,
                log_store=self.log_store,
                process_controller=FakeController(),
            )
        engine.update_rules([rule])

        with patch.object(self.log_store, "append", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                engine.handle_event(
                    MonitorEvent(
                        kind=MonitorEventKind.FOREGROUND,
                        process=ProcessInfo(pid=12, name="WeChat.exe"),
                        occurred_at=datetime(2026, 4, 21, 9, 10, 0),
                    )
                )

        retry_entries = engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=13, name="WeChat.exe"),
                occurred_at=datetime(2026, 4, 21, 9, 10, 10),
            )
        )

        self.assertEqual(retry_entries, [])
        self.assertEqual(len(gate.calls), 1)

    def test_engine_daily_limit_commit_failure_keeps_memory_count_and_cooldown(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.DISMISS,
                intention="第一次先不用",
                intention_category="看通知",
            )
        )
        rule = Rule.create(
            name="微信",
            process_name="WeChat.exe",
            delay_seconds=8,
            cooldown_seconds=999,
            daily_limit=1,
        )
        engine = InterventionEngine(
            gate=gate,
            log_store=self.log_store,
            process_controller=FakeController(),
        )
        engine.update_rules([rule])
        engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=11, name="WeChat.exe"),
                occurred_at=datetime(2026, 4, 21, 9, 0, 0),
            )
        )

        call_count = 0
        original_replace = Path.replace

        def fail_second_replace(self_path, target):
            nonlocal call_count
            call_count += 1
            if call_count == 2:
                raise OSError("replace failed")
            return original_replace(self_path, target)

        with patch("two_second.engine.Path.replace", fail_second_replace):
            with self.assertRaises(OSError):
                engine.handle_event(
                    MonitorEvent(
                        kind=MonitorEventKind.FOREGROUND,
                        process=ProcessInfo(pid=12, name="WeChat.exe"),
                        occurred_at=datetime(2026, 4, 21, 9, 20, 0),
                    )
                )

        self.assertEqual(engine._daily_trigger_counts, {rule.id: 2})
        self.assertEqual(len(self.log_store.read_recent()), 2)
        self.assertEqual(len(gate.calls), 1)

        retry_entries = engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=13, name="WeChat.exe"),
                occurred_at=datetime(2026, 4, 21, 9, 20, 10),
            )
        )

        self.assertEqual(retry_entries, [])
        self.assertEqual(len(gate.calls), 1)

    def test_engine_rebuilds_pending_trigger_state_from_log_after_restart(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.DISMISS,
                intention="",
                intention_category="看通知",
            )
        )
        rule = Rule.create(name="微信", process_name="WeChat.exe", delay_seconds=8, cooldown_seconds=0)
        state_path = Path(self.temp_dir.name) / "trigger_state.json"
        state_path.write_text(
            json.dumps(
                {
                    "date": "2026-04-21",
                    "counts": {rule.id: 1},
                    "pending_counts": {rule.id: 2},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        self.log_store.append(
            self._log_entry(
                rule=rule,
                pid=1,
                timestamp="2026-04-21T09:00:00",
            )
        )
        self.log_store.append(
            self._log_entry(
                rule=rule,
                pid=2,
                timestamp="2026-04-21T09:10:00",
            )
        )

        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 9, 15, 0)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine = InterventionEngine(
                gate=gate,
                log_store=self.log_store,
                process_controller=FakeController(),
            )
        engine.update_rules([rule])

        self.assertEqual(engine._daily_trigger_counts, {rule.id: 2})
        persisted = json.loads(state_path.read_text(encoding="utf-8"))
        self.assertEqual(persisted, {"date": "2026-04-21", "counts": {rule.id: 2}})

    def test_engine_pending_trigger_state_preserves_committed_count_without_log_rows(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.DISMISS,
                intention="",
                intention_category="看通知",
            )
        )
        rule = Rule.create(name="微信", process_name="WeChat.exe", delay_seconds=8, cooldown_seconds=0)
        state_path = Path(self.temp_dir.name) / "trigger_state.json"
        state_path.write_text(
            json.dumps(
                {
                    "date": "2026-04-21",
                    "counts": {rule.id: 1},
                    "pending_counts": {rule.id: 2},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 9, 15, 0)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine = InterventionEngine(
                gate=gate,
                log_store=self.log_store,
                process_controller=FakeController(),
            )
        engine.update_rules([rule])

        self.assertEqual(engine._daily_trigger_counts, {rule.id: 1})
        persisted = json.loads(state_path.read_text(encoding="utf-8"))
        self.assertEqual(persisted, {"date": "2026-04-21", "counts": {rule.id: 1}})

    def test_engine_pending_trigger_state_survives_transient_log_read_failure(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.DISMISS,
                intention="",
                intention_category="看通知",
            )
        )
        rule = Rule.create(name="微信", process_name="WeChat.exe", delay_seconds=8, cooldown_seconds=0)
        state_path = Path(self.temp_dir.name) / "trigger_state.json"
        state_payload = {
            "date": "2026-04-21",
            "counts": {rule.id: 1},
            "pending_counts": {rule.id: 2},
        }
        state_path.write_text(json.dumps(state_payload, ensure_ascii=False), encoding="utf-8")

        def fail_read_recent(limit=200):
            self.log_store.last_read_error = "locked"
            return []

        with patch.object(self.log_store, "read_recent", side_effect=fail_read_recent):
            with patch("two_second.engine.datetime") as fake_datetime:
                fake_datetime.now.return_value = datetime(2026, 4, 21, 9, 15, 0)
                fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
                engine = InterventionEngine(
                    gate=gate,
                    log_store=self.log_store,
                    process_controller=FakeController(),
                )
        engine.update_rules([rule])

        self.assertEqual(engine._daily_trigger_counts, {rule.id: 1})
        self.assertEqual(json.loads(state_path.read_text(encoding="utf-8")), state_payload)

    def test_engine_missing_trigger_state_does_not_finalize_empty_counts_when_log_read_fails(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.DISMISS,
                intention="",
                intention_category="看通知",
            )
        )
        rule = Rule.create(name="微信", process_name="WeChat.exe", delay_seconds=8, cooldown_seconds=0)
        state_path = Path(self.temp_dir.name) / "trigger_state.json"

        def fail_read_recent(limit=200):
            self.log_store.last_read_error = "locked"
            return []

        with patch.object(self.log_store, "read_recent", side_effect=fail_read_recent):
            with patch("two_second.engine.datetime") as fake_datetime:
                fake_datetime.now.return_value = datetime(2026, 4, 21, 9, 15, 0)
                fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
                engine = InterventionEngine(
                    gate=gate,
                    log_store=self.log_store,
                    process_controller=FakeController(),
                )
        engine.update_rules([rule])

        self.assertEqual(engine._daily_trigger_counts, {})
        self.assertFalse(state_path.exists())

    def _log_entry(self, *, rule: Rule, pid: int, timestamp: str):
        from two_second.models import LogEntry

        return LogEntry(
            timestamp=timestamp,
            rule_id=rule.id,
            rule_name=rule.name,
            process_name=rule.process_name,
            process_path=rule.process_path,
            pid=pid,
            decision=Decision.DISMISS.value,
            terminated=False,
            intention="",
            intention_category="看通知",
        )

    def test_engine_failed_trigger_state_replace_during_day_rollover_keeps_memory_state(self) -> None:
        gate = RecordingGate(
            InterventionResponse(
                decision=Decision.DISMISS,
                intention="",
                intention_category="看通知",
            )
        )
        rule = Rule.create(name="微信", process_name="WeChat.exe", delay_seconds=8, cooldown_seconds=0)
        state_path = Path(self.temp_dir.name) / "trigger_state.json"
        state_path.write_text(
            json.dumps(
                {
                    "date": "2026-04-21",
                    "counts": {rule.id: 2},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = datetime(2026, 4, 21, 23, 50, 0)
            fake_datetime.fromisoformat.side_effect = datetime.fromisoformat
            engine = InterventionEngine(
                gate=gate,
                log_store=self.log_store,
                process_controller=FakeController(),
            )
        engine.update_rules([rule])

        with patch("two_second.engine.Path.replace", side_effect=OSError("replace failed")):
            with self.assertRaises(OSError):
                engine.handle_event(
                    MonitorEvent(
                        kind=MonitorEventKind.FOREGROUND,
                        process=ProcessInfo(pid=20, name="WeChat.exe"),
                        occurred_at=datetime(2026, 4, 22, 0, 1, 0),
                    )
                )

        self.assertEqual(engine._daily_trigger_date, datetime(2026, 4, 21).date())
        self.assertEqual(engine._daily_trigger_counts, {rule.id: 2})
        self.assertEqual(json.loads(state_path.read_text(encoding="utf-8"))["date"], "2026-04-21")
        self.assertEqual(list(state_path.parent.glob("trigger_state.json.*.tmp")), [])

        engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=21, name="WeChat.exe"),
                occurred_at=datetime(2026, 4, 22, 0, 2, 0),
            )
        )

        self.assertEqual(len(gate.calls), 1)
        self.assertEqual(gate.calls[0].trigger_count_today, 1)
        self.assertEqual(gate.calls[0].effective_delay_seconds, 8)

    def test_detect_new_processes_returns_only_new_pids(self) -> None:
        previous = {
            1: ProcessInfo(pid=1, name="a.exe"),
            2: ProcessInfo(pid=2, name="b.exe"),
        }
        current = {
            2: ProcessInfo(pid=2, name="b.exe"),
            3: ProcessInfo(pid=3, name="c.exe"),
        }
        result = detect_new_processes(previous, current)
        self.assertEqual([item.pid for item in result], [3])

    def test_foreground_monitor_emits_when_foreground_pid_changes(self) -> None:
        events: list[MonitorEvent] = []
        sequence = iter(
            [
                ProcessInfo(pid=10, name="Code.exe"),
                ProcessInfo(pid=10, name="Code.exe"),
                ProcessInfo(pid=22, name="Feishu.exe"),
                ProcessInfo(pid=22, name="Feishu.exe"),
                ProcessInfo(pid=35, name="Slack.exe"),
            ]
        )

        def fake_current_foreground_process() -> ProcessInfo:
            try:
                return next(sequence)
            except StopIteration:
                monitor._stop_event.set()
                return ProcessInfo(pid=35, name="Slack.exe")

        monitor = ForegroundWindowMonitor(events.append, poll_interval=0.001, stability_seconds=0)
        with patch("two_second.monitor.current_foreground_process", side_effect=fake_current_foreground_process):
            monitor.start()
            monitor._thread.join(timeout=1)

        self.assertEqual([item.kind for item in events], [MonitorEventKind.FOREGROUND, MonitorEventKind.FOREGROUND])
        self.assertEqual([item.process.pid for item in events], [22, 35])


if __name__ == "__main__":
    unittest.main()
