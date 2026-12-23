"""iframe 正文与表格读取集成测试。"""

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.drivers.types import PageSnapshot
from artemis_web.llm.schemas import ReadAction


@pytest.mark.asyncio
async def test_read_iframe_text_by_frame_index(driver) -> None:
    """应能按 frame_index 读取 iframe 正文。"""
    await driver.page.set_content(
        '<iframe srcdoc="<body>父 iframe 文本</body>"></iframe>'
    )
    await driver.page.wait_for_timeout(200)
    text = await driver.read(kind="text", frame_index=1)
    assert "父 iframe 文本" in text


@pytest.mark.asyncio
async def test_read_text_ignores_hidden_modal(driver) -> None:
    """隐藏的 dialog 不应导致页面正文读取为空。"""
    await driver.page.set_content(
        """
        <div role="dialog" style="display:none">隐藏弹窗</div>
        <main>页面正文内容</main>
        """
    )
    text = await driver.read(kind="text")
    assert "页面正文内容" in text


@pytest.mark.asyncio
async def test_read_html_table(driver) -> None:
    """应能读取标准 HTML 表格。"""
    await driver.page.set_content(
        """
        <table>
          <tr><th>Name</th><th>Status</th></tr>
          <tr><td>John</td><td>Pending</td></tr>
        </table>
        """
    )
    text = await driver.read(kind="table")
    assert "Name | Status" in text
    assert "John | Pending" in text


@pytest.mark.asyncio
async def test_read_role_table(driver) -> None:
    """应能读取 ARIA role=table 的 div 表格。"""
    await driver.page.set_content(
        """
        <div role="table">
          <div role="row">
            <div role="columnheader">姓名</div>
            <div role="columnheader">状态</div>
          </div>
          <div role="row">
            <div role="cell">张三</div>
            <div role="cell">已批准</div>
          </div>
        </div>
        """
    )
    text = await driver.read(kind="table")
    assert "姓名 | 状态" in text
    assert "张三 | 已批准" in text


@pytest.mark.asyncio
async def test_runner_read_table_action(driver, fake_llm) -> None:
    """ReadAction 的 table 类型应把表格文本返回给模型。"""
    await driver.page.set_content(
        "<table><tr><td>A</td><td>B</td></tr></table>"
    )
    runner = FlashRunner(driver=driver, llm=fake_llm)
    message = await runner._execute(
        action=ReadAction(kind="table"),
        snapshot=PageSnapshot(url=driver.current_url, title="表格"),
    )
    assert "读取结果" in message
    assert "A | B" in message
