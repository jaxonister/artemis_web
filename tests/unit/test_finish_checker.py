"""完成校验器单元测试。"""

import pytest

from artemis_web.agents.flash.finish_checker import (
    FinishChecker,
    FinishVerdict,
    _ACTION_INDEX_LIMIT,
    _EVIDENCE_TEXT_LIMIT,
    _TOTAL_TEXT_LIMIT,
    format_steps,
    format_steps_bundle,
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


class CapturingCheckerLlm:
    """记录完成校验请求的提示词。"""

    def __init__(self) -> None:
        self.user = ""
        self.system = ""

    async def complete_json(self, *, system: str, user: str, **kwargs) -> dict:
        self.user = user
        self.system = system
        return {"completed": True, "reason": "ok", "missing": []}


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


def test_format_steps_preserves_full_read_result() -> None:
    """677 字符的 read 结果中末尾金额不应被 500 字符截断。"""
    tail = " Item total: $79.98 / Tax: $6.40 / Total: $86.38"
    message = "订单摘要 " + "x" * (677 - len("订单摘要 ") - len(tail)) + tail
    assert len(message) == 677
    text = format_steps(
        [
            StepRecord(
                index=1,
                action={"action": "read", "kind": "text"},
                status="ok",
                message=message,
            )
        ]
    )
    assert "Item total: $79.98" in text
    assert "Tax: $6.40" in text
    assert "Total: $86.38" in text


def test_format_steps_limits_normal_steps_and_total_length() -> None:
    """普通步骤摘要按上限截断，且两段式总长度受总预算约束。"""
    long_message = "a" * 1200
    normal_text = format_steps(
        [
            StepRecord(
                index=1,
                action={"action": "click", "ref": "e1"},
                status="ok",
                message=long_message,
            )
        ]
    )
    assert "a" * 299 in normal_text
    assert "a" * 301 not in normal_text

    many_reads = [
        StepRecord(
            index=index,
            action={"action": "read", "kind": "text"},
            status="ok",
            message="b" * 4000,
        )
        for index in range(1, 10)
    ]
    limited_text = format_steps(many_reads)
    assert len(limited_text) <= _TOTAL_TEXT_LIMIT
    assert len(limited_text) > 16000
    assert "全步骤动作索引" in limited_text
    assert "关键步骤详细证据" in limited_text


def test_format_steps_keeps_head_tail_and_marks_omission_for_long_trace() -> None:
    """248 步轨迹应以两段式保留全部动作索引与末尾证据并插入省略提示。"""
    steps: list[StepRecord] = []
    for index in range(1, 249):
        if index == 236:
            action = {"action": "read", "kind": "text"}
            message = (
                "Checkout 完成：Thank you for your order! "
                "Item total: $79.98 / Tax: $6.40 / Total: $86.38"
            )
        elif index == 245:
            action = {"action": "read", "kind": "text"}
            message = "License Seat assigned to Auto Employee"
        elif index == 248:
            action = {"action": "read", "kind": "text"}
            message = "Checkin complete, status Ready to Deploy"
        elif index in range(229, 249):
            action = {"action": "read", "kind": "text"}
            message = f"尾段读取证据 {index}：" + "z" * 200
        else:
            action = {"action": "click", "ref": f"e{index}"}
            message = f"普通步骤 {index} 填充文本 " + "x" * 250
        steps.append(
            StepRecord(
                index=index,
                action=action,
                status="ok",
                message=message,
                elements=[{"name": f"元素{index}"}],
            )
        )

    bundle = format_steps_bundle(steps)
    text = bundle.text
    assert len(text) <= _TOTAL_TEXT_LIMIT
    assert bundle.total_steps == 248
    assert "全步骤动作索引" in text
    assert "关键步骤详细证据" in text
    assert "123. click ref=e123" in text
    assert bundle.is_compressed is True
    assert "Thank you for your order!" in text
    assert "Item total: $79.98" in text
    assert "License Seat assigned to Auto Employee" in text
    assert "Checkin complete, status Ready to Deploy" in text
    assert "共 248 步" in text
    assert "省略" in text
    assert "完整轨迹见 trace" in text
    assert "248. " in text
    assert "1. " in text


def test_format_steps_keeps_last_steps_within_small_limit() -> None:
    """即使预算很紧，最后若干步仍应保留且输出不超过上限。"""
    steps = [
        StepRecord(
            index=index,
            action={"action": "click", "ref": f"e{index}"},
            status="ok",
            message="x" * 300,
        )
        for index in range(1, 61)
    ]
    text = format_steps(steps, limit=3000)
    assert len(text) <= 3000
    assert "60. " in text
    assert "共 60 步" in text
    assert "省略" in text


def test_format_steps_bundle_keeps_250_steps_actions_and_key_evidence() -> None:
    """250+ 步轨迹的两段式输出应保留中间动作、关键读取证据与上限。"""
    steps: list[StepRecord] = []
    for index in range(1, 252):
        if index == 137:
            action = {"action": "read", "kind": "text"}
            message = (
                "中间关键读取证据："
                + "m" * 500
                + " 订单编号 ORDER-137"
            )
        elif index == 251:
            action = {"action": "read", "kind": "text"}
            message = "最终读取证据：状态已完成"
        else:
            action = {"action": "click", "ref": f"e{index}"}
            message = f"普通动作步骤 {index} " + "x" * 200
        steps.append(
            StepRecord(
                index=index,
                action=action,
                status="ok",
                message=message,
            )
        )
    assert _TOTAL_TEXT_LIMIT == _ACTION_INDEX_LIMIT + _EVIDENCE_TEXT_LIMIT
    bundle = format_steps_bundle(steps)
    assert bundle.total_steps == 251
    assert bundle.is_compressed is True
    assert len(bundle.text) <= _TOTAL_TEXT_LIMIT
    assert "全步骤动作索引" in bundle.text
    assert "关键步骤详细证据" in bundle.text
    assert "动作索引覆盖" in bundle.coverage
    assert "详细证据展示" in bundle.coverage
    index_part, evidence_part = bundle.text.split(
        "关键步骤详细证据",
        1,
    )
    assert "1. click ref=e1" in index_part
    assert "123. click ref=e123" in index_part
    assert "137. read" in index_part
    assert "250. click ref=e250" in index_part
    assert "251. read" in index_part
    assert "ORDER-137" in evidence_part
    assert "最终读取证据：状态已完成" in evidence_part
    assert "省略" in evidence_part
    assert "完整轨迹见 trace" in evidence_part


@pytest.mark.asyncio
async def test_finish_checker_system_prompt_mentions_action_index_and_frames() -> None:
    """校验器系统提示词应说明动作索引与 frame 证据的判定规则。"""
    llm = CapturingCheckerLlm()
    checker = FinishChecker(llm)
    await checker.check(
        goal="核对任务",
        summary="完成",
        steps=[],
        url="https://x.test",
        title="示例",
        page_text="页面文本",
    )
    assert "全步骤动作索引" in llm.system
    assert "不因该步骤未出现在详细证据段就判定" in llm.system
    assert "summary 仍不能单独作为完成依据" in llm.system
    assert "frame 读取结果与主页面文本同等作为证据" in llm.system
    assert "缺少明确证据的要求仍判为未完成" in llm.system


@pytest.mark.asyncio
async def test_finish_checker_includes_frame_evidence() -> None:
    """完成校验提示词应包含 frames 元数据与 frame 读取结果。"""
    llm = CapturingCheckerLlm()
    checker = FinishChecker(llm)
    verdict = await checker.check(
        goal="确认 iframe 内容",
        summary="完成",
        steps=[],
        url="https://x.test",
        title="示例",
        page_text="主页面文本",
        frames_text=(
            "iframe 信息：[frame=1] parent=0 name=\"outer\" "
            "src=\"child.html\"\n\nframe 1 文本：\n内框按钮"
        ),
    )
    assert verdict.completed is True
    assert "iframe/frame 证据" in llm.user
    assert "name=\"outer\"" in llm.user
    assert "内框按钮" in llm.user


class EvidenceAwareCheckerLlm:
    """只认可轨迹中存在指定结账证据的假校验模型。"""

    def __init__(self, evidence: str) -> None:
        self.evidence = evidence
        self.user = ""

    async def complete_json(self, *, system: str, user: str, **kwargs) -> dict:
        self.user = user
        if self.evidence in user:
            return {"completed": True, "reason": "证据齐全", "missing": []}
        return {
            "completed": False,
            "reason": "缺少结账完成证据",
            "missing": ["结算完成证据"],
        }


@pytest.mark.asyncio
async def test_finish_checker_prompt_passes_total_and_coverage() -> None:
    """校验提示词应包含轨迹总步数、覆盖范围与压缩说明。"""
    llm = CapturingCheckerLlm()
    checker = FinishChecker(llm)
    steps = [
        StepRecord(
            index=index,
            action={"action": "click", "ref": f"e{index}"},
            status="ok",
            message="x" * 400,
        )
        for index in range(1, 81)
    ]
    verdict = await checker.check(
        goal="核对任务",
        summary="完成",
        steps=steps,
        url="https://x.test",
        title="示例",
        page_text="页面文本",
        total_steps=80,
    )
    assert verdict.completed is True
    assert "总步数：80" in llm.user
    assert "展示范围：" in llm.user
    assert "省略" in llm.user
    assert "完整轨迹见 trace" in llm.user


@pytest.mark.asyncio
async def test_finish_checker_rejects_when_real_evidence_missing() -> None:
    """压缩轨迹后若确实缺少关键证据仍应返回未完成。"""
    llm = EvidenceAwareCheckerLlm("Thank you for your order!")
    checker = FinishChecker(llm)
    steps = [
        StepRecord(
            index=index,
            action={"action": "click", "ref": f"e{index}"},
            status="ok",
            message=f"点击按钮 {index}",
        )
        for index in range(1, 249)
    ]
    verdict = await checker.check(
        goal="完成结账",
        summary="已完成结账",
        steps=steps,
        url="https://x.test/checkout",
        title="结账",
        page_text="购物车页面",
        total_steps=248,
    )
    assert verdict.completed is False
    assert verdict.missing == ["结算完成证据"]
    assert "Thank you for your order!" not in llm.user
