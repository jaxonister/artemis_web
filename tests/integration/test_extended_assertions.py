"""扩展断言与读取行为测试。"""

from typing import Any

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.constants import TaskStatus
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ActionError, ElementDescriptor
from artemis_web.llm.schemas import AssertAction


async def _check_assertion(
    driver: PlaywrightDriver,
    fake_llm,
    kind: str,
    *,
    ref: str | None = None,
    value: str | None = None,
    attribute: str | None = None,
) -> tuple[dict[str, Any] | None, ActionError | None]:
    snapshot = await driver.snapshot()
    runner = FlashRunner(driver=driver, llm=fake_llm)
    action = AssertAction(
        kind=kind,  # type: ignore[arg-type]
        ref=ref,
        value=value,
        attribute=attribute,
    )
    try:
        await runner._evaluate_assertion(action=action, snapshot=snapshot)
    except ActionError as error:
        return runner._last_assertion, error
    return runner._last_assertion, None


@pytest.mark.asyncio
async def test_url_not_contains_success_and_failure(
    driver: PlaywrightDriver,
    fake_llm,
) -> None:
    """url_not_contains 应支持成功与失败路径。"""
    await driver.page.goto("data:text/html,<title>标题A</title>")
    passed, error = await _check_assertion(
        driver, fake_llm, "url_not_contains", value="not-in-url"
    )
    assert error is None
    assert passed is not None and passed["status"] == "passed"

    passed, error = await _check_assertion(
        driver, fake_llm, "url_not_contains", value="data:"
    )
    assert error is not None
    assert passed is not None and passed["status"] == "failed"


@pytest.mark.asyncio
async def test_title_equals_success_and_failure(
    driver: PlaywrightDriver,
    fake_llm,
) -> None:
    """title_equals 应精确匹配页面标题。"""
    await driver.page.set_content("<title>标题A</title>")
    passed, error = await _check_assertion(
        driver, fake_llm, "title_equals", value="标题A"
    )
    assert error is None
    assert passed is not None and passed["status"] == "passed"

    passed, error = await _check_assertion(
        driver, fake_llm, "title_equals", value="标题B"
    )
    assert error is not None
    assert passed is not None and passed["status"] == "failed"


@pytest.mark.asyncio
async def test_value_and_attribute_and_text_contains(
    driver: PlaywrightDriver,
    fake_llm,
) -> None:
    """value_contains/attribute_contains/text_not_contains 成功与失败。"""
    await driver.page.set_content(
        '<input id="inp" aria-label="输入框" value="hello world">'
        '<a id="link" aria-label="链接" href="/foo/bar">链接</a>'
        '<p id="msg">状态正常</p>'
    )
    snapshot = await driver.snapshot()
    input_ref = next(
        item.ref for item in snapshot.elements if item.css_path == "#inp"
    )
    link_ref = next(
        item.ref for item in snapshot.elements if item.css_path == "#link"
    )
    msg_ref = next(
        item.ref for item in snapshot.elements if item.css_path == "#msg"
    )

    passed, error = await _check_assertion(
        driver, fake_llm, "value_contains", ref=input_ref, value="hello"
    )
    assert error is None
    assert passed is not None and passed["status"] == "passed"
    passed, error = await _check_assertion(
        driver, fake_llm, "value_contains", ref=input_ref, value="bye"
    )
    assert error is not None
    assert passed is not None and passed["status"] == "failed"

    passed, error = await _check_assertion(
        driver,
        fake_llm,
        "attribute_contains",
        ref=link_ref,
        attribute="href",
        value="foo",
    )
    assert error is None
    assert passed is not None and passed["status"] == "passed"
    passed, error = await _check_assertion(
        driver,
        fake_llm,
        "attribute_contains",
        ref=link_ref,
        attribute="href",
        value="zzz",
    )
    assert error is not None
    assert passed is not None and passed["status"] == "failed"

    passed, error = await _check_assertion(
        driver, fake_llm, "text_not_contains", ref=msg_ref, value="错误"
    )
    assert error is None
    assert passed is not None and passed["status"] == "passed"
    passed, error = await _check_assertion(
        driver, fake_llm, "text_not_contains", ref=msg_ref, value="正常"
    )
    assert error is not None
    assert passed is not None and passed["status"] == "failed"

    # 不带 ref 时对整页正文断言
    passed, error = await _check_assertion(
        driver, fake_llm, "text_not_contains", value="不存在的文本"
    )
    assert error is None
    assert passed is not None and passed["status"] == "passed"


@pytest.mark.asyncio
async def test_dialog_message_contains_success_and_failure(
    driver: PlaywrightDriver,
    fake_llm,
) -> None:
    """dialog_message_contains 无对话框时失败，有对话框时按最近消息校验。"""
    await driver.page.set_content(
        '<button id="alert" onclick="alert(\'操作成功\')">提示</button>'
    )
    passed, error = await _check_assertion(
        driver, fake_llm, "dialog_message_contains", value="成功"
    )
    assert error is not None
    assert passed is not None and passed["status"] == "failed"

    await driver.click(
        ElementDescriptor(
            ref="e1",
            role="button",
            name="提示",
            css_path="#alert",
        )
    )
    await driver.page.wait_for_timeout(100)

    passed, error = await _check_assertion(
        driver, fake_llm, "dialog_message_contains", value="操作成功"
    )
    assert error is None
    assert passed is not None and passed["status"] == "passed"

    passed, error = await _check_assertion(
        driver, fake_llm, "dialog_message_contains", value="失败"
    )
    assert error is not None
    assert passed is not None and passed["status"] == "failed"


@pytest.mark.asyncio
async def test_runner_reads_new_kinds(
    driver: PlaywrightDriver,
    local_http_server: str,
    fake_llm,
) -> None:
    """runner 的 read 分发应支持 downloads/native_dialogs/responses。"""
    await driver.page.goto(f"{local_http_server}/network.html")
    await driver.click(
        ElementDescriptor(
            ref="e1",
            role="button",
            name="查询订单",
            css_path="#ok",
        )
    )
    await driver.page.wait_for_timeout(300)
    fake_llm.responses = [
        {"action": "read", "kind": "downloads"},
        {"action": "read", "kind": "native_dialogs"},
        {"action": "read", "kind": "responses"},
        {"action": "finish", "status": "success", "summary": "完成"},
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=6)
    result = await runner.run(goal="读取新类型信息")
    assert result.status == TaskStatus.SUCCESS
    messages = [step.message for step in runner.transcript.steps[:3]]
    assert all(message.startswith("读取结果：[") for message in messages)
    assert "/api/orders" in messages[2]
