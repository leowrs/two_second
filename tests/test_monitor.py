from __future__ import annotations

import unittest

from unittest.mock import patch

import psutil

from two_second.models import MonitorEventKind, ProcessInfo
from two_second.monitor import (
    ForegroundStabilizer,
    ForegroundWindowMonitor,
    ProcessMonitor,
    process_info_for_pid,
    snapshot_processes,
)


class StopAfterSleep:
    def __init__(self, stop_event) -> None:
        self.stop_event = stop_event
        self.calls = 0

    def __call__(self, seconds: float) -> None:
        self.calls += 1
        if self.calls >= 2:
            self.stop_event.set()


class StopAfterSleepCalls:
    def __init__(self, stop_event, max_calls: int) -> None:
        self.stop_event = stop_event
        self.max_calls = max_calls
        self.calls = 0

    def __call__(self, seconds: float) -> None:
        self.calls += 1
        if self.calls >= self.max_calls:
            self.stop_event.set()


class RecordingDiagnostics:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, object]]] = []

    def log(self, event: str, **payload: object) -> bool:
        self.events.append((event, payload))
        return True


class RecordingThread:
    instances: list["RecordingThread"] = []

    def __init__(self, target, daemon: bool, name: str) -> None:
        self.target = target
        self.daemon = daemon
        self.name = name
        self.started = False
        RecordingThread.instances.append(self)

    def start(self) -> None:
        self.started = True

    def is_alive(self) -> bool:
        return self.started

    def join(self, timeout: float | None = None) -> None:
        return None


class FakePsutilProcess:
    def __init__(self, info: dict[str, object]) -> None:
        self.info = info


class SnapshotProcessTests(unittest.TestCase):
    def test_process_info_for_pid_returns_none_for_unusable_pid_error(self) -> None:
        with patch("two_second.monitor.psutil.Process", side_effect=ValueError("bad pid")):
            self.assertIsNone(process_info_for_pid(-1))

    def test_process_info_for_pid_returns_none_for_psutil_error(self) -> None:
        with patch("two_second.monitor.psutil.Process", side_effect=psutil.Error("process failed")):
            self.assertIsNone(process_info_for_pid(42))

    def test_snapshot_processes_skips_rows_with_unusable_pid_values(self) -> None:
        with patch(
            "two_second.monitor.psutil.process_iter",
            return_value=[
                FakePsutilProcess({"pid": "not-a-pid", "name": "Broken.exe", "exe": "C:/Broken.exe"}),
                FakePsutilProcess({"pid": None, "name": "MissingPid.exe", "exe": "C:/MissingPid.exe"}),
                FakePsutilProcess({"pid": 42, "name": "Feishu.exe", "exe": "C:/Feishu.exe"}),
            ],
        ):
            snapshot = snapshot_processes()

        self.assertEqual(list(snapshot), [42])
        self.assertEqual(snapshot[42].name, "Feishu.exe")
        self.assertEqual(snapshot[42].exe_path, "C:/Feishu.exe")

    def test_snapshot_processes_skips_fractional_and_boolean_pid_values(self) -> None:
        with patch(
            "two_second.monitor.psutil.process_iter",
            return_value=[
                FakePsutilProcess({"pid": 42.5, "name": "Fractional.exe", "exe": "C:/Fractional.exe"}),
                FakePsutilProcess({"pid": "43.5", "name": "Decimal.exe", "exe": "C:/Decimal.exe"}),
                FakePsutilProcess({"pid": True, "name": "Boolean.exe", "exe": "C:/Boolean.exe"}),
                FakePsutilProcess({"pid": "44", "name": "Feishu.exe", "exe": "C:/Feishu.exe"}),
            ],
        ):
            snapshot = snapshot_processes()

        self.assertEqual(list(snapshot), [44])
        self.assertEqual(snapshot[44].name, "Feishu.exe")

    def test_snapshot_processes_skips_non_positive_pid_values(self) -> None:
        with patch(
            "two_second.monitor.psutil.process_iter",
            return_value=[
                FakePsutilProcess({"pid": 0, "name": "Zero.exe", "exe": "C:/Zero.exe"}),
                FakePsutilProcess({"pid": -1, "name": "Negative.exe", "exe": "C:/Negative.exe"}),
                FakePsutilProcess({"pid": "-2", "name": "NegativeString.exe", "exe": "C:/NegativeString.exe"}),
                FakePsutilProcess({"pid": "44", "name": "Feishu.exe", "exe": "C:/Feishu.exe"}),
            ],
        ):
            snapshot = snapshot_processes()

        self.assertEqual(list(snapshot), [44])
        self.assertEqual(snapshot[44].name, "Feishu.exe")


class ForegroundStabilizerTests(unittest.TestCase):
    def test_stable_foreground_emits_once_after_confirmation(self) -> None:
        stabilizer = ForegroundStabilizer(stability_seconds=0.7)
        process = ProcessInfo(pid=22, name="Feishu.exe")

        self.assertIsNone(stabilizer.observe(process, observed_at=10.0))
        self.assertIsNone(stabilizer.observe(process, observed_at=10.6))
        self.assertEqual(process, stabilizer.observe(process, observed_at=10.7))
        self.assertIsNone(stabilizer.observe(process, observed_at=11.4))

    def test_transient_none_foreground_does_not_emit_noise(self) -> None:
        stabilizer = ForegroundStabilizer(initial_pid=10, stability_seconds=0.7)

        self.assertIsNone(stabilizer.observe(None, observed_at=1.0))
        self.assertIsNone(
            stabilizer.observe(ProcessInfo(pid=10, name="Code.exe"), observed_at=1.8)
        )

    def test_none_foreground_gap_resets_pending_candidate_timer(self) -> None:
        stabilizer = ForegroundStabilizer(initial_pid=10, stability_seconds=0.7)
        process = ProcessInfo(pid=22, name="Feishu.exe")

        self.assertIsNone(stabilizer.observe(process, observed_at=1.0))
        self.assertIsNone(stabilizer.observe(None, observed_at=1.8))
        self.assertIsNone(stabilizer.observe(process, observed_at=1.9))
        self.assertEqual(process, stabilizer.observe(process, observed_at=2.6))

    def test_rapid_focus_bounce_back_to_current_foreground_is_ignored(self) -> None:
        stabilizer = ForegroundStabilizer(initial_pid=10, stability_seconds=0.7)
        current = ProcessInfo(pid=10, name="Code.exe")
        transient = ProcessInfo(pid=22, name="Feishu.exe")

        emitted = [
            process
            for process in (
                stabilizer.observe(transient, observed_at=1.0),
                stabilizer.observe(current, observed_at=1.2),
                stabilizer.observe(current, observed_at=2.0),
            )
            if process is not None
        ]

        self.assertEqual(emitted, [])

    def test_same_pid_is_ignored_after_first_emission(self) -> None:
        stabilizer = ForegroundStabilizer(stability_seconds=0.7)
        process = ProcessInfo(pid=35, name="Slack.exe")

        self.assertIsNone(stabilizer.observe(process, observed_at=3.0))
        self.assertEqual(process, stabilizer.observe(process, observed_at=3.7))
        self.assertIsNone(stabilizer.observe(process, observed_at=4.7))


class MonitorLoopResilienceTests(unittest.TestCase):
    def setUp(self) -> None:
        RecordingThread.instances = []

    def test_process_monitor_start_logs_initial_snapshot_failure_and_starts_empty(self) -> None:
        diagnostics = RecordingDiagnostics()
        monitor = ProcessMonitor(lambda _event: None, diagnostics=diagnostics)

        with patch("two_second.monitor.snapshot_processes", side_effect=RuntimeError("snapshot failed")):
            with patch("two_second.monitor.threading.Thread", RecordingThread):
                monitor.start()

        self.assertEqual(monitor._known, {})
        self.assertEqual(monitor.startup_warning, "初始进程快照失败：snapshot failed")
        self.assertTrue(monitor.running)
        self.assertEqual(len(RecordingThread.instances), 1)
        self.assertEqual(RecordingThread.instances[0].name, "two-second-monitor")
        self.assertIn(
            (
                "process_monitor_start_failed",
                {"reason": "snapshot failed"},
            ),
            diagnostics.events,
        )

    def test_foreground_monitor_start_logs_initial_foreground_failure_and_starts_without_initial_pid(self) -> None:
        diagnostics = RecordingDiagnostics()
        monitor = ForegroundWindowMonitor(lambda _event: None, diagnostics=diagnostics)

        with patch("two_second.monitor.current_foreground_process", side_effect=RuntimeError("foreground failed")):
            with patch("two_second.monitor.threading.Thread", RecordingThread):
                monitor.start()

        self.assertIsNone(monitor._stabilizer._last_emitted_pid)
        self.assertEqual(monitor.startup_warning, "初始前台读取失败：foreground failed")
        self.assertTrue(monitor.running)
        self.assertEqual(len(RecordingThread.instances), 1)
        self.assertEqual(RecordingThread.instances[0].name, "two-second-foreground")
        self.assertIn(
            (
                "foreground_monitor_start_failed",
                {"reason": "foreground failed"},
            ),
            diagnostics.events,
        )

    def test_foreground_monitor_start_failure_seeds_first_recovered_foreground_without_emitting(self) -> None:
        events = []
        diagnostics = RecordingDiagnostics()
        monitor = ForegroundWindowMonitor(
            events.append,
            poll_interval=0,
            stability_seconds=0,
            diagnostics=diagnostics,
        )

        with patch("two_second.monitor.current_foreground_process", side_effect=RuntimeError("foreground failed")):
            with patch("two_second.monitor.threading.Thread", RecordingThread):
                monitor.start()

        sleep = StopAfterSleepCalls(monitor._stop_event, max_calls=3)
        foreground_results = [
            ProcessInfo(pid=2, name="Feishu.exe"),
            ProcessInfo(pid=2, name="Feishu.exe"),
            ProcessInfo(pid=3, name="Slack.exe"),
        ]

        with patch("two_second.monitor.current_foreground_process", side_effect=foreground_results):
            with patch("two_second.monitor.time.sleep", sleep):
                monitor._run()

        self.assertEqual([event.process.pid for event in events], [3])
        self.assertIn(
            (
                "foreground_monitor_start_failed",
                {"reason": "foreground failed"},
            ),
            diagnostics.events,
        )

    def test_process_monitor_start_failure_seeds_first_recovered_snapshot_without_emitting(self) -> None:
        events = []
        diagnostics = RecordingDiagnostics()
        monitor = ProcessMonitor(events.append, poll_interval=0, diagnostics=diagnostics)

        with patch("two_second.monitor.snapshot_processes", side_effect=RuntimeError("snapshot failed")):
            with patch("two_second.monitor.threading.Thread", RecordingThread):
                monitor.start()

        sleep = StopAfterSleepCalls(monitor._stop_event, max_calls=2)
        snapshots = [
            {
                1: ProcessInfo(pid=1, name="Code.exe"),
                2: ProcessInfo(pid=2, name="Feishu.exe"),
            },
            {
                1: ProcessInfo(pid=1, name="Code.exe"),
                2: ProcessInfo(pid=2, name="Feishu.exe"),
                3: ProcessInfo(pid=3, name="Slack.exe"),
            },
        ]

        with patch("two_second.monitor.snapshot_processes", side_effect=snapshots):
            with patch("two_second.monitor.time.sleep", sleep):
                monitor._run()

        self.assertEqual([event.process.pid for event in events], [3])
        self.assertIn(
            (
                "process_monitor_start_failed",
                {"reason": "snapshot failed"},
            ),
            diagnostics.events,
        )

    def test_process_monitor_logs_poll_failure_and_continues_next_cycle(self) -> None:
        events = []
        diagnostics = RecordingDiagnostics()
        monitor = ProcessMonitor(events.append, poll_interval=0, diagnostics=diagnostics)
        monitor._known = {1: ProcessInfo(pid=1, name="Code.exe")}
        sleep = StopAfterSleep(monitor._stop_event)
        snapshots = [
            RuntimeError("snapshot failed"),
            {
                1: ProcessInfo(pid=1, name="Code.exe"),
                2: ProcessInfo(pid=2, name="Feishu.exe"),
            },
        ]

        def snapshot_side_effect():
            item = snapshots.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

        with patch("two_second.monitor.snapshot_processes", side_effect=snapshot_side_effect):
            with patch("two_second.monitor.time.sleep", sleep):
                monitor._run()

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].kind, MonitorEventKind.NEW_PROCESS)
        self.assertEqual(events[0].process.pid, 2)
        self.assertIn(
            (
                "process_monitor_poll_failed",
                {"reason": "snapshot failed"},
            ),
            diagnostics.events,
        )

    def test_process_monitor_logs_callback_failure_and_continues_next_cycle(self) -> None:
        events = []
        diagnostics = RecordingDiagnostics()

        def callback(event) -> None:
            events.append(event)
            if event.process.pid == 2:
                raise RuntimeError("queue closed")

        monitor = ProcessMonitor(callback, poll_interval=0, diagnostics=diagnostics)
        monitor._known = {1: ProcessInfo(pid=1, name="Code.exe")}
        sleep = StopAfterSleepCalls(monitor._stop_event, max_calls=2)
        snapshots = [
            {
                1: ProcessInfo(pid=1, name="Code.exe"),
                2: ProcessInfo(pid=2, name="Feishu.exe"),
            },
            {
                1: ProcessInfo(pid=1, name="Code.exe"),
                2: ProcessInfo(pid=2, name="Feishu.exe"),
                3: ProcessInfo(pid=3, name="Slack.exe"),
            },
        ]

        with patch("two_second.monitor.snapshot_processes", side_effect=snapshots):
            with patch("two_second.monitor.time.sleep", sleep):
                monitor._run()

        self.assertEqual([event.process.pid for event in events], [2, 3])
        self.assertIn(
            (
                "process_monitor_callback_failed",
                {
                    "reason": "queue closed",
                    "pid": 2,
                    "process_name": "Feishu.exe",
                    "process_path": "",
                },
            ),
            diagnostics.events,
        )

    def test_foreground_monitor_logs_poll_failure_and_continues_next_cycle(self) -> None:
        events = []
        diagnostics = RecordingDiagnostics()
        monitor = ForegroundWindowMonitor(
            events.append,
            poll_interval=0,
            stability_seconds=0,
            diagnostics=diagnostics,
        )
        sleep = StopAfterSleep(monitor._stop_event)
        foreground_results = [
            RuntimeError("foreground failed"),
            ProcessInfo(pid=2, name="Feishu.exe"),
        ]

        def foreground_side_effect():
            item = foreground_results.pop(0)
            if isinstance(item, Exception):
                raise item
            return item

        with patch("two_second.monitor.current_foreground_process", side_effect=foreground_side_effect):
            with patch("two_second.monitor.time.sleep", sleep):
                monitor._run()

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].kind, MonitorEventKind.FOREGROUND)
        self.assertEqual(events[0].process.pid, 2)
        self.assertIn(
            (
                "foreground_monitor_poll_failed",
                {"reason": "foreground failed"},
            ),
            diagnostics.events,
        )

    def test_foreground_monitor_logs_callback_failure_and_continues_next_cycle(self) -> None:
        events = []
        diagnostics = RecordingDiagnostics()

        def callback(event) -> None:
            events.append(event)
            if event.process.pid == 2:
                raise RuntimeError("queue closed")

        monitor = ForegroundWindowMonitor(
            callback,
            poll_interval=0,
            stability_seconds=0,
            diagnostics=diagnostics,
        )
        sleep = StopAfterSleepCalls(monitor._stop_event, max_calls=2)
        foreground_results = [
            ProcessInfo(pid=2, name="Feishu.exe"),
            ProcessInfo(pid=3, name="Slack.exe"),
        ]

        with patch("two_second.monitor.current_foreground_process", side_effect=foreground_results):
            with patch("two_second.monitor.time.sleep", sleep):
                monitor._run()

        self.assertEqual([event.process.pid for event in events], [2, 3])
        self.assertIn(
            (
                "foreground_monitor_callback_failed",
                {
                    "reason": "queue closed",
                    "pid": 2,
                    "process_name": "Feishu.exe",
                    "process_path": "",
                },
            ),
            diagnostics.events,
        )


if __name__ == "__main__":
    unittest.main()
