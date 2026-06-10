from __future__ import annotations

import unittest

from two_second.models import Rule
from two_second.rule_templates import RULE_TEMPLATES, apply_rule_template, find_rule_template_by_label


class RuleTemplateTests(unittest.TestCase):
    def test_find_rule_template_by_label_returns_template(self) -> None:
        template = find_rule_template_by_label("短视频防刷")

        self.assertIsNotNone(template)
        assert template is not None
        self.assertEqual(template.id, "short-video")

    def test_apply_rule_template_overrides_prompt_and_timing(self) -> None:
        rule = Rule.create(name="浏览器", process_name="chrome.exe")

        updated = apply_rule_template(rule, "short-video")

        self.assertEqual(updated.prompt_title, "别直接刷下去")
        self.assertEqual(updated.continue_label, "看完就停")
        self.assertEqual(updated.delay_seconds, 12)
        self.assertEqual(updated.cooldown_seconds, 90)
        self.assertEqual(updated.reintervention_seconds, 180)
        self.assertTrue(updated.kill_on_dismiss)

    def test_unknown_rule_template_keeps_rule_unchanged(self) -> None:
        rule = Rule.create(name="微信", process_name="WeChat.exe")

        updated = apply_rule_template(rule, "missing-template")

        self.assertEqual(updated.to_dict(), rule.to_dict())
        self.assertEqual(len(RULE_TEMPLATES), 4)


if __name__ == "__main__":
    unittest.main()
