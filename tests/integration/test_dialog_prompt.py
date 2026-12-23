"""原生 prompt 对话框输入集成测试。"""

import pytest

from artemis_web.drivers.types import ElementDescriptor


@pytest.mark.asyncio
async def test_click_with_dialog_text_fills_prompt(driver) -> None:
    """点击触发 prompt 时应使用 dialog_text 作为输入。"""
    await driver.page.set_content(
        """
        <button onclick="document.title =
            prompt('请输入', 'default') || 'empty'">Prompt</button>
        """
    )
    descriptor = ElementDescriptor(
        ref="e1",
        role="button",
        name="Prompt",
        css_path="button",
    )
    await driver.click(descriptor, dialog_text="Artemis")
    await driver.page.wait_for_timeout(200)
    assert await driver.page.title() == "Artemis"
    assert any(
        event["type"] == "prompt" for event in driver.dialog_events
    )
