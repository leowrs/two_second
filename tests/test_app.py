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


if __name__ == "__main__":
    unittest.main()
