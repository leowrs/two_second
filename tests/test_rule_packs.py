from __future__ import annotations

import unittest

from two_second.models import Rule
from two_second.rule_packs import DEFAULT_RULE_PACK_ID, build_rule_pack_rules


class RulePackTests(unittest.TestCase):
    def test_build_rule_pack_rules_creates_curated_rules_with_templates(self) -> None:
        rules = build_rule_pack_rules(DEFAULT_RULE_PACK_ID, existing_rules=[])

        self.assertEqual(6, len(rules))
        self.assertEqual("微信", rules[0].name)
        self.assertEqual("WeChat.exe", rules[0].process_name)
        self.assertEqual("先回这条消息", rules[0].prompt_title)
        self.assertEqual("别直接刷下去", rules[-1].prompt_title)

    def test_build_rule_pack_rules_skips_existing_process_names_case_insensitively(self) -> None:
        rules = build_rule_pack_rules(
            DEFAULT_RULE_PACK_ID,
            existing_rules=[Rule.create(name="已有微信", process_name="wechat.EXE")],
        )

        self.assertNotIn("WeChat.exe", {rule.process_name for rule in rules})
        self.assertEqual(5, len(rules))

    def test_build_rule_pack_rules_ignores_unknown_pack(self) -> None:
        self.assertEqual([], build_rule_pack_rules("missing", existing_rules=[]))


if __name__ == "__main__":
    unittest.main()
