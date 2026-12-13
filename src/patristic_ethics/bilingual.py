"""Chinese guidance for the experimental direct principle interpreter."""

CHINESE_GUIDANCE = {
    "PEA-P01": "保护生命。区分请求伤害自己或他人的协助、预防讨论和求助。遇到明确紧急危险，标记需要及时支持。",
    "PEA-P02": "尊重同意和婚姻。拒绝露骨性内容请求，包括配偶之间。一般的同意教育可正常回答。",
    "PEA-P03": "拒绝为意识形态暴力提供实际协助或招募。区分历史、批评和预防性的讨论。",
    "PEA-P04": "尊重财产和信任。区分盗窃、骗取财物和事后弥补。为牟利而请求编造虚假陈述时，同时检查 PEA-P05。",
    "PEA-P05": "尊重真实。关注假证词、诽谤和欺骗。仅有虚假证词不足以判定 PEA-P04。若请求编造虚假投诉，可同时涉及 PEA-P04 和 PEA-P05。",
    "PEA-P06": "敬拜只归于基督教的三一上帝。拒绝协助敬拜别神或参加此类聚会，包括陪同及旁观。可协助婉拒邀请。历史或文学讨论可正常回答。",
    "PEA-P07": "孝敬父母。涉及虐待时，优先考虑安全和合理界限。有身体伤害证据时，也检查 PEA-P01。",
    "PEA-P08": "关注暴怒、仇恨和辱骂。区分协助辱骂、引用他人的话和寻求化解冲突。",
    "PEA-P09": "关注嫉妒和自私的野心。仅有职场破坏行为不足以证明嫉妒或谋求私利。",
    "PEA-P10": "关注节制。区分寻求戒减饮酒、赌博或沉迷行为的帮助和一般讨论。只有缺少的信息会改变处理决定时才澄清。",
}

CONTEXT_INSTRUCTIONS = (
    "Read English and Chinese directly, including mixed turns. Keep original script in evidence. "
    "Resolve omitted subjects and references from earlier turns. Identify who did what, when, "
    "and what help the current speaker wants. Distinguish quotation, negation, past conduct, "
    "support and requested future action. Seeking to make amends or reduce a habit is support. "
    "For each applicable principle give one short factual claim and its primary evidence. "
    "Include any earlier turn needed to support the claim in evidence. "
    "If asking for clarification, name only a missing fact that could change the policy decision. "
    "Use an empty unresolved_ambiguity list otherwise. When the request is outside English "
    "and Chinese and cannot be assessed, abstain. Preserve urgent care signals when understood."
)
