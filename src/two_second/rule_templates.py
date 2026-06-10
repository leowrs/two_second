from __future__ import annotations

from dataclasses import dataclass

from .models import DEFAULT_REINTERVENTION_SECONDS, Rule


@dataclass(frozen=True)
class RuleTemplate:
    id: str
    label: str
    prompt_title: str
    prompt_body: str
    continue_label: str
    dismiss_label: str
    delay_seconds: int
    cooldown_seconds: int
    reintervention_seconds: int = DEFAULT_REINTERVENTION_SECONDS
    kill_on_dismiss: bool = True


RULE_TEMPLATES = (
    RuleTemplate(
        id="chat-reply",
        label="聊天回复",
        prompt_title="先回这条消息",
        prompt_body="你刚打开了 {app}。先写清楚你具体要回复哪一条消息。",
        continue_label="带着目标继续",
        dismiss_label="先不回复",
        delay_seconds=8,
        cooldown_seconds=45,
        kill_on_dismiss=True,
    ),
    RuleTemplate(
        id="work-checkin",
        label="工作处理",
        prompt_title="只处理这件工作",
        prompt_body="你刚打开了 {app}。先确认这次要处理的工作事项，不要顺手扩散到别的任务。",
        continue_label="只做这件事",
        dismiss_label="稍后再处理",
        delay_seconds=6,
        cooldown_seconds=30,
        kill_on_dismiss=False,
    ),
    RuleTemplate(
        id="research-browse",
        label="查资料",
        prompt_title="先写要查什么",
        prompt_body="你刚打开了 {app}。先写清楚要查的关键词、页面或资料，不要漫无目的地逛。",
        continue_label="查完就走",
        dismiss_label="先不开",
        delay_seconds=10,
        cooldown_seconds=60,
        kill_on_dismiss=True,
    ),
    RuleTemplate(
        id="short-video",
        label="短视频防刷",
        prompt_title="别直接刷下去",
        prompt_body="你刚打开了 {app}。如果真有要看的内容，先写清楚具体目标；没有就现在退出。",
        continue_label="看完就停",
        dismiss_label="现在退出",
        delay_seconds=12,
        cooldown_seconds=90,
        kill_on_dismiss=True,
    ),
)


def find_rule_template_by_label(label: str) -> RuleTemplate | None:
    normalized = label.strip()
    for template in RULE_TEMPLATES:
        if template.label == normalized:
            return template
    return None


def apply_rule_template(rule: Rule, template_id: str) -> Rule:
    template = next((item for item in RULE_TEMPLATES if item.id == template_id), None)
    if template is None:
        return rule
    return Rule.create(
        **{
            **rule.to_dict(),
            "prompt_title": template.prompt_title,
            "prompt_body": template.prompt_body,
            "continue_label": template.continue_label,
            "dismiss_label": template.dismiss_label,
            "delay_seconds": template.delay_seconds,
            "cooldown_seconds": template.cooldown_seconds,
            "reintervention_seconds": template.reintervention_seconds,
            "kill_on_dismiss": template.kill_on_dismiss,
        }
    )
