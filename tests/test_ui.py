from __future__ import annotations

import queue
import unittest
from datetime import datetime
from unittest.mock import patch

from two_second.models import (
    Decision,
    MonitorEvent,
    MonitorEventKind,
    ProcessInfo,
    Rule,
    SUPPORTED_INTENTION_CATEGORIES,
)
from two_second.ui import (
    InterventionOverlay,
    TkInterventionGate,
    TwoSecondApp,
    _build_summary_text,
    _display_intention,
    _format_high_risk_hours,
    _format_today_receipt,
    _format_target_effectiveness,
    _first_success_prefill_values,
    _is_valid_time_text,
    _preserved_temporary_exception_until,
)


class FakeVar:
    def __init__(self, value: str = "") -> None:
        self.value = value

    def get(self) -> str:
        return self.value

    def set(self, value: str) -> None:
        self.value = value


class FakeButton:
    def __init__(self) -> None:
        self.state = "disabled"
        self.text = ""

    def configure(self, **kwargs: str) -> None:
        if "state" in kwargs:
            self.state = kwargs["state"]
        if "text" in kwargs:
            self.text = kwargs["text"]

    def cget(self, key: str) -> str:
        if key == "state":
            return self.state
        if key == "text":
            return self.text
        raise KeyError(key)


class FakeRoot:
    def __init__(self) -> None:
        self.after_calls: list[tuple[int, object]] = []
        self.destroyed = False

    def after(self, delay_ms: int, callback: object) -> None:
        self.after_calls.append((delay_ms, callback))

    def destroy(self) -> None:
        self.destroyed = True


class RecordingDiagnostics:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, object]]] = []

    def log(self, event: str, **payload: object) -> bool:
        self.events.append((event, payload))
        return True


class FakeLogStore:
    def read_recent(self, limit: int = 200) -> list[object]:
        return []

    def summarize(self) -> dict[str, object]:
        return _empty_summary(
            write_error="disk full",
            write_error_count=1,
        )


class RaisingProcessEngine:
    active_session = None

    def handle_event(self, event: object) -> list[object]:
        raise OSError("disk full")

    def finalize_active_session(self, now: datetime) -> list[object]:
        return []


class FlakyProcessEngine:
    active_session = None

    def __init__(self) -> None:
        self.handled_pids: list[int] = []
        self.fail_once = True

    def handle_event(self, event: MonitorEvent) -> list[object]:
        self.handled_pids.append(event.process.pid)
        if self.fail_once:
            self.fail_once = False
            raise OSError("disk full")
        return []

    def finalize_active_session(self, now: datetime) -> list[object]:
        return []


class RaisingActiveSessionEngine:
    active_session = None

    def check_active_session(self, now: datetime) -> list[object]:
        raise OSError("disk full")


class EmptyActiveSessionEngine:
    active_session = None

    def check_active_session(self, now: datetime) -> list[object]:
        return []

    def finalize_active_session(self, now: datetime) -> list[object]:
        return []


class RaisingFinalizeSessionEngine:
    active_session = object()

    def finalize_active_session(self, now: datetime) -> list[object]:
        raise OSError("disk full")


class FinalizingEngine:
    active_session = object()

    def __init__(self) -> None:
        self.finalize_calls: list[datetime] = []

    def finalize_active_session(self, now: datetime) -> list[object]:
        self.finalize_calls.append(now)
        self.active_session = None
        return []


class FakeMonitor:
    def __init__(
        self,
        *,
        fail_on_start: bool = False,
        fail_on_stop: bool = False,
        startup_warning: str = "",
    ) -> None:
        self.fail_on_start = fail_on_start
        self.fail_on_stop = fail_on_stop
        self.startup_warning = startup_warning
        self.started = False
        self.stopped = False

    @property
    def running(self) -> bool:
        return self.started and not self.stopped

    def start(self) -> None:
        if self.fail_on_start:
            raise RuntimeError("monitor failed")
        self.started = True
        self.stopped = False

    def stop(self) -> None:
        self.stopped = True
        if self.fail_on_stop:
            raise RuntimeError("stop failed")


class FailingConfigStore:
    def __init__(self) -> None:
        self.attempted_rules: list[Rule] = []

    def save(self, rules: list[Rule]) -> None:
        self.attempted_rules = list(rules)
        raise OSError("disk full")


class RecordingEngine:
    def __init__(self) -> None:
        self.updated_rules: list[list[Rule]] = []

    def update_rules(self, rules: list[Rule]) -> None:
        self.updated_rules.append(list(rules))


class FakeRuleTable:
    def __init__(self) -> None:
        self.selections: list[str] = []

    def selection_set(self, item_id: str) -> None:
        self.selections.append(item_id)


class FakeText:
    def __init__(self, value: str = "") -> None:
        self.value = value

    def get(self, start: str, end: str) -> str:
        return self.value

    def delete(self, start: str, end: str) -> None:
        self.value = ""

    def insert(self, index: str, text: str) -> None:
        self.value += text


def _empty_summary(**overrides: object) -> dict[str, object]:
    summary: dict[str, object] = {
        "today_total": 0,
        "today_continue": 0,
        "today_dismiss": 0,
        "today_tracked_seconds": 0,
        "today_impulse_opens": 0,
        "today_balance_score": 0,
        "total": 0,
        "continue": 0,
        "dismiss": 0,
        "tracked_seconds": 0,
        "impulse_opens": 0,
        "review_completed": 0,
        "review_drifted": 0,
        "review_unnecessary": 0,
        "top_categories": [],
        "top_targets": [],
        "target_effectiveness": [],
        "high_risk_hours": [],
    }
    return {**summary, **overrides}


class OverlayLogicTests(unittest.TestCase):
    def _make_overlay(self) -> InterventionOverlay:
        overlay = object.__new__(InterventionOverlay)
        overlay._category_var = FakeVar()
        overlay._intention_var = FakeVar()
        overlay._validation_var = FakeVar()
        overlay._continue_button = FakeButton()
        overlay._countdown_complete = False
        overlay._remaining_ms = 2000
        overlay._response = None
        overlay.grab_release = lambda: None
        overlay.destroy = lambda: None
        return overlay

    def test_continue_stays_disabled_until_category_selected_and_countdown_finishes(self) -> None:
        overlay = self._make_overlay()

        overlay._refresh_continue_state()
        self.assertEqual(overlay._continue_button.state, "disabled")
        self.assertEqual(overlay._validation_var.get(), "先选择一个意图类别。")

        overlay._category_var.set(SUPPORTED_INTENTION_CATEGORIES[0])
        overlay._refresh_continue_state()
        self.assertEqual(overlay._continue_button.state, "disabled")
        self.assertIn("再等 2 秒", overlay._validation_var.get())

        overlay._countdown_complete = True
        overlay._refresh_continue_state()
        self.assertEqual(overlay._continue_button.state, "disabled")
        self.assertEqual(
            overlay._validation_var.get(),
            "继续前先写清楚当前要做的事。",
        )

        overlay._intention_var.set("回复老板一条消息")
        overlay._refresh_continue_state()
        self.assertEqual(overlay._continue_button.state, "normal")
        self.assertEqual(
            overlay._validation_var.get(),
            "可以继续了。继续后会开始记录这次前台使用时长。",
        )

    def test_choose_requires_supported_category_and_persists_category_and_text(self) -> None:
        overlay = self._make_overlay()
        overlay._intention_var.set("回复老板一条消息")

        overlay._choose(Decision.CONTINUE)
        self.assertIsNone(overlay._response)
        self.assertEqual(overlay._validation_var.get(), "先选择一个意图类别，再决定是否继续。")

        overlay._category_var.set(SUPPORTED_INTENTION_CATEGORIES[0])
        overlay._choose(Decision.CONTINUE)
        self.assertIsNotNone(overlay._response)
        assert overlay._response is not None
        self.assertEqual(overlay._response.decision, Decision.CONTINUE)
        self.assertEqual(overlay._response.intention_category, SUPPORTED_INTENTION_CATEGORIES[0])
        self.assertEqual(overlay._response.intention, "回复老板一条消息")

    def test_dismiss_also_requires_supported_category(self) -> None:
        overlay = self._make_overlay()

        overlay._choose(Decision.DISMISS)
        self.assertIsNone(overlay._response)

        overlay._category_var.set(SUPPORTED_INTENTION_CATEGORIES[-1])
        overlay._choose(Decision.DISMISS)
        self.assertEqual(overlay._response.intention_category, SUPPORTED_INTENTION_CATEGORIES[-1])

    def test_continue_requires_text_intention_but_dismiss_does_not(self) -> None:
        overlay = self._make_overlay()
        overlay._category_var.set(SUPPORTED_INTENTION_CATEGORIES[1])
        overlay._countdown_complete = True

        overlay._choose(Decision.CONTINUE)
        self.assertIsNone(overlay._response)
        self.assertEqual(
            overlay._validation_var.get(),
            "继续前先写清楚当前要做的事。",
        )

        overlay._choose(Decision.DISMISS)
        self.assertIsNotNone(overlay._response)
        assert overlay._response is not None
        self.assertEqual(overlay._response.decision, Decision.DISMISS)
        self.assertEqual(overlay._response.intention, "")

    def test_quick_intention_fills_text_and_refreshes_continue_state(self) -> None:
        overlay = self._make_overlay()
        overlay._category_var.set(SUPPORTED_INTENTION_CATEGORIES[2])
        overlay._countdown_complete = True

        overlay._apply_quick_intention("查一条通知")

        self.assertEqual(overlay._intention_var.get(), "查一条通知")
        self.assertEqual(overlay._continue_button.state, "normal")


class TkInterventionGateTests(unittest.TestCase):
    def test_auto_decision_delay_falls_back_for_negative_values(self) -> None:
        with patch.dict(
            "two_second.ui.os.environ",
            {"TWO_SECOND_AUTO_DECISION_DELAY_MS": "-1"},
            clear=False,
        ):
            gate = TkInterventionGate(object())

        self.assertEqual(gate._auto_decision_delay_ms, 700)

    def test_auto_decision_delay_falls_back_for_nonnumeric_values(self) -> None:
        with patch.dict(
            "two_second.ui.os.environ",
            {"TWO_SECOND_AUTO_DECISION_DELAY_MS": "soon"},
            clear=False,
        ):
            gate = TkInterventionGate(object())

        self.assertEqual(gate._auto_decision_delay_ms, 700)

    def test_auto_decision_delay_allows_zero_values(self) -> None:
        with patch.dict(
            "two_second.ui.os.environ",
            {"TWO_SECOND_AUTO_DECISION_DELAY_MS": "0"},
            clear=False,
        ):
            gate = TkInterventionGate(object())

        self.assertEqual(gate._auto_decision_delay_ms, 0)

    def test_auto_decision_delay_allows_positive_values(self) -> None:
        with patch.dict(
            "two_second.ui.os.environ",
            {"TWO_SECOND_AUTO_DECISION_DELAY_MS": "1200"},
            clear=False,
        ):
            gate = TkInterventionGate(object())

        self.assertEqual(gate._auto_decision_delay_ms, 1200)


class AppPollingTests(unittest.TestCase):
    def _make_app(self, engine: object) -> TwoSecondApp:
        app = object.__new__(TwoSecondApp)
        app.root = FakeRoot()
        app.status_var = FakeVar()
        app.summary_details_var = FakeVar()
        app.active_session_var = FakeVar()
        app.log_store = FakeLogStore()
        app.diagnostics = RecordingDiagnostics()
        app._engine = engine
        app._event_queue = queue.Queue()
        return app

    def test_drain_process_events_reports_storage_error_and_keeps_polling(self) -> None:
        app = self._make_app(RaisingProcessEngine())
        app._event_queue.put(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=42, name="Feishu.exe"),
            )
        )

        app._drain_process_events()

        self.assertIn("本地数据暂时无法写入：disk full", app.status_var.get())
        self.assertIn("活动记录暂时无法写入：disk full", app.summary_details_var.get())
        self.assertEqual(app.root.after_calls[0][0], 250)
        self.assertEqual(getattr(app.root.after_calls[0][1], "__name__", ""), "_drain_process_events")
        self.assertIn(
            (
                "local_data_write_failed",
                {
                    "operation": "process_events",
                    "reason": "disk full",
                },
            ),
            app.diagnostics.events,
        )

    def test_drain_process_events_retries_failed_event_before_later_events(self) -> None:
        engine = FlakyProcessEngine()
        app = self._make_app(engine)
        app._event_queue.put(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=42, name="Feishu.exe"),
            )
        )
        app._event_queue.put(
            MonitorEvent(
                kind=MonitorEventKind.FOREGROUND,
                process=ProcessInfo(pid=43, name="Slack.exe"),
            )
        )

        app._drain_process_events()
        app._drain_process_events()

        self.assertEqual(engine.handled_pids, [42, 42, 43])
        self.assertTrue(app._event_queue.empty())

    def test_refresh_active_session_status_reports_storage_error_and_keeps_polling(self) -> None:
        app = self._make_app(RaisingActiveSessionEngine())

        app._refresh_active_session_status()

        self.assertIn("本地数据暂时无法写入：disk full", app.status_var.get())
        self.assertIn("活动记录暂时无法写入：disk full", app.summary_details_var.get())
        self.assertEqual(app.root.after_calls[0][0], 500)
        self.assertEqual(getattr(app.root.after_calls[0][1], "__name__", ""), "_refresh_active_session_status")
        self.assertIn(
            (
                "local_data_write_failed",
                {
                    "operation": "active_session_status",
                    "reason": "disk full",
                },
            ),
            app.diagnostics.events,
        )

    def test_drain_process_events_does_not_reschedule_after_close(self) -> None:
        app = self._make_app(RaisingProcessEngine())
        app._monitor = FakeMonitor()
        app._foreground_monitor = FakeMonitor()

        app._handle_close()
        app.root.after_calls.clear()
        app._drain_process_events()

        self.assertEqual(app.root.after_calls, [])

    def test_refresh_active_session_status_does_not_reschedule_after_close(self) -> None:
        app = self._make_app(EmptyActiveSessionEngine())
        app._monitor = FakeMonitor()
        app._foreground_monitor = FakeMonitor()

        app._handle_close()
        app.root.after_calls.clear()
        app._refresh_active_session_status()

        self.assertEqual(app.root.after_calls, [])


class AppMonitoringLifecycleTests(unittest.TestCase):
    def _make_app(self, process_monitor: FakeMonitor, foreground_monitor: FakeMonitor) -> TwoSecondApp:
        app = object.__new__(TwoSecondApp)
        app.root = FakeRoot()
        app.status_var = FakeVar()
        app.monitor_button = FakeButton()
        app.diagnostics = RecordingDiagnostics()
        app._engine = EmptyActiveSessionEngine()
        app._monitor = process_monitor
        app._foreground_monitor = foreground_monitor
        return app

    def test_start_monitoring_stops_process_monitor_when_foreground_monitor_start_fails(self) -> None:
        process_monitor = FakeMonitor()
        foreground_monitor = FakeMonitor(fail_on_start=True)
        app = self._make_app(process_monitor, foreground_monitor)

        app.start_monitoring()

        self.assertTrue(process_monitor.stopped)
        self.assertFalse(process_monitor.running)
        self.assertFalse(foreground_monitor.running)
        self.assertEqual(app.monitor_button.cget("text"), "开始监控")
        self.assertIn("监控启动失败：monitor failed", app.status_var.get())
        self.assertIn(
            (
                "monitoring_start_failed",
                {"reason": "monitor failed"},
            ),
            app.diagnostics.events,
        )

    def test_start_monitoring_surfaces_degraded_monitor_start(self) -> None:
        process_monitor = FakeMonitor(startup_warning="初始进程快照失败：snapshot failed")
        foreground_monitor = FakeMonitor()
        app = self._make_app(process_monitor, foreground_monitor)

        app.start_monitoring()

        self.assertEqual(app.monitor_button.cget("text"), "停止监控")
        self.assertIn("监控已启动，但初始状态读取不完整", app.status_var.get())
        self.assertIn("初始进程快照失败：snapshot failed", app.status_var.get())

    def test_stop_monitoring_attempts_both_monitors_when_first_stop_fails(self) -> None:
        process_monitor = FakeMonitor(fail_on_stop=True)
        foreground_monitor = FakeMonitor()
        app = self._make_app(process_monitor, foreground_monitor)
        process_monitor.started = True
        foreground_monitor.started = True

        app.stop_monitoring()

        self.assertTrue(process_monitor.stopped)
        self.assertTrue(foreground_monitor.stopped)
        self.assertEqual(app.monitor_button.cget("text"), "开始监控")
        self.assertIn("监控停止时遇到问题：stop failed", app.status_var.get())
        self.assertIn(
            (
                "monitoring_stop_failed",
                {
                    "operation": "stop_monitoring",
                    "reason": "stop failed",
                },
            ),
            app.diagnostics.events,
        )

    def test_handle_close_attempts_both_monitors_and_destroys_window_when_stop_fails(self) -> None:
        process_monitor = FakeMonitor(fail_on_stop=True)
        foreground_monitor = FakeMonitor()
        app = self._make_app(process_monitor, foreground_monitor)
        process_monitor.started = True
        foreground_monitor.started = True

        app._handle_close()

        self.assertTrue(process_monitor.stopped)
        self.assertTrue(foreground_monitor.stopped)
        self.assertTrue(app.root.destroyed)
        self.assertIn(
            (
                "monitoring_stop_failed",
                {
                    "operation": "handle_close",
                    "reason": "stop failed",
                },
            ),
            app.diagnostics.events,
        )

    def test_handle_close_finalizes_active_session_before_destroying_window(self) -> None:
        engine = FinalizingEngine()
        app = self._make_app(FakeMonitor(), FakeMonitor())
        app._engine = engine

        with patch("two_second.ui.datetime") as fake_datetime:
            closed_at = datetime(2026, 4, 21, 11, 2, 0)
            fake_datetime.now.return_value = closed_at
            app._handle_close()

        self.assertEqual(engine.finalize_calls, [closed_at])
        self.assertTrue(app.root.destroyed)

    def test_handle_close_reports_finalize_error_and_still_destroys_window(self) -> None:
        app = self._make_app(FakeMonitor(), FakeMonitor())
        app._engine = RaisingFinalizeSessionEngine()
        app.log_store = FakeLogStore()
        app.summary_details_var = FakeVar()

        app._handle_close()

        self.assertIn("本地数据暂时无法写入：disk full", app.status_var.get())
        self.assertTrue(app.root.destroyed)
        self.assertIn(
            (
                "local_data_write_failed",
                {
                    "operation": "finalize_active_session",
                    "reason": "disk full",
                },
            ),
            app.diagnostics.events,
        )


class AppConfigSaveFailureTests(unittest.TestCase):
    def _make_app(self, rules: list[Rule], selected_rule_id: str | None = None) -> TwoSecondApp:
        app = object.__new__(TwoSecondApp)
        app.root = FakeRoot()
        app.config_store = FailingConfigStore()
        app.diagnostics = RecordingDiagnostics()
        app.status_var = FakeVar()
        app.rule_table = FakeRuleTable()
        app._engine = RecordingEngine()
        app.rules = list(rules)
        app.selected_rule_id = selected_rule_id
        app.name_var = FakeVar("新增规则")
        app.process_name_var = FakeVar("NewApp.exe")
        app.process_path_var = FakeVar("")
        app.prompt_title_var = FakeVar("先停两秒")
        app.delay_var = FakeVar("0")
        app.cooldown_var = FakeVar("0")
        app.reintervention_var = FakeVar("0")
        app.daily_limit_var = FakeVar("0")
        app.snooze_minutes_var = FakeVar("15")
        app.active_start_time_var = FakeVar("")
        app.active_end_time_var = FakeVar("")
        app.continue_label_var = FakeVar("继续使用")
        app.dismiss_label_var = FakeVar("先不用")
        app.enabled_var = FakeVar(True)
        app.kill_on_dismiss_var = FakeVar(False)
        app.prompt_body_text = FakeText("你刚打开了 {app}。现在具体要做什么？")
        return app

    def test_save_rule_rolls_back_memory_when_config_write_fails(self) -> None:
        app = self._make_app([])

        app.save_rule()

        self.assertEqual(app.rules, [])
        self.assertIsNone(app.selected_rule_id)
        self.assertIn("配置暂时无法保存：disk full", app.status_var.get())
        self.assertEqual(app.rule_table.selections, [])
        self.assertEqual(app._engine.updated_rules, [])
        self.assertIn(
            (
                "local_data_write_failed",
                {
                    "operation": "save_rule",
                    "reason": "disk full",
                },
            ),
            app.diagnostics.events,
        )

    def test_delete_rule_rolls_back_memory_when_config_write_fails(self) -> None:
        rule = Rule.create(id="rule-1", name="微信", process_name="WeChat.exe")
        app = self._make_app([rule], selected_rule_id=rule.id)

        app.delete_rule()

        self.assertEqual(app.rules, [rule])
        self.assertEqual(app.selected_rule_id, rule.id)
        self.assertIn("配置暂时无法保存：disk full", app.status_var.get())
        self.assertEqual(app.rule_table.selections, [])
        self.assertEqual(app._engine.updated_rules, [])
        self.assertIn(
            (
                "local_data_write_failed",
                {
                    "operation": "delete_rule",
                    "reason": "disk full",
                },
            ),
            app.diagnostics.events,
        )

    def test_snooze_rule_rolls_back_memory_when_config_write_fails(self) -> None:
        rule = Rule.create(id="rule-1", name="微信", process_name="WeChat.exe")
        app = self._make_app([rule], selected_rule_id=rule.id)

        app.snooze_rule()

        self.assertEqual(app.rules, [rule])
        self.assertEqual(app.selected_rule_id, rule.id)
        self.assertIn("配置暂时无法保存：disk full", app.status_var.get())
        self.assertEqual(app.rule_table.selections, [])
        self.assertEqual(app._engine.updated_rules, [])
        self.assertIn(
            (
                "local_data_write_failed",
                {
                    "operation": "snooze_rule",
                    "reason": "disk full",
                },
            ),
            app.diagnostics.events,
        )

    def test_add_default_rule_pack_rolls_back_memory_when_config_write_fails(self) -> None:
        rule = Rule.create(id="rule-1", name="微信", process_name="WeChat.exe")
        app = self._make_app([rule], selected_rule_id=rule.id)

        app.add_default_rule_pack()

        self.assertEqual(app.rules, [rule])
        self.assertEqual(app.selected_rule_id, rule.id)
        self.assertIn("配置暂时无法保存：disk full", app.status_var.get())
        self.assertEqual(app.rule_table.selections, [])
        self.assertEqual(app._engine.updated_rules, [])
        self.assertGreater(len(app.config_store.attempted_rules), 1)
        self.assertIn(
            (
                "local_data_write_failed",
                {
                    "operation": "add_default_rule_pack",
                    "reason": "disk full",
                },
            ),
            app.diagnostics.events,
        )


class UiFormattingTests(unittest.TestCase):
    def test_display_intention_uses_uncategorized_fallback(self) -> None:
        self.assertEqual(_display_intention("", ""), "[未分类]")
        self.assertEqual(_display_intention("", "查点资料"), "[未分类] 查点资料")
        self.assertEqual(
            _display_intention(SUPPORTED_INTENTION_CATEGORIES[2], "查竞品资料"),
            "[查资料] 查竞品资料",
        )

    def test_build_summary_text_includes_totals_impulse_categories_and_targets(self) -> None:
        text = _build_summary_text(
            {
                "today_total": 3,
                "today_continue": 2,
                "today_dismiss": 1,
                "today_tracked_seconds": 65,
                "today_impulse_opens": 1,
                "today_balance_score": 61,
                "total": 7,
                "continue": 4,
                "dismiss": 3,
                "tracked_seconds": 125,
                "impulse_opens": 2,
                "review_completed": 1,
                "review_drifted": 1,
                "review_unnecessary": 0,
                "top_categories": [
                    {"category": "回复消息", "count": 3},
                    {"category": "无聊/拖延", "count": 2},
                ],
                "top_targets": [
                    {"target": "微信", "count": 4},
                    {"target": "浏览器", "count": 2},
                ],
                "target_effectiveness": [
                    {
                        "target": "微信",
                        "continue_rate": 50,
                        "dismiss_rate": 50,
                        "average_duration_seconds": 120,
                    },
                    {
                        "target": "浏览器",
                        "continue_rate": 100,
                        "dismiss_rate": 0,
                        "average_duration_seconds": 45,
                    },
                ],
                "high_risk_hours": [
                    {
                        "label": "22:00-22:59",
                        "impulse_rate": 75,
                        "continue_rate": 50,
                        "tracked_seconds": 180,
                    }
                ],
                "skipped_rows": 2,
            }
        )

        self.assertIn("今日 3 | 继续 2 | 放弃 1 | 冲动打开 1 | 平衡分 61 | 已记录 1分5秒", text)
        self.assertIn("总计 7 | 继续 4 | 放弃 3 | 冲动打开 2 | 已记录 2分5秒", text)
        self.assertIn("复盘：完成 1 | 跑偏 1 | 没必要 0", text)
        self.assertIn("高频类别：回复消息×3、无聊/拖延×2", text)
        self.assertIn("高频目标：微信×4、浏览器×2", text)
        self.assertIn("目标效果：微信 继续50% 放弃50% 均时2分0秒；浏览器 继续100% 放弃0% 均时45秒", text)
        self.assertIn("高风险时段：22:00-22:59 冲动75% 继续50% 记录3分0秒", text)
        self.assertIn("数据提醒：已跳过 2 条无法读取的历史记录", text)

    def test_build_summary_text_includes_read_error(self) -> None:
        text = _build_summary_text(
            {
                "today_total": 0,
                "today_continue": 0,
                "today_dismiss": 0,
                "today_tracked_seconds": 0,
                "today_impulse_opens": 0,
                "today_balance_score": 0,
                "total": 0,
                "continue": 0,
                "dismiss": 0,
                "tracked_seconds": 0,
                "impulse_opens": 0,
                "review_completed": 0,
                "review_drifted": 0,
                "review_unnecessary": 0,
                "top_categories": [],
                "top_targets": [],
                "target_effectiveness": [],
                "high_risk_hours": [],
                "read_error": "locked",
            }
        )

        self.assertIn("数据提醒：历史记录暂时无法读取：locked", text)

    def test_build_summary_text_includes_write_error(self) -> None:
        text = _build_summary_text(
            {
                "today_total": 0,
                "today_continue": 0,
                "today_dismiss": 0,
                "today_tracked_seconds": 0,
                "today_impulse_opens": 0,
                "today_balance_score": 0,
                "total": 0,
                "continue": 0,
                "dismiss": 0,
                "tracked_seconds": 0,
                "impulse_opens": 0,
                "review_completed": 0,
                "review_drifted": 0,
                "review_unnecessary": 0,
                "top_categories": [],
                "top_targets": [],
                "target_effectiveness": [],
                "high_risk_hours": [],
                "write_error": "disk full",
                "write_error_count": 2,
            }
        )

        self.assertIn("数据提醒：活动记录暂时无法写入：disk full（已失败 2 次）", text)

    def test_build_summary_text_falls_back_for_unusable_numeric_values(self) -> None:
        text = _build_summary_text(
            {
                "today_total": "bad",
                "today_continue": None,
                "today_dismiss": "1",
                "today_tracked_seconds": None,
                "today_impulse_opens": object(),
                "today_balance_score": "not-a-score",
                "total": "7",
                "continue": "bad",
                "dismiss": None,
                "tracked_seconds": object(),
                "impulse_opens": "2",
                "review_completed": None,
                "review_drifted": object(),
                "review_unnecessary": "1",
                "top_categories": [{"category": "回复消息", "count": "bad"}],
                "top_targets": [{"target": "微信", "count": None}],
                "target_effectiveness": [
                    {
                        "target": "微信",
                        "continue_rate": "bad",
                        "dismiss_rate": None,
                        "average_duration_seconds": object(),
                    }
                ],
                "high_risk_hours": [
                    {
                        "label": "22:00-22:59",
                        "impulse_rate": object(),
                        "continue_rate": "bad",
                        "tracked_seconds": None,
                    }
                ],
                "skipped_rows": "bad",
                "write_error": "disk full",
                "write_error_count": "bad",
            }
        )

        self.assertIn("今日 0 | 继续 0 | 放弃 1 | 冲动打开 0 | 平衡分 0 | 已记录 0秒", text)
        self.assertIn("总计 7 | 继续 0 | 放弃 0 | 冲动打开 2 | 已记录 0秒", text)
        self.assertIn("复盘：完成 0 | 跑偏 0 | 没必要 1", text)
        self.assertIn("高频类别：回复消息×0", text)
        self.assertIn("高频目标：微信×0", text)
        self.assertIn("目标效果：微信 继续0% 放弃0% 均时0秒", text)
        self.assertIn("高风险时段：22:00-22:59 冲动0% 继续0% 记录0秒", text)
        self.assertIn("数据提醒：活动记录暂时无法写入：disk full", text)
        self.assertNotIn("已失败", text)

    def test_build_summary_text_falls_back_for_boolean_numeric_values(self) -> None:
        text = _build_summary_text(
            {
                "today_total": True,
                "today_continue": False,
                "today_dismiss": True,
                "today_tracked_seconds": True,
                "today_impulse_opens": True,
                "today_balance_score": True,
                "total": True,
                "continue": True,
                "dismiss": False,
                "tracked_seconds": True,
                "impulse_opens": True,
                "review_completed": True,
                "review_drifted": False,
                "review_unnecessary": True,
                "top_categories": [{"category": "回复消息", "count": True}],
                "top_targets": [{"target": "微信", "count": True}],
                "target_effectiveness": [
                    {
                        "target": "微信",
                        "continue_rate": True,
                        "dismiss_rate": False,
                        "average_duration_seconds": True,
                    }
                ],
                "high_risk_hours": [
                    {
                        "label": "22:00-22:59",
                        "impulse_rate": True,
                        "continue_rate": False,
                        "tracked_seconds": True,
                    }
                ],
                "skipped_rows": True,
                "write_error": "disk full",
                "write_error_count": True,
            }
        )

        self.assertIn("今日 0 | 继续 0 | 放弃 0 | 冲动打开 0 | 平衡分 0 | 已记录 0秒", text)
        self.assertIn("总计 0 | 继续 0 | 放弃 0 | 冲动打开 0 | 已记录 0秒", text)
        self.assertIn("复盘：完成 0 | 跑偏 0 | 没必要 0", text)
        self.assertIn("高频类别：回复消息×0", text)
        self.assertIn("高频目标：微信×0", text)
        self.assertIn("目标效果：微信 继续0% 放弃0% 均时0秒", text)
        self.assertIn("高风险时段：22:00-22:59 冲动0% 继续0% 记录0秒", text)
        self.assertNotIn("已跳过", text)
        self.assertIn("数据提醒：活动记录暂时无法写入：disk full", text)
        self.assertNotIn("已失败", text)

    def test_build_summary_text_falls_back_for_negative_numeric_values(self) -> None:
        text = _build_summary_text(
            {
                "today_total": -1,
                "today_continue": -2,
                "today_dismiss": -3,
                "today_tracked_seconds": -4,
                "today_impulse_opens": -5,
                "today_balance_score": -6,
                "total": -7,
                "continue": -8,
                "dismiss": -9,
                "tracked_seconds": -10,
                "impulse_opens": -11,
                "review_completed": -12,
                "review_drifted": -13,
                "review_unnecessary": -14,
                "top_categories": [{"category": "回复消息", "count": -15}],
                "top_targets": [{"target": "微信", "count": -16}],
                "target_effectiveness": [
                    {
                        "target": "微信",
                        "continue_rate": -17,
                        "dismiss_rate": -18,
                        "average_duration_seconds": -19,
                    }
                ],
                "high_risk_hours": [
                    {
                        "label": "22:00-22:59",
                        "impulse_rate": -20,
                        "continue_rate": -21,
                        "tracked_seconds": -22,
                    }
                ],
                "skipped_rows": -23,
                "write_error": "disk full",
                "write_error_count": -24,
            }
        )

        self.assertIn("今日 0 | 继续 0 | 放弃 0 | 冲动打开 0 | 平衡分 0 | 已记录 0秒", text)
        self.assertIn("总计 0 | 继续 0 | 放弃 0 | 冲动打开 0 | 已记录 0秒", text)
        self.assertIn("复盘：完成 0 | 跑偏 0 | 没必要 0", text)
        self.assertIn("高频类别：回复消息×0", text)
        self.assertIn("高频目标：微信×0", text)
        self.assertIn("目标效果：微信 继续0% 放弃0% 均时0秒", text)
        self.assertIn("高风险时段：22:00-22:59 冲动0% 继续0% 记录0秒", text)
        self.assertNotIn("已跳过", text)
        self.assertIn("数据提醒：活动记录暂时无法写入：disk full", text)
        self.assertNotIn("已失败", text)

    def test_build_summary_text_falls_back_for_fractional_numeric_values(self) -> None:
        text = _build_summary_text(
            {
                "today_total": 1.5,
                "today_continue": "2.5",
                "today_dismiss": 3.5,
                "today_tracked_seconds": 4.5,
                "today_impulse_opens": 5.5,
                "today_balance_score": 6.5,
                "total": 7.5,
                "continue": 8.5,
                "dismiss": 9.5,
                "tracked_seconds": 10.5,
                "impulse_opens": 11.5,
                "review_completed": 12.5,
                "review_drifted": 13.5,
                "review_unnecessary": 14.5,
                "top_categories": [{"category": "回复消息", "count": 15.5}],
                "top_targets": [{"target": "微信", "count": "16.5"}],
                "target_effectiveness": [
                    {
                        "target": "微信",
                        "continue_rate": 17.5,
                        "dismiss_rate": "18.5",
                        "average_duration_seconds": 19.5,
                    }
                ],
                "high_risk_hours": [
                    {
                        "label": "22:00-22:59",
                        "impulse_rate": 20.5,
                        "continue_rate": "21.5",
                        "tracked_seconds": 22.5,
                    }
                ],
                "skipped_rows": 23.5,
                "write_error": "disk full",
                "write_error_count": 24.5,
            }
        )

        self.assertIn("今日 0 | 继续 0 | 放弃 0 | 冲动打开 0 | 平衡分 0 | 已记录 0秒", text)
        self.assertIn("总计 0 | 继续 0 | 放弃 0 | 冲动打开 0 | 已记录 0秒", text)
        self.assertIn("复盘：完成 0 | 跑偏 0 | 没必要 0", text)
        self.assertIn("高频类别：回复消息×0", text)
        self.assertIn("高频目标：微信×0", text)
        self.assertIn("目标效果：微信 继续0% 放弃0% 均时0秒", text)
        self.assertIn("高风险时段：22:00-22:59 冲动0% 继续0% 记录0秒", text)
        self.assertNotIn("已跳过", text)
        self.assertIn("数据提醒：活动记录暂时无法写入：disk full", text)
        self.assertNotIn("已失败", text)

    def test_build_summary_text_falls_back_for_malformed_collection_values(self) -> None:
        text = _build_summary_text(
            _empty_summary(
                top_categories={"category": "回复消息", "count": 1},
                top_targets=["微信"],
                target_effectiveness={"target": "微信"},
                high_risk_hours=[{"label": "22:00-22:59", "impulse_rate": 50}, "bad"],
            )
        )

        self.assertIn("高频类别：暂无", text)
        self.assertIn("高频目标：暂无", text)
        self.assertIn("目标效果：暂无", text)
        self.assertIn("高风险时段：22:00-22:59 冲动50% 继续0% 记录0秒", text)

    def test_format_target_effectiveness_uses_percentages_and_average_duration(self) -> None:
        text = _format_target_effectiveness(
            [
                {
                    "target": "微信",
                    "continue_rate": 67,
                    "dismiss_rate": 33,
                    "average_duration_seconds": 125,
                }
            ]
        )

        self.assertEqual(text, "微信 继续67% 放弃33% 均时2分5秒")

    def test_format_high_risk_hours_uses_impulse_continue_and_duration(self) -> None:
        text = _format_high_risk_hours(
            [
                {
                    "label": "23:00-23:59",
                    "impulse_rate": 80,
                    "continue_rate": 20,
                    "tracked_seconds": 65,
                }
            ]
        )

        self.assertEqual(text, "23:00-23:59 冲动80% 继续20% 记录1分5秒")

    def test_format_high_risk_hours_returns_empty_state_when_no_items(self) -> None:
        self.assertEqual(_format_high_risk_hours([]), "暂无")

    def test_format_today_receipt_uses_today_counts_and_balance_score(self) -> None:
        self.assertEqual(
            _format_today_receipt(
                {
                    "today_total": 4,
                    "today_impulse_opens": 2,
                    "today_balance_score": 58,
                }
            ),
            "今日已拦截 4 次 | 冲动打开 2 次 | 平衡分 58",
        )

    def test_format_today_receipt_falls_back_for_unusable_numeric_values(self) -> None:
        self.assertEqual(
            _format_today_receipt(
                {
                    "today_total": "bad",
                    "today_impulse_opens": None,
                    "today_balance_score": object(),
                }
            ),
            "今日已拦截 0 次 | 冲动打开 0 次 | 平衡分 0",
        )

    def test_format_today_receipt_falls_back_for_boolean_numeric_values(self) -> None:
        self.assertEqual(
            _format_today_receipt(
                {
                    "today_total": True,
                    "today_impulse_opens": False,
                    "today_balance_score": True,
                }
            ),
            "今日已拦截 0 次 | 冲动打开 0 次 | 平衡分 0",
        )

    def test_format_today_receipt_falls_back_for_negative_numeric_values(self) -> None:
        self.assertEqual(
            _format_today_receipt(
                {
                    "today_total": -1,
                    "today_impulse_opens": -2,
                    "today_balance_score": -3,
                }
            ),
            "今日已拦截 0 次 | 冲动打开 0 次 | 平衡分 0",
        )

    def test_format_today_receipt_falls_back_for_fractional_numeric_values(self) -> None:
        self.assertEqual(
            _format_today_receipt(
                {
                    "today_total": 1.5,
                    "today_impulse_opens": "2.5",
                    "today_balance_score": 3.5,
                }
            ),
            "今日已拦截 0 次 | 冲动打开 0 次 | 平衡分 0",
        )

    def test_preserved_temporary_exception_until_clears_when_target_changes(self) -> None:
        rule = Rule.create(
            id="rule-1",
            name="微信",
            process_name="WeChat.exe",
            temporary_exception_until="2026-04-22T10:15:00",
        )

        preserved = _preserved_temporary_exception_until(rule, "chrome.exe", "C:/Chrome/chrome.exe")
        kept = _preserved_temporary_exception_until(rule, "WeChat.exe", "")

        self.assertEqual(preserved, "")
        self.assertEqual(kept, "2026-04-22T10:15:00")

    def test_preserved_temporary_exception_until_requires_same_path_for_path_bound_rule(self) -> None:
        rule = Rule.create(
            id="rule-2",
            name="飞书",
            process_name="Feishu.exe",
            process_path="D:/Apps/Feishu/Feishu.exe",
            temporary_exception_until="2026-04-22T10:15:00",
        )

        preserved = _preserved_temporary_exception_until(
            rule,
            "Feishu.exe",
            "E:/Portable/Feishu.exe",
        )

        self.assertEqual(preserved, "")

    def test_preserved_temporary_exception_until_accepts_windows_extended_path_prefix(self) -> None:
        rule = Rule.create(
            id="rule-2",
            name="飞书",
            process_name="Feishu.exe",
            process_path="C:/Apps/Feishu/Feishu.exe",
            temporary_exception_until="2026-04-22T10:15:00",
        )

        preserved = _preserved_temporary_exception_until(
            rule,
            "Feishu.exe",
            r"\\?\C:\Apps\Feishu\Feishu.exe",
        )

        self.assertEqual(preserved, "2026-04-22T10:15:00")

    def test_first_success_prefill_values_derive_name_process_and_path(self) -> None:
        values = _first_success_prefill_values("D:\\Apps\\Feishu\\Feishu.exe")

        self.assertEqual(values["name"], "Feishu")
        self.assertEqual(values["process_name"], "Feishu.exe")
        self.assertEqual(values["process_path"], "D:\\Apps\\Feishu\\Feishu.exe")

    def test_is_valid_time_text_requires_hh_mm(self) -> None:
        self.assertTrue(_is_valid_time_text("09:00"))
        self.assertTrue(_is_valid_time_text("23:59"))
        self.assertFalse(_is_valid_time_text("9:00"))
        self.assertFalse(_is_valid_time_text("24:00"))
        self.assertFalse(_is_valid_time_text("09:60"))

    def test_rule_defaults_include_configurable_snooze_minutes(self) -> None:
        self.assertEqual(15, Rule.create(name="微信", process_name="WeChat.exe").snooze_minutes)
        self.assertEqual(
            45,
            Rule.create(name="微信", process_name="WeChat.exe", snooze_minutes=45).snooze_minutes,
        )


if __name__ == "__main__":
    unittest.main()
