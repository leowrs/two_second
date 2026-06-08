from __future__ import annotations

import unittest
from unittest.mock import patch

import psutil

from two_second.models import ProcessInfo
from two_second.process_control import PsutilProcessController


class FakePsutilProcess:
    def __init__(
        self,
        pid: int,
        exe_path: str = "C:/Apps/Target.exe",
        *,
        wait_errors: list[Exception] | None = None,
        kill_error: Exception | None = None,
    ) -> None:
        self.pid = pid
        self.exe_path = exe_path
        self.terminated = False
        self.killed = False
        self.wait_errors = list(wait_errors or [])
        self.kill_error = kill_error

    def exe(self) -> str:
        return self.exe_path

    def terminate(self) -> None:
        self.terminated = True

    def wait(self, timeout: float) -> None:
        if self.wait_errors:
            raise self.wait_errors.pop(0)
        return None

    def kill(self) -> None:
        if self.kill_error is not None:
            raise self.kill_error
        self.killed = True


class PsutilProcessControllerTests(unittest.TestCase):
    def test_terminate_skips_reused_pid_when_exe_path_changed(self) -> None:
        replacement_process = FakePsutilProcess(42, exe_path="C:/Apps/Other.exe")

        with patch("two_second.process_control.psutil.Process", return_value=replacement_process):
            terminated = PsutilProcessController().terminate(
                ProcessInfo(
                    pid=42,
                    name="Target.exe",
                    exe_path="C:/Apps/Target.exe",
                )
            )

        self.assertFalse(terminated)
        self.assertFalse(replacement_process.terminated)

    def test_terminate_allows_matching_exe_path_with_windows_separator_differences(self) -> None:
        target_process = FakePsutilProcess(42, exe_path="C:\\Apps\\Target.exe")

        with patch("two_second.process_control.psutil.Process", return_value=target_process):
            terminated = PsutilProcessController().terminate(
                ProcessInfo(
                    pid=42,
                    name="Target.exe",
                    exe_path="C:/Apps/Target.exe",
                )
            )

        self.assertTrue(terminated)
        self.assertTrue(target_process.terminated)

    def test_terminate_allows_matching_exe_path_with_windows_extended_path_prefix(self) -> None:
        target_process = FakePsutilProcess(42, exe_path=r"\\?\C:\Apps\Target.exe")

        with patch("two_second.process_control.psutil.Process", return_value=target_process):
            terminated = PsutilProcessController().terminate(
                ProcessInfo(
                    pid=42,
                    name="Target.exe",
                    exe_path="C:/Apps/Target.exe",
                )
            )

        self.assertTrue(terminated)
        self.assertTrue(target_process.terminated)

    def test_terminate_skips_when_current_exe_cannot_be_verified(self) -> None:
        target_process = FakePsutilProcess(42)
        with patch.object(target_process, "exe", side_effect=psutil.AccessDenied(pid=42)):
            with patch("two_second.process_control.psutil.Process", return_value=target_process):
                terminated = PsutilProcessController().terminate(
                    ProcessInfo(
                        pid=42,
                        name="Target.exe",
                        exe_path="C:/Apps/Target.exe",
                    )
                )

        self.assertFalse(terminated)
        self.assertFalse(target_process.terminated)

    def test_terminate_treats_no_such_process_during_kill_as_success_after_timeout(self) -> None:
        target_process = FakePsutilProcess(
            42,
            wait_errors=[psutil.TimeoutExpired(pid=42, seconds=2)],
            kill_error=psutil.NoSuchProcess(pid=42),
        )

        with patch("two_second.process_control.psutil.Process", return_value=target_process):
            terminated = PsutilProcessController().terminate(
                ProcessInfo(
                    pid=42,
                    name="Target.exe",
                    exe_path="C:/Apps/Target.exe",
                )
            )

        self.assertTrue(terminated)
        self.assertTrue(target_process.terminated)
        self.assertFalse(target_process.killed)

    def test_terminate_treats_no_such_process_during_initial_wait_as_success(self) -> None:
        target_process = FakePsutilProcess(
            42,
            wait_errors=[psutil.NoSuchProcess(pid=42)],
        )

        with patch("two_second.process_control.psutil.Process", return_value=target_process):
            terminated = PsutilProcessController().terminate(
                ProcessInfo(
                    pid=42,
                    name="Target.exe",
                    exe_path="C:/Apps/Target.exe",
                )
            )

        self.assertTrue(terminated)
        self.assertTrue(target_process.terminated)
        self.assertFalse(target_process.killed)

    def test_terminate_returns_false_when_process_survives_kill_wait(self) -> None:
        target_process = FakePsutilProcess(
            42,
            wait_errors=[
                psutil.TimeoutExpired(pid=42, seconds=2),
                psutil.TimeoutExpired(pid=42, seconds=2),
            ],
        )

        with patch("two_second.process_control.psutil.Process", return_value=target_process):
            terminated = PsutilProcessController().terminate(
                ProcessInfo(
                    pid=42,
                    name="Target.exe",
                    exe_path="C:/Apps/Target.exe",
                )
            )

        self.assertFalse(terminated)
        self.assertTrue(target_process.terminated)
        self.assertTrue(target_process.killed)


if __name__ == "__main__":
    unittest.main()
