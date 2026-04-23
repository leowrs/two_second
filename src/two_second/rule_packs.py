from __future__ import annotations

from dataclasses import dataclass

from .models import Rule
from .rule_templates import apply_rule_template


DEFAULT_RULE_PACK_ID = "focus-starter"


@dataclass(frozen=True)
class RulePackItem:
    name: str
    process_name: str
    template_id: str


@dataclass(frozen=True)
class RulePack:
    id: str
    label: str
    description: str
    items: tuple[RulePackItem, ...]


RULE_PACKS = (
    RulePack(
        id=DEFAULT_RULE_PACK_ID,
        label="常用分心应用包",
        description="一键添加聊天、工作、资料检索和短视频类的默认拦截规则。",
        items=(
            RulePackItem(name="微信", process_name="WeChat.exe", template_id="chat-reply"),
            RulePackItem(name="飞书", process_name="Feishu.exe", template_id="work-checkin"),
            RulePackItem(name="浏览器", process_name="chrome.exe", template_id="research-browse"),
            RulePackItem(name="Edge", process_name="msedge.exe", template_id="research-browse"),
            RulePackItem(name="哔哩哔哩", process_name="bilibili.exe", template_id="short-video"),
            RulePackItem(name="抖音", process_name="Douyin.exe", template_id="short-video"),
        ),
    ),
)


def build_rule_pack_rules(pack_id: str, existing_rules: list[Rule] | tuple[Rule, ...]) -> list[Rule]:
    pack = next((item for item in RULE_PACKS if item.id == pack_id), None)
    if pack is None:
        return []
    existing_targets = {
        (rule.process_name or "").strip().lower()
        for rule in existing_rules
        if (rule.process_name or "").strip()
    }
    rules: list[Rule] = []
    for item in pack.items:
        if item.process_name.strip().lower() in existing_targets:
            continue
        base_rule = Rule.create(name=item.name, process_name=item.process_name)
        rules.append(apply_rule_template(base_rule, item.template_id))
    return rules
