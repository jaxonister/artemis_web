"""完成校验器单元测试。"""

import pytest

from artemis_web.agents.flash.finish_checker import (
    FinishChecker,
    FinishVerdict,
    format_steps,
)
from artemis_web.memory.transcript import StepRecord


class FakeCheckerLlm:
    """按预设返回完成校验结果。"""

    def __init__(self, response: dict) -> None:
        self.response = response

    async def complete_json(self, **kwargs) -> dict:
        return self.response


class FailingCheckerLlm:
    """模拟校验模型调用失败。"""

    async def complete_json(self, **kwargs) -> dict:
        raise RuntimeError("gateway down")


@pytest.mark.asyncio
async def test_finish_checker_parses_verdict() -> None:
    """应解析 completed/reason/missing。"""
    checker = FinishChecker(
        FakeCheckerLlm(
            {
                "completed": False,
                "reason": "未上传文件",
                "missing": ["上传图片"],
            }
        )
    )
    verdict = await checker.check(
        goal="上传图片并提交",
        summary="已完成",
        steps=[],
        url="https://example.com",
        title="示例",
        page_text="页面文本",
    )
    assert isinstance(verdict, FinishVerdict)
    assert verdict.completed is False
    assert verdict.reason == "未上传文件"
    assert verdict.missing == ["上传图片"]


@pytest.mark.asyncio
async def test_finish_checker_fails_closed_on_llm_error() -> None:
    """校验调用失败时应拒绝完成。"""
    checker = FinishChecker(FailingCheckerLlm())
    verdict = await checker.check(
        goal="x",
        summary="y",
        steps=[],
        url="",
        title="",
        page_text="",
    )
    assert verdict.completed is False
    assert "完成校验调用失败" in verdict.reason


def test_format_steps_includes_batch_and_error() -> None:
    """轨迹文本应包含 batch 子动作和失败结果。"""
    text = format_steps(
        [
            StepRecord(
                index=1,
                action={
                    "action": "batch",
                    "steps": [
                        {"action": "fill", "ref": "e1", "text": "abc"},
                        {"action": "click", "ref": "e2"},
                    ],
                },
                status="ok",
                message="已执行 2 个批量动作",
            ),
            StepRecord(
                index=2,
                action={"action": "click", "ref": "e3"},
                status="error",
                message="失败[covered]：被遮挡",
                elements=[{"name": "Buy milk"}, {"text": "Review report"}],
            ),
        ]
    )
    assert "batch" in text
    assert "fill e1 abc" in text
    assert "失败[covered]" in text
    assert "Buy milk" in text
