from __future__ import annotations

import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from two_second.activity_log import ActivityLogStore
from two_second.engine import InterventionEngine
from two_second.models import (
    Decision,
    InterventionRequest,
    InterventionResponse,
    MonitorEvent,
    MonitorEventKind,
    ProcessInfo,
    Rule,
    SESSION_OUTCOME_COMPLETED,
    SUPPORTED_INTENTION_CATEGORIES,
)


class AutoContinueGate:
    def present(self, request: InterventionRequest) -> InterventionResponse:
        return InterventionResponse(
            decision=Decision.CONTINUE,
            intention="做一次简短聚焦检查",
            intention_category=SUPPORTED_INTENTION_CATEGORIES[2],
        )

    def review_session(self, _entry: object) -> str:
        return SESSION_OUTCOME_COMPLETED


class NoopController:
    def terminate(self, process: ProcessInfo) -> bool:
        return False


def main() -> int:
    with tempfile.TemporaryDirectory() as temp_dir:
        log_store = ActivityLogStore(Path(temp_dir) / "interventions.jsonl")
        engine = InterventionEngine(
            gate=AutoContinueGate(),
            log_store=log_store,
            process_controller=NoopController(),
        )
        engine.update_rules(
            [
                Rule.create(
                    name="记事本冒烟测试",
                    process_name="notepad.exe",
                    cooldown_seconds=0,
                    delay_seconds=0,
                    kill_on_dismiss=False,
                )
            ]
        )

        start = datetime(2026, 4, 21, 16, 0, 0)
        with patch("two_second.engine.datetime") as fake_datetime:
            fake_datetime.now.return_value = start + timedelta(seconds=3)
            first_entries = engine.handle_event(
                MonitorEvent(
                    kind=MonitorEventKind.FOREGROUND,
                    process=ProcessInfo(pid=1234, name="notepad.exe", exe_path="C:\\Windows\\notepad.exe"),
                    occurred_at=start,
                )
            )
        if first_entries:
            raise RuntimeError("前台会话结束前不应提前写入日志。")

        end = start + timedelta(seconds=48)
        second_entries = engine.handle_event(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=4321, name="Code.exe", exe_path="C:\\Code.exe"),
                occurred_at=end,
            )
        )
        if len(second_entries) != 1:
            raise RuntimeError("冒烟测试没有产出完整的会话记录。")
        entry = second_entries[0]
        if entry.decision != "continue" or entry.duration_seconds != 45:
            raise RuntimeError(f"冒烟测试日志不符合预期：{entry.to_dict()}")
        if entry.intention_category != SUPPORTED_INTENTION_CATEGORIES[2]:
            raise RuntimeError(f"冒烟测试没有记录受支持的意图类别：{entry.to_dict()}")
        if entry.session_outcome != SESSION_OUTCOME_COMPLETED:
            raise RuntimeError(f"冒烟测试没有记录复盘结果：{entry.to_dict()}")

        print("冒烟测试通过。")
        print(f"进程：{entry.process_name}")
        print(f"类别：{entry.intention_category}")
        print(f"意图：{entry.intention}")
        print(f"复盘：{entry.session_outcome}")
        print(f"时长：{entry.duration_seconds}秒")
        print(f"日志文件：{log_store.path}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
