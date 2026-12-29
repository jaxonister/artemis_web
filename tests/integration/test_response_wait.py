"""网络响应等待、读取与断言集成测试。"""

import asyncio
import json

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.constants import ErrorType, TaskStatus
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ActionError, ElementDescriptor


def _button(selector: str, name: str) -> ElementDescriptor:
    return ElementDescriptor(ref="e1", role="button", name=name, css_path=selector)


@pytest.mark.asyncio
async def test_wait_response_hits_completed_buffer(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """响应先完成、后调用 wait 仍应命中环形缓冲区。"""
    await driver.page.goto(f"{local_http_server}/network.html")
    await driver.click(_button("#ok", "查询订单"))
    await asyncio.sleep(0.3)
    await driver.wait_for(
        kind="response",
        value="/api/orders",
        status=200,
        method="GET",
        timeout_ms=2000,
    )
    records = driver.responses
    matched = [
        item for item in records if item["url"].endswith("/api/orders")
    ]
    assert matched
    assert matched[-1]["status"] == 200
    assert matched[-1]["method"] == "GET"
    assert matched[-1]["ok"] is True
    assert matched[-1]["resource_type"] == "fetch"


@pytest.mark.asyncio
async def test_wait_response_polls_for_new_response(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """wait 应轮询等待点击后新产生的响应。"""
    await driver.page.goto(f"{local_http_server}/network.html")
    waiter = asyncio.create_task(
        driver.wait_for(
            kind="response",
            value="*/api/slow*",
            status=200,
            timeout_ms=5000,
        )
    )
    await asyncio.sleep(0.1)
    await driver.click(_button("#slow", "慢请求"))
    await asyncio.wait_for(waiter, timeout=3)


@pytest.mark.asyncio
async def test_wait_response_status_mismatch_reports_observed(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """状态码不匹配应超时，并包含已观察到的匹配 URL 的状态/方法。"""
    await driver.page.goto(f"{local_http_server}/network.html")
    await driver.click(_button("#error", "错误请求"))
    await asyncio.sleep(0.2)
    with pytest.raises(ActionError) as exc_info:
        await driver.wait_for(
            kind="response",
            value="/api/error",
            status=200,
            timeout_ms=250,
        )
    assert exc_info.value.error_type == ErrorType.TIMEOUT
    message = exc_info.value.message
    assert "/api/error" in message
    assert "500" in message
    assert "GET" in message


@pytest.mark.asyncio
async def test_wait_response_method_mismatch_reports_observed(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """方法不匹配应超时并给出已观察到的状态/方法。"""
    await driver.page.goto(f"{local_http_server}/network.html")
    await driver.click(_button("#ok", "查询订单"))
    await asyncio.sleep(0.2)
    with pytest.raises(ActionError) as exc_info:
        await driver.wait_for(
            kind="response",
            value="/api/orders",
            method="POST",
            timeout_ms=200,
        )
    message = exc_info.value.message
    assert "GET" in message
    assert "200" in message


@pytest.mark.asyncio
async def test_wait_response_requires_value(driver: PlaywrightDriver) -> None:
    """缺少 value 应给出清晰错误。"""
    with pytest.raises(ActionError) as exc_info:
        await driver.wait_for(kind="response", value="", timeout_ms=100)
    assert exc_info.value.error_type == ErrorType.UNKNOWN
    assert "value" in exc_info.value.message


@pytest.mark.asyncio
async def test_requestfailed_recorded(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """requestfailed 应记录 status=None、ok=False 与 failure。"""
    await driver.page.goto(f"{local_http_server}/network.html")

    async def _abort(route) -> None:  # noqa: ANN001
        await route.abort()

    await driver.page.route("**/abort-me", _abort)
    await driver.page.evaluate("fetch('/abort-me').catch(() => {})")
    await asyncio.sleep(0.4)
    failed = [
        item
        for item in driver.responses
        if item["url"].endswith("/abort-me")
    ]
    assert failed
    assert failed[-1]["status"] is None
    assert failed[-1]["ok"] is False
    assert failed[-1]["failure"]


@pytest.mark.asyncio
async def test_new_page_also_records_responses(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """新标签页也应挂载响应监听。"""
    await driver.page.goto(f"{local_http_server}/welcome.html")
    await driver.new_tab(f"{local_http_server}/network.html")
    await driver.click(_button("#ok", "查询订单"))
    await driver.wait_for(
        kind="response",
        value="/api/orders",
        status=200,
        timeout_ms=3000,
    )


@pytest.mark.asyncio
async def test_read_responses_and_assert_response_status(
    driver: PlaywrightDriver,
    local_http_server: str,
    fake_llm,
) -> None:
    """read(responses) 与 assert(response_status) 应可用。"""
    await driver.page.goto(f"{local_http_server}/network.html")
    await driver.click(_button("#error", "错误请求"))
    await asyncio.sleep(0.2)
    raw = await driver.read(kind="responses")
    records = json.loads(raw)
    assert any(
        item["url"].endswith("/api/error") and item["status"] == 500
        for item in records
    )

    fake_llm.responses = [
        {
            "action": "assert",
            "kind": "response_status",
            "value": "/api/error",
            "expected": 500,
        },
        {"action": "finish", "status": "success", "summary": "完成"},
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=3)
    result = await runner.run(goal="确认接口状态")
    assert result.status == TaskStatus.SUCCESS
    assertion = runner.transcript.steps[0].assertion
    assert assertion is not None
    assert assertion["status"] == "passed"

    fake_llm.responses = [
        {
            "action": "assert",
            "kind": "response_status",
            "value": "/api/error",
            "expected": 200,
        },
        {"action": "finish", "status": "success", "summary": "结束"},
    ]
    runner2 = FlashRunner(driver=driver, llm=fake_llm, max_steps=3)
    await runner2.run(goal="确认接口状态")
    failed = runner2.transcript.steps[0].assertion
    assert failed is not None
    assert failed["status"] == "failed"

    fake_llm.responses = [
        {
            "action": "assert",
            "kind": "response_status",
            "value": "/api/not-found",
            "expected": 200,
        },
        {"action": "finish", "status": "success", "summary": "结束"},
    ]
    runner3 = FlashRunner(driver=driver, llm=fake_llm, max_steps=3)
    await runner3.run(goal="确认接口状态")
    missing = runner3.transcript.steps[0].assertion
    assert missing is not None
    assert missing["status"] == "failed"
