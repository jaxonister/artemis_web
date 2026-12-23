"""任务完成校验。

在模型输出 ``finish(success)`` 时，用独立的一次模型调用核对
任务目标、执行轨迹与最终页面证据，避免模型在没有执行动作的情况下
直接宣布成功。
"""

from dataclasses import dataclass, field
from typing import Any, Protocol

from artemis_web.memory.transcript import StepRecord


class CheckerLlm(Protocol):
    """完成校验器需要的模型能力。"""

    async def complete_json(
        self,
        *,
        system: str,
        user: str,
        images: list[str] | None = None,
    ) -> dict:
        """请求 JSON 结果。"""


@dataclass(slots=True)
class FinishVerdict:
    """完成校验结论。"""

    completed: bool
    reason: str = ""
    missing: list[str] = field(default_factory=list)


_SYSTEM_PROMPT = """你是 Web 自动化任务的完成校验器。
你只依据执行轨迹和当前页面证据判断，不信任 summary 中未被证据支持的说法。

输出 JSON：
{"completed": true, "reason": "判断依据", "missing": ["未完成项"]}

判定规则：
1. 逐项核对任务目标中的每个要求。
2. 只有执行轨迹中有对应动作，或当前页面/读取结果中有对应证据，才算完成。
3. summary 声称完成但轨迹中没有对应动作时，判为未完成。
4. 轨迹出现 Error、失败、内部错误等结果，且目标要求成功结果时，判为未完成。
5. 只读/统计任务必须看到实际读取内容；读取为空判为未完成。
6. 目标要求的页面/元素在站点上确实不存在，且轨迹已明确验证不存在时，可以判定完成。
7. 不要臆测页面内容，只依据提供的轨迹与页面文本。
"""


class FinishChecker:
    """用模型核对任务是否真正完成。"""

    def __init__(self, llm: CheckerLlm) -> None:
        self._llm = llm

    async def check(
        self,
        *,
        goal: str,
        summary: str,
        steps: list[StepRecord],
        url: str,
        title: str,
        page_text: str,
    ) -> FinishVerdict:
        """执行完成校验。

        :param goal: 用户任务目标。
        :param summary: 模型给出的完成说明。
        :param steps: 已执行步骤。
        :param url: 最终页面 URL。
        :param title: 最终页面标题。
        :param page_text: 最终页面可见文本。
        :return: 校验结论。
        """
        user_prompt = (
            f"任务目标：\n{goal}\n\n"
            f"执行轨迹：\n{format_steps(steps)}\n\n"
            f"最终页面：\nURL: {url}\n标题: {title}\n"
            f"页面文本：\n{page_text[:10000]}\n\n"
            f"模型 summary：\n{summary}\n\n"
            "请判断任务是否真正完成，只输出 JSON。"
        )
        try:
            data: dict[str, Any] = await self._llm.complete_json(
                system=_SYSTEM_PROMPT,
                user=user_prompt,
            )
        except Exception as error:  # noqa: BLE001
            return FinishVerdict(
                completed=False,
                reason=f"完成校验调用失败：{error}",
            )
        missing = data.get("missing") or []
        if isinstance(missing, str):
            missing = [missing]
        if not isinstance(missing, list):
            missing = []
        return FinishVerdict(
            completed=bool(data.get("completed")),
            reason=str(data.get("reason", "")),
            missing=[str(item) for item in missing if item],
        )


def format_steps(steps: list[StepRecord], *, limit: int = 20000) -> str:
    """把执行步骤压缩成校验器可读的文本。

    :param steps: 执行步骤。
    :param limit: 最大字符数。
    :return: 每步一行（过长时截断）。
    """
    lines: list[str] = []
    for step in steps:
        action = step.action or {}
        action_name = str(action.get("action", "unknown"))
        details: list[str] = [action_name]
        if action_name == "batch":
            sub_actions = []
            for sub in action.get("steps", []) or []:
                if not isinstance(sub, dict):
                    continue
                sub_actions.append(
                    " ".join(
                        str(part)
                        for part in (
                            sub.get("action", ""),
                            sub.get("ref", ""),
                            sub.get("text", ""),
                        )
                        if part
                    )
                )
            details.append("[" + " -> ".join(sub_actions) + "]")
        else:
            for key in (
                "ref",
                "input_ref",
                "text",
                "value",
                "url",
                "key",
                "kind",
                "operation",
            ):
                value = action.get(key)
                if value not in (None, ""):
                    details.append(f"{key}={value}")
        message = (step.message or "").replace("\n", " ")[:500]
        visible: list[str] = []
        for element in step.elements or []:
            value = (
                element.get("name")
                or element.get("text")
                or element.get("value")
                or ""
            ).strip()
            if value and value not in visible:
                visible.append(value)
            if len(visible) >= 20:
                break
        element_summary = " | ".join(visible)[:800]
        line = (
            f"{step.index}. {' '.join(details)} "
            f"[{step.status}] {message}"
        )
        if element_summary:
            line += f" | 页面元素: {element_summary}"
        lines.append(line)
    text = "\n".join(lines)
    return text[:limit]
