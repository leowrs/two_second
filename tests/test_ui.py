from __future__ import annotations

import unittest

from two_second.models import Decision, Rule, SUPPORTED_INTENTION_CATEGORIES
from two_second.ui import (
    InterventionOverlay,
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

    def configure(self, **kwargs: str) -> None:
        if "state" in kwargs:
            self.state = kwargs["state"]

    def cget(self, key: str) -> str:
        if key != "state":
            raise KeyError(key)
        return self.state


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
