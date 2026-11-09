"""Flash 单步上下文组装。"""

from artemis_web.drivers.types import PageSnapshot
from artemis_web.llm.prompts import build_user_prompt


def build_step_prompt(
    *,
    goal: str,
    snapshot: PageSnapshot,
    transcript_text: str,
    last_result: str,
    vision_attached: bool = False,
) -> str:
    """根据当前快照组装用户提示词。

    :param goal: 任务目标。
    :param snapshot: 当前页面快照。
    :param transcript_text: 历史步骤压缩文本。
    :param last_result: 上一步结果。
    :return: 用户提示词。
    """
    return build_user_prompt(
        goal=goal,
        url=snapshot.url,
        title=snapshot.title,
        elements=snapshot.elements,
        transcript_text=transcript_text,
        last_result=last_result,
        alerts=snapshot.alerts,
        vision_attached=vision_attached,
    )
