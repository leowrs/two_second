from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from two_second.activity_log import ActivityLogStore
from two_second.engine import InterventionEngine
from two_second.models import Decision, InterventionRequest, ProcessInfo, Rule
from two_second.monitor import ForegroundWindowMonitor, detect_new_processes


class RecordingGate:
    def __init__(self, decision: Decision) -> None:
        self.decision = decision
        self.calls: list[InterventionRequest] = []

    def present(self, request: InterventionRequest) -> Decision:
        self.calls.append(request)
        return self.decision


class FakeController:
    def __init__(self) -> None:
        self.terminated: list[int] = []

    def terminate(self, process: ProcessInfo) -> bool:
        self.terminated.append(process.pid)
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

    def test_engine_logs_and_terminates_dismissed_process(self) -> None:
        gate = RecordingGate(Decision.DISMISS)
        controller = FakeController()
        engine = InterventionEngine(gate=gate, log_store=self.log_store, process_controller=controller)
        engine.update_rules([Rule.create(name="Notepad", process_name="notepad.exe", cooldown_seconds=999)])

        entries = engine.maybe_handle_process_start(ProcessInfo(pid=42, name="notepad.exe"))
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].decision, "dismiss")
        self.assertEqual(controller.terminated, [42])

        second_entries = engine.maybe_handle_process_start(ProcessInfo(pid=43, name="notepad.exe"))
        self.assertEqual(second_entries, [])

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
        events: list[ProcessInfo] = []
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

        monitor = ForegroundWindowMonitor(events.append, poll_interval=0.001)
        with patch("two_second.monitor.current_foreground_process", side_effect=fake_current_foreground_process):
            monitor.start()
            monitor._thread.join(timeout=1)

        self.assertEqual([item.pid for item in events], [22, 35])


if __name__ == "__main__":
    unittest.main()
