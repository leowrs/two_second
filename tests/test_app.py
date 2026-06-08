from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from two_second.app import _show_config_load_error, run_app
from two_second.config import ConfigLoadError
from two_second.models import Rule


class AppStartupTests(unittest.TestCase):
    def test_run_app_reports_data_dir_creation_failure_before_starting_ui(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "missing" / "nested"

            with patch.object(Path, "mkdir", side_effect=OSError("access denied")):
                with patch("two_second.app._show_startup_error") as show_error:
                    with patch("two_second.ui.tk.Tk") as root_cls:
                        with self.assertRaises(SystemExit) as raised:
                            run_app(data_dir)

            self.assertEqual(raised.exception.code, 2)
            show_error.assert_called_once()
            self.assertIn("数据目录无法创建", show_error.call_args.args[0])
            self.assertIn("access denied", show_error.call_args.args[0])
            root_cls.assert_not_called()

    def test_run_app_reports_corrupt_config_before_starting_ui(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            (data_dir / "config.json").write_text('{"rules": [', encoding="utf-8")

            with patch("two_second.app._show_config_load_error") as show_error:
                with patch("two_second.ui.tk.Tk") as root_cls:
                    with self.assertRaises(SystemExit) as raised:
                        run_app(data_dir)

            self.assertEqual(raised.exception.code, 2)
            show_error.assert_called_once()
            root_cls.assert_not_called()

            diagnostics_path = data_dir / "diagnostics.jsonl"
            diagnostics = [
                json.loads(line)
                for line in diagnostics_path.read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(diagnostics[0]["event"], "config_load_failed")
            self.assertEqual(diagnostics[0]["path"], str(data_dir / "config.json"))

    def test_run_app_reports_missing_config_initial_write_failure_before_starting_ui(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)

            with patch("two_second.config.write_json_atomically", side_effect=OSError("disk full")):
                with patch("two_second.app._show_config_load_error") as show_error:
                    with patch("two_second.ui.tk.Tk") as root_cls:
                        with self.assertRaises(SystemExit) as raised:
                            run_app(data_dir)

            self.assertEqual(raised.exception.code, 2)
            show_error.assert_called_once()
            root_cls.assert_not_called()

            diagnostics_path = data_dir / "diagnostics.jsonl"
            diagnostics = [
                json.loads(line)
                for line in diagnostics_path.read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(diagnostics[0]["event"], "config_load_failed")
            self.assertEqual(diagnostics[0]["path"], str(data_dir / "config.json"))
            self.assertIn("disk full", diagnostics[0]["reason"])

    def test_run_app_logs_nonfatal_config_migration_write_failure(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            config_path = data_dir / "config.json"
            config_path.write_text(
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

            class FakeApp:
                def __init__(self, config_store, log_store, diagnostics=None) -> None:
                    self.rules = config_store.load()

                def run(self) -> None:
                    return None

            with patch("two_second.config.write_json_atomically", side_effect=OSError("disk full")):
                with patch("two_second.app.TwoSecondApp", FakeApp):
                    run_app(data_dir)

            diagnostics = [
                json.loads(line)
                for line in (data_dir / "diagnostics.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(diagnostics[0]["event"], "config_migration_write_failed")
            self.assertEqual(diagnostics[0]["path"], str(config_path))
            self.assertIn("disk full", diagnostics[0]["reason"])

    def test_run_app_shows_user_visible_corrupt_config_details(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            config_path = data_dir / "config.json"
            config_path.write_text('{"rules": [', encoding="utf-8")

            with patch("two_second.app.messagebox.showerror") as show_error:
                with patch("two_second.ui.tk.Tk") as root_cls:
                    with self.assertRaises(SystemExit) as raised:
                        run_app(data_dir)

            self.assertEqual(raised.exception.code, 2)
            root_cls.assert_not_called()
            show_error.assert_called_once()
            title, body = show_error.call_args.args
            self.assertEqual(title, "配置文件无法读取")
            self.assertIn("无法读取配置文件", body)
            self.assertIn(str(config_path), body)
            self.assertIn("JSON 格式无效", body)

    def test_run_app_does_not_preload_config_before_constructing_ui(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir)
            (data_dir / "config.json").write_text('{"rules": []}', encoding="utf-8")

            class FakeApp:
                def __init__(self, config_store, log_store, diagnostics=None) -> None:
                    self.rules = config_store.load()

                def run(self) -> None:
                    return None

            with patch("two_second.app.TwoSecondApp", FakeApp):
                with patch(
                    "two_second.config.ConfigStore.load",
                    return_value=[Rule.create(name="飞书", process_name="Feishu.exe")],
                ) as load:
                    run_app(data_dir)

            load.assert_called_once()

    def test_config_load_error_dialog_falls_back_to_stderr(self) -> None:
        error = ConfigLoadError(Path("config.json"), "JSON 格式无效")

        with patch("two_second.app.messagebox.showerror", side_effect=RuntimeError("no display")):
            with patch("two_second.app.sys.stderr") as stderr:
                _show_config_load_error(error)

        self.assertTrue(stderr.write.called)
        stderr_output = "".join(str(call.args[0]) for call in stderr.write.call_args_list)
        self.assertIn("无法读取配置文件 config.json: JSON 格式无效", stderr_output)
        self.assertIn("请修复或备份后删除该文件，再重新启动 two_second。", stderr_output)


if __name__ == "__main__":
    unittest.main()
