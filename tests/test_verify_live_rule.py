from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import verify_live_rule
from scripts.verify_live_rule import (
    build_app_activate_command,
    ensure_process_still_running,
    has_overlay_for_process,
    load_jsonl,
    matching_entries_for_process,
    python_executable_for_live_verification,
    pythonpath_env_for_live_verification,
    read_text_for_report,
    resolve_activated_window_pid,
    stop_child_process,
    write_live_verification_config,
)
from two_second.models import Rule


class FakeProcess:
    def __init__(self, return_code: int | None) -> None:
        self.return_code = return_code

    def poll(self) -> int | None:
        return self.return_code


class FakeTerminatableProcess:
    def __init__(
        self,
        *,
        terminate_error: Exception | None = None,
        wait_errors: list[Exception] | None = None,
        kill_error: Exception | None = None,
    ) -> None:
        self.terminate_error = terminate_error
        self.wait_errors = list(wait_errors or [])
        self.kill_error = kill_error
        self.calls: list[str] = []

    def terminate(self) -> None:
        self.calls.append("terminate")
        if self.terminate_error is not None:
            raise self.terminate_error

    def wait(self, timeout: float) -> None:
        self.calls.append(f"wait:{timeout}")
        if self.wait_errors:
            raise self.wait_errors.pop(0)

    def kill(self) -> None:
        self.calls.append("kill")
        if self.kill_error is not None:
            raise self.kill_error


class FakeLiveProcess:
    def __init__(self, pid: int, label: str) -> None:
        self.pid = pid
        self.label = label
        self.poll_calls = 0

    def poll(self) -> int | None:
        self.poll_calls += 1
        return None


class VerifyLiveRuleScriptTests(unittest.TestCase):
    def test_build_app_activate_command_escapes_powershell_title_literal(self) -> None:
        command = build_app_activate_command("客户's; Stop-Process notepad")

        self.assertEqual(
            command,
            "$ws = New-Object -ComObject WScript.Shell; "
            "[void]$ws.AppActivate('客户''s; Stop-Process notepad')",
        )

    def test_has_overlay_for_process_ignores_other_processes(self) -> None:
        diagnostics = [
            {"event": "overlay_created", "process_name": "Slack.exe"},
            {"event": "foreground_changed", "process_name": "Feishu.exe"},
        ]

        self.assertFalse(has_overlay_for_process(diagnostics, "Feishu.exe"))
        self.assertTrue(
            has_overlay_for_process(
                diagnostics + [{"event": "overlay_created", "process_name": "feishu.EXE"}],
                "Feishu.exe",
            )
        )

    def test_has_overlay_for_process_requires_matching_pid_when_available(self) -> None:
        diagnostics = [
            {"event": "overlay_created", "process_name": "Feishu.exe", "pid": 200},
            {"event": "foreground_changed", "process_name": "Feishu.exe", "pid": 100},
        ]

        self.assertFalse(has_overlay_for_process(diagnostics, "Feishu.exe", target_pid=100))
        self.assertTrue(
            has_overlay_for_process(
                diagnostics + [{"event": "overlay_created", "process_name": "Feishu.exe", "pid": 100}],
                "Feishu.exe",
                target_pid=100,
            )
        )

    def test_has_overlay_for_process_rejects_boolean_pid_values(self) -> None:
        diagnostics = [
            {"event": "overlay_created", "process_name": "Feishu.exe", "pid": True},
        ]

        self.assertFalse(has_overlay_for_process(diagnostics, "Feishu.exe", target_pid=1))

    def test_has_overlay_for_process_rejects_fractional_pid_values(self) -> None:
        diagnostics = [
            {"event": "overlay_created", "process_name": "Feishu.exe", "pid": 100.5},
            {"event": "overlay_created", "process_name": "Feishu.exe", "pid": "100.5"},
        ]

        self.assertFalse(has_overlay_for_process(diagnostics, "Feishu.exe", target_pid=100))

    def test_matching_entries_for_process_requires_matching_pid_when_available(self) -> None:
        entries = [
            {"process_name": "Feishu.exe", "pid": 200, "decision": "dismiss"},
            {"process_name": "Slack.exe", "pid": 100, "decision": "continue"},
        ]

        self.assertEqual(matching_entries_for_process(entries, "Feishu.exe", target_pid=100), [])
        self.assertEqual(
            matching_entries_for_process(
                entries + [{"process_name": "Feishu.exe", "pid": 100, "decision": "continue"}],
                "Feishu.exe",
                target_pid=100,
            ),
            [{"process_name": "Feishu.exe", "pid": 100, "decision": "continue"}],
        )

    def test_matching_entries_for_process_rejects_boolean_pid_values(self) -> None:
        entries = [
            {"process_name": "Feishu.exe", "pid": True, "decision": "continue"},
        ]

        self.assertEqual(matching_entries_for_process(entries, "Feishu.exe", target_pid=1), [])

    def test_matching_entries_for_process_rejects_fractional_pid_values(self) -> None:
        entries = [
            {"process_name": "Feishu.exe", "pid": 100.5, "decision": "continue"},
            {"process_name": "Feishu.exe", "pid": "100.5", "decision": "continue"},
        ]

        self.assertEqual(matching_entries_for_process(entries, "Feishu.exe", target_pid=100), [])

    def test_resolve_activated_window_pid_uses_actual_foreground_pid_for_same_title(self) -> None:
        self.assertEqual(
            resolve_activated_window_pid(
                "飞书",
                fallback_pid=100,
                foreground_reader=lambda: (123, 200, "飞书"),
                timeout=0,
            ),
            200,
        )

    def test_resolve_activated_window_pid_keeps_fallback_when_foreground_title_differs(self) -> None:
        self.assertEqual(
            resolve_activated_window_pid(
                "飞书",
                fallback_pid=100,
                foreground_reader=lambda: (123, 200, "Code"),
                timeout=0,
            ),
            100,
        )

    def test_resolve_activated_window_pid_treats_infinite_timeout_as_no_wait(self) -> None:
        calls = 0

        def foreground_reader() -> tuple[int, int, str]:
            nonlocal calls
            calls += 1
            if calls > 1:
                raise AssertionError("foreground reader should not be polled again")
            return (123, 200, "Code")

        with (
            patch.object(verify_live_rule.time, "time", return_value=0.0),
            patch.object(verify_live_rule.time, "sleep") as sleep,
        ):
            self.assertEqual(
                resolve_activated_window_pid(
                    "飞书",
                    fallback_pid=100,
                    foreground_reader=foreground_reader,
                    timeout=float("inf"),
                ),
                100,
            )

        sleep.assert_not_called()

    def test_ensure_process_still_running_raises_when_child_exited(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "two_second 启动后提前退出，退出码：7"):
            ensure_process_still_running(FakeProcess(7), "two_second")

    def test_ensure_process_still_running_allows_running_child(self) -> None:
        ensure_process_still_running(FakeProcess(None), "two_second")

    def test_stop_child_process_does_not_raise_when_terminate_fails(self) -> None:
        process = FakeTerminatableProcess(terminate_error=OSError("access denied"))

        with patch("scripts.verify_live_rule.print") as print_:
            stop_child_process(process, "two_second", timeout=1)

        self.assertEqual(process.calls, ["terminate", "wait:1"])
        print_.assert_called_once()
        self.assertIn("two_second", print_.call_args.args[0])

    def test_stop_child_process_kills_when_wait_times_out(self) -> None:
        process = FakeTerminatableProcess(
            wait_errors=[subprocess.TimeoutExpired("two_second", 1)]
        )

        with patch("scripts.verify_live_rule.print"):
            stop_child_process(process, "two_second", timeout=1)

        self.assertEqual(process.calls, ["terminate", "wait:1", "kill", "wait:1"])

    def test_stop_child_process_uses_default_timeout_for_invalid_timeout_values(self) -> None:
        for timeout in (float("inf"), float("nan"), -1.0):
            with self.subTest(timeout=timeout):
                process = FakeTerminatableProcess()

                stop_child_process(process, "two_second", timeout=timeout)

                self.assertEqual(process.calls, ["terminate", "wait:3.0"])

    def test_load_jsonl_skips_corrupt_rows_while_polling_live_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "diagnostics.jsonl"
            path.write_text(
                '{"event":"overlay_created","process_name":"Feishu.exe"}\n'
                '{"event":"partial"\n'
                '{"event":"intervention_completed","process_name":"Feishu.exe"}\n',
                encoding="utf-8",
            )

            rows = load_jsonl(path)

            self.assertEqual(
                rows,
                [
                    {"event": "overlay_created", "process_name": "Feishu.exe"},
                    {"event": "intervention_completed", "process_name": "Feishu.exe"},
                ],
            )

    def test_load_jsonl_returns_empty_rows_when_live_file_is_temporarily_unreadable(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "diagnostics.jsonl"
            path.write_text("", encoding="utf-8")

            with patch.object(Path, "read_bytes", side_effect=OSError("locked")):
                rows = load_jsonl(path)

            self.assertEqual(rows, [])

    def test_load_jsonl_skips_invalid_utf8_rows_while_polling_live_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "diagnostics.jsonl"
            path.write_bytes(
                b'{"event":"overlay_created","process_name":"Feishu.exe"}\n'
                b"\xe4"
            )

            rows = load_jsonl(path)

            self.assertEqual(rows, [{"event": "overlay_created", "process_name": "Feishu.exe"}])

    def test_load_jsonl_skips_nonstandard_json_constants_while_polling_live_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "diagnostics.jsonl"
            path.write_text(
                '{"event":"overlay_created","pid":NaN}\n'
                '{"event":"intervention_completed","duration_seconds":Infinity}\n'
                '{"event":"foreground_changed","duration_seconds":-Infinity}\n'
                '{"event":"foreground_changed","process_name":"Feishu.exe"}\n',
                encoding="utf-8",
            )

            rows = load_jsonl(path)

            self.assertEqual(rows, [{"event": "foreground_changed", "process_name": "Feishu.exe"}])

    def test_read_text_for_report_returns_placeholder_when_file_is_unreadable(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "diagnostics.jsonl"
            path.write_text("", encoding="utf-8")

            with patch.object(Path, "read_text", side_effect=OSError("locked")):
                text = read_text_for_report(path)

            self.assertEqual(text, "<unreadable: locked>")

    def test_read_text_for_report_replaces_invalid_utf8(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "diagnostics.jsonl"
            path.write_bytes(b'{"event":"overlay_created"}\n\xe4')

            text = read_text_for_report(path)

            self.assertIn('{"event":"overlay_created"}', text)
            self.assertIn("\ufffd", text)

    def test_write_live_verification_config_uses_config_store(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)

            with patch("scripts.verify_live_rule.ConfigStore.save") as save:
                write_live_verification_config(
                    data_dir=data_dir,
                    process_name="Feishu.exe",
                    process_path="D:/Feishu/Feishu.exe",
                )

            save.assert_called_once()
            saved_rules = save.call_args.args[0]
            self.assertEqual(len(saved_rules), 1)
            self.assertIsInstance(saved_rules[0], Rule)
            self.assertEqual(saved_rules[0].id, "live-verify-rule")
            self.assertEqual(saved_rules[0].process_name, "Feishu.exe")
            self.assertEqual(saved_rules[0].process_path, "D:/Feishu/Feishu.exe")
            self.assertEqual(saved_rules[0].delay_seconds, 0)
            self.assertEqual(saved_rules[0].cooldown_seconds, 0)
            self.assertFalse(saved_rules[0].kill_on_dismiss)

    def test_python_executable_prefers_repo_virtualenv(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            venv_python = root / ".venv" / "Scripts" / "python.exe"
            venv_python.parent.mkdir(parents=True)
            venv_python.touch()

            self.assertEqual(
                python_executable_for_live_verification(root),
                str(venv_python),
            )

    def test_python_executable_falls_back_to_current_interpreter(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            self.assertEqual(
                python_executable_for_live_verification(Path(temp_dir)),
                os.sys.executable,
            )

    def test_pythonpath_env_adds_src_layout_for_child_process(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            env = pythonpath_env_for_live_verification(root, {"PYTHONPATH": "C:/existing"})

            self.assertEqual(
                env["PYTHONPATH"],
                f"{root / 'src'}{os.pathsep}C:/existing",
            )

    def _run_main_with_mocks(
        self,
        argv: list[str] | None,
        *,
        diagnostics_rows: list[dict],
        entry_rows: list[dict],
        time_values: list[float],
    ) -> dict[str, object]:
        app_proc = FakeLiveProcess(pid=900, label="two_second")
        handoff_proc = FakeLiveProcess(pid=901, label="handoff")
        popen_calls: list[tuple[list[str], dict[str, object]]] = []
        stopped: list[tuple[str, int, float]] = []
        foregrounded: list[int] = []
        result: dict[str, object] = {
            "popen_calls": popen_calls,
            "stopped": stopped,
            "foregrounded": foregrounded,
        }

        def fake_popen(command, **kwargs):
            popen_calls.append((list(command), kwargs))
            return app_proc if command[0] == "python.exe" else handoff_proc

        def fake_load_jsonl(path: Path) -> list[dict]:
            if path.name == "diagnostics.jsonl":
                return diagnostics_rows
            if path.name == "interventions.jsonl":
                return entry_rows
            return []

        def fake_stop_child_process(process, label: str, timeout: float = 3.0) -> None:
            stopped.append((label, process.pid, timeout))

        with (
            patch.object(verify_live_rule, "find_visible_window", return_value=(123, 100)) as find_window,
            patch.object(verify_live_rule, "write_live_verification_config") as write_config,
            patch.object(verify_live_rule, "python_executable_for_live_verification", return_value="python.exe"),
            patch.object(
                verify_live_rule,
                "pythonpath_env_for_live_verification",
                return_value={"PYTHONPATH": "E:/project/two_second/src"},
            ),
            patch.object(verify_live_rule.subprocess, "Popen", side_effect=fake_popen),
            patch.object(verify_live_rule.time, "sleep"),
            patch.object(verify_live_rule.time, "time", side_effect=time_values),
            patch.object(verify_live_rule, "bring_to_foreground", side_effect=foregrounded.append),
            patch.object(verify_live_rule, "app_activate") as app_activate,
            patch.object(verify_live_rule, "resolve_activated_window_pid", return_value=200) as resolve_pid,
            patch.object(verify_live_rule, "find_visible_window_by_pid", return_value=(456, 901)),
            patch.object(verify_live_rule, "load_jsonl", side_effect=fake_load_jsonl),
            patch.object(verify_live_rule, "stop_child_process", side_effect=fake_stop_child_process),
            patch.object(verify_live_rule, "print") as print_,
        ):
            try:
                result["exit_code"] = verify_live_rule.main(argv)
            except Exception as error:
                result["error"] = error

        result["find_window"] = find_window
        result["write_config"] = write_config
        result["app_activate"] = app_activate
        result["resolve_pid"] = resolve_pid
        result["print"] = print_
        return result

    def _main_args(self) -> list[str]:
        return [
            "--window-title",
            "飞书",
            "--process-name",
            "Feishu.exe",
            "--process-path",
            "D:/Feishu/Feishu.exe",
            "--decision",
            "continue",
            "--category",
            "回复消息",
            "--intention",
            "回复一条紧急消息",
            "--stay-seconds",
            "2.5",
            "--timeout",
            "1",
        ]

    def _successful_main_rows(self) -> tuple[list[dict], list[dict]]:
        return (
            [{"event": "overlay_created", "process_name": "Feishu.exe", "pid": 200}],
            [
                {
                    "process_name": "Feishu.exe",
                    "process_path": "D:/Feishu/Feishu.exe",
                    "pid": 200,
                    "decision": "continue",
                    "intention_category": "回复消息",
                    "intention": "回复一条紧急消息",
                    "session_outcome": "完成了",
                    "duration_seconds": 3,
                    "timestamp": "2026-06-09T10:00:00",
                },
            ],
        )

    def test_main_rejects_nonfinite_timeout_before_window_lookup(self) -> None:
        args = self._main_args()
        args[args.index("--timeout") + 1] = "nan"

        with patch.object(verify_live_rule, "find_visible_window") as find_window:
            with self.assertRaises(SystemExit) as raised:
                verify_live_rule.main(args)

        self.assertEqual(raised.exception.code, 2)
        find_window.assert_not_called()

    def test_main_rejects_invalid_float_timing_args_before_window_lookup(self) -> None:
        cases = (
            ("--timeout", "-1"),
            ("--stay-seconds", "inf"),
            ("--stay-seconds", "-0.1"),
        )
        for option, value in cases:
            with self.subTest(option=option, value=value):
                args = self._main_args()
                args[args.index(option) + 1] = value

                with patch.object(verify_live_rule, "find_visible_window") as find_window:
                    with self.assertRaises(SystemExit) as raised:
                        verify_live_rule.main(args)

                self.assertEqual(raised.exception.code, 2)
                find_window.assert_not_called()

    def test_main_orchestrates_live_verification_without_real_processes(self) -> None:
        diagnostics_rows, entry_rows = self._successful_main_rows()

        result = self._run_main_with_mocks(
            self._main_args(),
            diagnostics_rows=diagnostics_rows,
            entry_rows=entry_rows,
            time_values=[100.0, 100.1, 100.2, 100.3],
        )

        self.assertEqual(result["exit_code"], 0)
        find_window = result["find_window"]
        write_config = result["write_config"]
        popen_calls = result["popen_calls"]
        foregrounded = result["foregrounded"]
        app_activate = result["app_activate"]
        resolve_pid = result["resolve_pid"]
        stopped = result["stopped"]
        print_ = result["print"]
        find_window.assert_called_once_with("飞书")
        write_config.assert_called_once()
        _data_dir, process_name, process_path = write_config.call_args.args
        self.assertEqual(process_name, "Feishu.exe")
        self.assertEqual(process_path, "D:/Feishu/Feishu.exe")
        self.assertEqual(
            popen_calls[0][0],
            ["python.exe", "-m", "two_second", "--data-dir", str(_data_dir)],
        )
        self.assertEqual(popen_calls[0][1]["env"]["TWO_SECOND_AUTO_DECISION"], "continue")
        self.assertEqual(popen_calls[0][1]["env"]["TWO_SECOND_AUTO_CATEGORY"], "回复消息")
        self.assertEqual(popen_calls[0][1]["env"]["TWO_SECOND_AUTO_INTENTION"], "回复一条紧急消息")
        self.assertEqual(popen_calls[0][1]["env"]["TWO_SECOND_AUTO_SESSION_OUTCOME"], "完成了")
        self.assertEqual(popen_calls[1][0], ["notepad.exe"])
        self.assertEqual(foregrounded, [123, 456])
        app_activate.assert_called_once_with("飞书")
        resolve_pid.assert_called_once_with("飞书", 100)
        self.assertEqual(stopped, [("handoff", 901, 2), ("two_second", 900, 3)])
        self.assertIn("实时验证通过。", [call.args[0] for call in print_.call_args_list])

    def test_main_requires_overlay_and_log_from_same_pid(self) -> None:
        result = self._run_main_with_mocks(
            self._main_args(),
            diagnostics_rows=[{"event": "overlay_created", "process_name": "Feishu.exe", "pid": 200}],
            entry_rows=[
                {
                    "process_name": "Feishu.exe",
                    "process_path": "D:/Feishu/Feishu.exe",
                    "pid": 100,
                    "decision": "continue",
                    "intention_category": "回复消息",
                    "intention": "回复一条紧急消息",
                    "duration_seconds": 3,
                    "timestamp": "2026-06-09T10:00:00",
                },
            ],
            time_values=[100.0, 100.1, 100.2, 100.3, 101.3],
        )

        self.assertIsInstance(result["error"], RuntimeError)
        self.assertIn("超时前没有看到弹窗或日志记录", str(result["error"]))
        self.assertEqual(result["stopped"], [("handoff", 901, 2), ("two_second", 900, 3)])

    def test_main_requires_session_outcome_for_continue_verification(self) -> None:
        result = self._run_main_with_mocks(
            self._main_args(),
            diagnostics_rows=[{"event": "overlay_created", "process_name": "Feishu.exe", "pid": 200}],
            entry_rows=[
                {
                    "process_name": "Feishu.exe",
                    "process_path": "D:/Feishu/Feishu.exe",
                    "pid": 200,
                    "decision": "continue",
                    "intention_category": "回复消息",
                    "intention": "回复一条紧急消息",
                    "session_outcome": "",
                    "duration_seconds": 3,
                    "timestamp": "2026-06-09T10:00:00",
                },
            ],
            time_values=[100.0, 100.1, 100.2, 100.3],
        )

        self.assertIsInstance(result["error"], RuntimeError)
        self.assertIn("继续会话没有写入复盘结果", str(result["error"]))
        self.assertEqual(result["stopped"], [("handoff", 901, 2), ("two_second", 900, 3)])

    def test_main_allows_dismiss_verification_without_session_outcome(self) -> None:
        args = self._main_args()
        args[args.index("continue")] = "dismiss"
        result = self._run_main_with_mocks(
            args,
            diagnostics_rows=[{"event": "overlay_created", "process_name": "Feishu.exe", "pid": 200}],
            entry_rows=[
                {
                    "process_name": "Feishu.exe",
                    "process_path": "D:/Feishu/Feishu.exe",
                    "pid": 200,
                    "decision": "dismiss",
                    "intention_category": "回复消息",
                    "intention": "回复一条紧急消息",
                    "duration_seconds": 0,
                    "timestamp": "2026-06-09T10:00:00",
                },
            ],
            time_values=[100.0, 100.1, 100.2, 100.3],
        )

        self.assertEqual(result["exit_code"], 0)
        printed_lines = [call.args[0] for call in result["print"].call_args_list]
        self.assertIn("结果：先不用", printed_lines)
        self.assertIn("复盘：", printed_lines)

    def test_main_requires_log_decision_to_match_requested_decision(self) -> None:
        args = self._main_args()
        args[args.index("continue")] = "dismiss"
        result = self._run_main_with_mocks(
            args,
            diagnostics_rows=[{"event": "overlay_created", "process_name": "Feishu.exe", "pid": 200}],
            entry_rows=[
                {
                    "process_name": "Feishu.exe",
                    "process_path": "D:/Feishu/Feishu.exe",
                    "pid": 200,
                    "decision": "continue",
                    "intention_category": "回复消息",
                    "intention": "回复一条紧急消息",
                    "session_outcome": "完成了",
                    "duration_seconds": 3,
                    "timestamp": "2026-06-09T10:00:00",
                },
            ],
            time_values=[100.0, 100.1, 100.2, 100.3],
        )

        self.assertIsInstance(result["error"], RuntimeError)
        self.assertIn("日志结果与请求不一致", str(result["error"]))
        self.assertEqual(result["stopped"], [("handoff", 901, 2), ("two_second", 900, 3)])

    def test_main_requires_log_intention_to_match_requested_intention(self) -> None:
        result = self._run_main_with_mocks(
            self._main_args(),
            diagnostics_rows=[{"event": "overlay_created", "process_name": "Feishu.exe", "pid": 200}],
            entry_rows=[
                {
                    "process_name": "Feishu.exe",
                    "process_path": "D:/Feishu/Feishu.exe",
                    "pid": 200,
                    "decision": "continue",
                    "intention_category": "回复消息",
                    "intention": "随便看看",
                    "session_outcome": "完成了",
                    "duration_seconds": 3,
                    "timestamp": "2026-06-09T10:00:00",
                },
            ],
            time_values=[100.0, 100.1, 100.2, 100.3],
        )

        self.assertIsInstance(result["error"], RuntimeError)
        self.assertIn("弹窗没有写入请求的意图", str(result["error"]))
        self.assertEqual(result["stopped"], [("handoff", 901, 2), ("two_second", 900, 3)])

    def test_main_requires_duration_for_continue_verification(self) -> None:
        result = self._run_main_with_mocks(
            self._main_args(),
            diagnostics_rows=[{"event": "overlay_created", "process_name": "Feishu.exe", "pid": 200}],
            entry_rows=[
                {
                    "process_name": "Feishu.exe",
                    "process_path": "D:/Feishu/Feishu.exe",
                    "pid": 200,
                    "decision": "continue",
                    "intention_category": "回复消息",
                    "intention": "回复一条紧急消息",
                    "session_outcome": "完成了",
                    "duration_seconds": 0,
                    "timestamp": "2026-06-09T10:00:00",
                },
            ],
            time_values=[100.0, 100.1, 100.2, 100.3],
        )

        self.assertIsInstance(result["error"], RuntimeError)
        self.assertIn("继续会话没有写入前台停留时长", str(result["error"]))
        self.assertEqual(result["stopped"], [("handoff", 901, 2), ("two_second", 900, 3)])

    def test_main_rejects_nonnumeric_continue_duration_with_clear_error(self) -> None:
        result = self._run_main_with_mocks(
            self._main_args(),
            diagnostics_rows=[{"event": "overlay_created", "process_name": "Feishu.exe", "pid": 200}],
            entry_rows=[
                {
                    "process_name": "Feishu.exe",
                    "process_path": "D:/Feishu/Feishu.exe",
                    "pid": 200,
                    "decision": "continue",
                    "intention_category": "回复消息",
                    "intention": "回复一条紧急消息",
                    "session_outcome": "完成了",
                    "duration_seconds": "not-a-number",
                    "timestamp": "2026-06-09T10:00:00",
                },
            ],
            time_values=[100.0, 100.1, 100.2, 100.3],
        )

        self.assertIsInstance(result["error"], RuntimeError)
        self.assertIn("继续会话没有写入前台停留时长", str(result["error"]))
        self.assertEqual(result["stopped"], [("handoff", 901, 2), ("two_second", 900, 3)])

    def test_main_rejects_infinite_continue_duration_with_clear_error(self) -> None:
        result = self._run_main_with_mocks(
            self._main_args(),
            diagnostics_rows=[{"event": "overlay_created", "process_name": "Feishu.exe", "pid": 200}],
            entry_rows=[
                {
                    "process_name": "Feishu.exe",
                    "process_path": "D:/Feishu/Feishu.exe",
                    "pid": 200,
                    "decision": "continue",
                    "intention_category": "回复消息",
                    "intention": "回复一条紧急消息",
                    "session_outcome": "完成了",
                    "duration_seconds": float("inf"),
                    "timestamp": "2026-06-09T10:00:00",
                },
            ],
            time_values=[100.0, 100.1, 100.2, 100.3],
        )

        self.assertIsInstance(result["error"], RuntimeError)
        self.assertIn("继续会话没有写入前台停留时长", str(result["error"]))
        self.assertEqual(result["stopped"], [("handoff", 901, 2), ("two_second", 900, 3)])

    def test_main_rejects_boolean_continue_duration_with_clear_error(self) -> None:
        result = self._run_main_with_mocks(
            self._main_args(),
            diagnostics_rows=[{"event": "overlay_created", "process_name": "Feishu.exe", "pid": 200}],
            entry_rows=[
                {
                    "process_name": "Feishu.exe",
                    "process_path": "D:/Feishu/Feishu.exe",
                    "pid": 200,
                    "decision": "continue",
                    "intention_category": "回复消息",
                    "intention": "回复一条紧急消息",
                    "session_outcome": "完成了",
                    "duration_seconds": True,
                    "timestamp": "2026-06-09T10:00:00",
                },
            ],
            time_values=[100.0, 100.1, 100.2, 100.3],
        )

        self.assertIsInstance(result.get("error"), RuntimeError)
        self.assertIn("继续会话没有写入前台停留时长", str(result.get("error")))
        self.assertEqual(result["stopped"], [("handoff", 901, 2), ("two_second", 900, 3)])

    def test_main_requires_log_path_to_match_requested_process_path(self) -> None:
        result = self._run_main_with_mocks(
            self._main_args(),
            diagnostics_rows=[{"event": "overlay_created", "process_name": "Feishu.exe", "pid": 200}],
            entry_rows=[
                {
                    "process_name": "Feishu.exe",
                    "process_path": "D:/Other/Feishu.exe",
                    "pid": 200,
                    "decision": "continue",
                    "intention_category": "回复消息",
                    "intention": "回复一条紧急消息",
                    "session_outcome": "完成了",
                    "duration_seconds": 3,
                    "timestamp": "2026-06-09T10:00:00",
                },
            ],
            time_values=[100.0, 100.1, 100.2, 100.3],
        )

        self.assertIsInstance(result["error"], RuntimeError)
        self.assertIn("日志路径与请求不一致", str(result["error"]))
        self.assertEqual(result["stopped"], [("handoff", 901, 2), ("two_second", 900, 3)])

    def test_main_allows_windows_equivalent_log_path(self) -> None:
        result = self._run_main_with_mocks(
            self._main_args(),
            diagnostics_rows=[{"event": "overlay_created", "process_name": "Feishu.exe", "pid": 200}],
            entry_rows=[
                {
                    "process_name": "Feishu.exe",
                    "process_path": r"\\?\D:\Feishu\Feishu.exe",
                    "pid": 200,
                    "decision": "continue",
                    "intention_category": "回复消息",
                    "intention": "回复一条紧急消息",
                    "session_outcome": "完成了",
                    "duration_seconds": 3,
                    "timestamp": "2026-06-09T10:00:00",
                },
            ],
            time_values=[100.0, 100.1, 100.2, 100.3],
        )

        self.assertEqual(result["exit_code"], 0)

    def test_main_uses_sys_argv_when_argv_is_none(self) -> None:
        diagnostics_rows, entry_rows = self._successful_main_rows()

        with patch.object(verify_live_rule.sys, "argv", ["verify_live_rule.py", *self._main_args()]):
            result = self._run_main_with_mocks(
                None,
                diagnostics_rows=diagnostics_rows,
                entry_rows=entry_rows,
                time_values=[100.0, 100.1, 100.2, 100.3],
            )

        self.assertEqual(result["exit_code"], 0)
        result["find_window"].assert_called_once_with("飞书")


if __name__ == "__main__":
    unittest.main()
