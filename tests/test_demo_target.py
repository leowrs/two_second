from __future__ import annotations

import unittest
from unittest.mock import patch

from scripts import demo_target


class DemoTargetScriptTests(unittest.TestCase):
    def test_main_sleeps_for_requested_seconds(self) -> None:
        with (
            patch("scripts.demo_target.sys.argv", ["demo_target.py", "2"]),
            patch("scripts.demo_target.print") as print_,
            patch("scripts.demo_target.time.sleep") as sleep,
        ):
            demo_target.main()

        print_.assert_called_once_with("示例目标进程将保持 2 秒。")
        sleep.assert_called_once_with(2)

    def test_main_allows_max_seconds(self) -> None:
        seconds = demo_target.MAX_DEMO_TARGET_SECONDS
        with (
            patch("scripts.demo_target.sys.argv", ["demo_target.py", str(seconds)]),
            patch("scripts.demo_target.print") as print_,
            patch("scripts.demo_target.time.sleep") as sleep,
        ):
            demo_target.main()

        print_.assert_called_once_with(f"示例目标进程将保持 {seconds} 秒。")
        sleep.assert_called_once_with(seconds)

    def test_main_rejects_negative_seconds_without_sleeping(self) -> None:
        with (
            patch("scripts.demo_target.sys.argv", ["demo_target.py", "-1"]),
            patch("scripts.demo_target.time.sleep") as sleep,
            self.assertRaises(SystemExit) as raised,
        ):
            demo_target.main()

        self.assertEqual(raised.exception.code, 2)
        sleep.assert_not_called()

    def test_main_rejects_non_integer_seconds_without_sleeping(self) -> None:
        for value in ("abc", "1.5"):
            with self.subTest(value=value):
                with (
                    patch("scripts.demo_target.sys.argv", ["demo_target.py", value]),
                    patch("scripts.demo_target.time.sleep") as sleep,
                    self.assertRaises(SystemExit) as raised,
                ):
                    demo_target.main()

                self.assertEqual(raised.exception.code, 2)
                sleep.assert_not_called()

    def test_main_rejects_overlarge_seconds_without_sleeping(self) -> None:
        seconds = demo_target.MAX_DEMO_TARGET_SECONDS + 1
        with (
            patch("scripts.demo_target.sys.argv", ["demo_target.py", str(seconds)]),
            patch("scripts.demo_target.time.sleep") as sleep,
            self.assertRaises(SystemExit) as raised,
        ):
            demo_target.main()

        self.assertEqual(raised.exception.code, 2)
        sleep.assert_not_called()
