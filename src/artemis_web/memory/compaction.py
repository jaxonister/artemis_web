"""历史步骤压缩。"""

import json

from artemis_web.config.constants import DEFAULT_RECENT_STEPS
from artemis_web.memory.transcript import StepRecord


def compact_transcript(
    steps: list[StepRecord],
    *,
    recent: int = DEFAULT_RECENT_STEPS,
) -> str:
    """把步骤列表压缩为文本。

    最近 ``recent`` 步保留完整动作 JSON，更早的步骤只保留一行摘要。

    :param steps: 步骤列表。
    :param recent: 保留完整信息的最近步骤数。
    :return: 压缩后的文本。
    """
    if not steps:
        return ""

    lines: list[str] = []
    split_index = max(0, len(steps) - recent)
    for step in steps[:split_index]:
        action_name = step.action.get("action", "?")
        ref = step.action.get("ref", "")
        lines.append(f"{step.index}. {action_name} {ref} → {step.status}")
    for step in steps[split_index:]:
        action_text = json.dumps(step.action, ensure_ascii=False)
        detail = f"{step.message}".strip()
        lines.append(f"{step.index}. {action_text} → {step.status} {detail}".strip())
    return "\n".join(lines)
