"""storage 与 cookie 动作集成测试。"""

import json

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.constants import TaskStatus
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.llm.parser import ActionParseError
from artemis_web.llm.schemas import parse_action


@pytest.mark.asyncio
async def test_local_and_session_storage_driver(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """localStorage/sessionStorage 的 set/get/remove/clear 应生效。"""
    await driver.page.goto(f"{local_http_server}/welcome.html")

    assert (
        await driver.storage(
            scope="local", operation="set", key="token", value="abc"
        )
        == "ok"
    )
    assert (
        await driver.storage(scope="local", operation="get", key="token")
        == "abc"
    )
    assert (
        await driver.page.evaluate("localStorage.getItem('token')") == "abc"
    )
    assert (
        await driver.storage(scope="local", operation="remove", key="token")
        == "ok"
    )
    assert (
        await driver.storage(scope="local", operation="get", key="token")
        == ""
    )

    await driver.storage(
        scope="session", operation="set", key="k", value="v"
    )
    assert (
        await driver.page.evaluate("sessionStorage.getItem('k')") == "v"
    )
    assert (
        await driver.storage(scope="session", operation="get", key="k")
        == "v"
    )
    await driver.storage(scope="session", operation="clear")
    assert (
        await driver.page.evaluate("sessionStorage.length") == 0
    )

    await driver.storage(
        scope="local", operation="set", key="a", value="1"
    )
    await driver.storage(scope="local", operation="clear")
    assert await driver.page.evaluate("localStorage.length") == 0


@pytest.mark.asyncio
async def test_cookie_set_list_delete_clear(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """cookie 的 set/list/delete/clear 与页面刷新后的状态应正确。"""
    await driver.page.goto(f"{local_http_server}/welcome.html")

    await driver.cookie(
        operation="set",
        name="sid",
        value="123",
        url=local_http_server,
    )
    summary = json.loads(await driver.cookie(operation="list"))
    target = next(item for item in summary if item["name"] == "sid")
    assert target["value"] == "***"
    assert "123" not in json.dumps(summary)

    await driver.page.reload()
    assert "sid=123" in (await driver.page.evaluate("document.cookie"))

    await driver.cookie(
        operation="delete",
        name="sid",
        url=local_http_server,
    )
    await driver.page.reload()
    assert "sid=" not in (await driver.page.evaluate("document.cookie"))

    # 省略 url/domain 时默认使用当前页面 URL
    await driver.cookie(operation="set", name="default_cookie", value="1")
    cookies = await driver.context.cookies()
    assert any(cookie["name"] == "default_cookie" for cookie in cookies)

    # domain + path 形式
    await driver.cookie(
        operation="set",
        name="domain_cookie",
        value="2",
        domain="127.0.0.1",
        path="/",
    )
    await driver.cookie(
        operation="delete",
        name="domain_cookie",
        domain="127.0.0.1",
        path="/",
    )
    cookies = await driver.context.cookies()
    assert not any(cookie["name"] == "domain_cookie" for cookie in cookies)

    await driver.cookie(operation="clear")
    assert await driver.context.cookies() == []


@pytest.mark.asyncio
async def test_runner_storage_and_cookie_dispatch(
    driver: PlaywrightDriver,
    local_http_server: str,
    fake_llm,
) -> None:
    """runner 应分发 storage/cookie 动作并生成可读消息。"""
    fake_llm.responses = [
        {"action": "navigate", "url": f"{local_http_server}/welcome.html"},
        {
            "action": "storage",
            "scope": "local",
            "operation": "set",
            "key": "token",
            "value": "abc",
        },
        {
            "action": "storage",
            "scope": "local",
            "operation": "get",
            "key": "token",
        },
        {
            "action": "cookie",
            "operation": "set",
            "name": "sid",
            "value": "123",
            "url": local_http_server,
        },
        {"action": "cookie", "operation": "list"},
        {"action": "finish", "status": "success", "summary": "完成"},
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=8)
    result = await runner.run(goal="读写存储与 cookie")
    assert result.status == TaskStatus.SUCCESS
    messages = [step.message for step in runner.transcript.steps]
    assert any("localStorage[token]" in message for message in messages)
    assert any("读取结果：abc" in message for message in messages)
    assert any("cookie 列表" in message for message in messages)
    assert any("已设置 cookie：sid" in message for message in messages)
    assert all("123" not in message for message in messages[3:])


def test_storage_and_cookie_schema_validation() -> None:
    """storage/cookie 字段组合校验应拒绝非法请求。"""
    assert (
        parse_action(
            {
                "action": "storage",
                "scope": "local",
                "operation": "set",
                "key": "k",
                "value": "v",
            }
        ).operation
        == "set"
    )
    bad_payloads = [
        {"action": "storage", "scope": "local", "operation": "get"},
        {"action": "storage", "scope": "local", "operation": "remove"},
        {
            "action": "storage",
            "scope": "local",
            "operation": "set",
            "key": "k",
        },
        {
            "action": "storage",
            "scope": "other",
            "operation": "clear",
        },
        {"action": "cookie", "operation": "set", "name": "sid"},
        {"action": "cookie", "operation": "set", "value": "1"},
        {"action": "cookie", "operation": "delete", "name": "sid"},
        {"action": "cookie", "operation": "unknown"},
    ]
    for payload in bad_payloads:
        with pytest.raises(ActionParseError):
            parse_action(payload)
