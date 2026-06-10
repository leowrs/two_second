from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from two_second.diagnostics import DiagnosticsLogger


class DiagnosticsLoggerTests(unittest.TestCase):
    def test_diagnostics_logger_persists_chinese_payload_readably(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "diagnostics.jsonl"
            logger = DiagnosticsLogger(path)

            logger.log(
                "config_load_failed",
                path="D:/two_second/config.json",
                reason="JSON 格式无效",
            )

            text = path.read_text(encoding="utf-8")
            self.assertIn("JSON 格式无效", text)
            self.assertNotIn("\\u683c\\u5f0f", text)
            payload = json.loads(text)
            self.assertEqual(payload["event"], "config_load_failed")
            self.assertEqual(payload["reason"], "JSON 格式无效")
            self.assertIn("timestamp", payload)

    def test_diagnostics_logger_keeps_generated_timestamp_when_payload_contains_timestamp(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "diagnostics.jsonl"
            logger = DiagnosticsLogger(path)

            logger.log("overlay_created", timestamp="spoofed", process_name="Feishu.exe")

            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertNotEqual(payload["timestamp"], "spoofed")
            self.assertRegex(payload["timestamp"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}$")
            self.assertEqual(payload["event"], "overlay_created")
            self.assertEqual(payload["process_name"], "Feishu.exe")

    def test_diagnostics_logger_serializes_concurrent_writes_as_complete_jsonl_rows(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "diagnostics.jsonl"
            logger = DiagnosticsLogger(path)

            threads = [
                threading.Thread(
                    target=logger.log,
                    args=("worker_event",),
                    kwargs={"index": index, "message": f"第 {index} 条"},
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
            self.assertEqual({row["event"] for row in rows}, {"worker_event"})
            self.assertEqual({row["index"] for row in rows}, set(range(20)))
            self.assertEqual({row["message"] for row in rows}, {f"第 {index} 条" for index in range(20)})

    def test_diagnostics_logger_records_write_error_without_crashing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            logger = DiagnosticsLogger(Path(temp_dir) / "diagnostics.jsonl")

            with patch.object(Path, "open", side_effect=OSError("locked")):
                written = logger.log("overlay_created", process_name="Feishu.exe")

            self.assertFalse(written)
            self.assertEqual(logger.last_write_error, "locked")
            self.assertEqual(logger.write_error_count, 1)

    def test_diagnostics_logger_clears_stale_write_error_after_success(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            logger = DiagnosticsLogger(Path(temp_dir) / "diagnostics.jsonl")

            with patch.object(Path, "open", side_effect=OSError("locked")):
                logger.log("overlay_created", process_name="Feishu.exe")

            written = logger.log("overlay_created", process_name="Feishu.exe")

            self.assertTrue(written)
            self.assertEqual(logger.last_write_error, "")
            self.assertEqual(logger.write_error_count, 1)

    def test_diagnostics_logger_rejects_unserializable_payload_without_crashing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "diagnostics.jsonl"
            logger = DiagnosticsLogger(path)

            written = logger.log("bad_payload", lock=threading.Lock())

            self.assertFalse(written)
            self.assertIn("not JSON serializable", logger.last_write_error)
            self.assertEqual(logger.write_error_count, 1)
            self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
