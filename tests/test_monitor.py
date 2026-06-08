from __future__ import annotations

import unittest

from two_second.models import ProcessInfo
from two_second.monitor import ForegroundStabilizer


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


if __name__ == "__main__":
    unittest.main()
