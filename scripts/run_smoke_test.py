from __future__ import annotations

import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from two_second.activity_log import ActivityLogStore
from two_second.engine import InterventionEngine
from two_second.models import Decision, InterventionRequest, Rule
from two_second.monitor import ProcessMonitor
from two_second.process_control import PsutilProcessController


class AutoDismissGate:
    def present(self, request: InterventionRequest) -> Decision:
        return Decision.DISMISS


def main() -> int:
    with tempfile.TemporaryDirectory() as temp_dir:
        log_store = ActivityLogStore(Path(temp_dir) / "interventions.jsonl")
        engine = InterventionEngine(
            gate=AutoDismissGate(),
            log_store=log_store,
            process_controller=PsutilProcessController(),
        )
        engine.update_rules(
            [
                Rule.create(
                    name="Smoke Python",
                    process_name=Path(sys.executable).name,
                    process_path=str(Path(sys.executable)),
                    cooldown_seconds=0,
                    delay_seconds=0,
                )
            ]
        )

        monitor = ProcessMonitor(engine.maybe_handle_process_start, poll_interval=0.2)
        monitor.start()
        time.sleep(0.6)

        child = subprocess.Popen(
            [sys.executable, str(ROOT / "scripts" / "demo_target.py"), "20"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            child.wait(timeout=8)
        except subprocess.TimeoutExpired as error:
            monitor.stop()
            child.kill()
            raise RuntimeError("Smoke test target was not terminated by two_second.") from error
        finally:
            monitor.stop()

        entries = log_store.read_recent(limit=10)
        if not entries:
            raise RuntimeError("Smoke test found no intervention log entries.")
        last = entries[-1]
        if last.pid != child.pid or last.decision != "dismiss" or not last.terminated:
            raise RuntimeError(f"Unexpected smoke test log entry: {last.to_dict()}")

        print("Smoke test passed.")
        print(f"Target pid: {child.pid}")
        print(f"Decision: {last.decision}")
        print(f"Log file: {log_store.path}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
