"""瞬时浮层选项点击重试集成测试。"""

import pytest

from artemis_web.constants import ErrorType
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ActionError, ElementDescriptor


def _option_descriptor(
    *,
    name: str,
    css_path: str,
) -> ElementDescriptor:
    return ElementDescriptor(
        ref="e1",
        role="option",
        name=name,
        tag="div",
        css_path=css_path,
    )


@pytest.mark.asyncio
async def test_click_option_retries_visible_candidate_after_not_visible(
    driver: PlaywrightDriver,
) -> None:
    """首次定位隐藏选项返回 not_visible 后，应按当前可见选项重试成功。"""
    await driver.page.set_content(
        """
        <div id="ac-list" role="listbox">
          <div id="hidden-opt" role="option" aria-label="E820"
               style="display: none">E820</div>
          <div id="visible-opt" role="option" aria-label="Alpha"
               onclick="window.__picked='E820'">E820 selected</div>
        </div>
        """
    )
    descriptor = _option_descriptor(name="E820", css_path="#hidden-opt")
    result = await driver.click(descriptor, wait_feedback=False)
    assert result == ""
    assert await driver.page.evaluate("window.__picked") == "E820"


@pytest.mark.asyncio
async def test_click_option_reports_existing_input_value_when_overlay_closed(
    driver: PlaywrightDriver,
) -> None:
    """浮层关闭且输入框值已体现选中结果时不强制失败，返回当前值信息。"""
    await driver.page.set_content(
        """
        <input id="city-input" type="text" aria-label="城市" value="上海">
        <div id="ac-list" role="listbox" style="display: none">
          <div id="gone-opt" role="option" aria-label="上海">上海</div>
        </div>
        """
    )
    descriptor = _option_descriptor(name="上海", css_path="#gone-opt")
    result = await driver.click(descriptor, wait_feedback=False)
    assert "当前值已为“上海”" in result
    assert await driver.page.input_value("#city-input") == "上海"
    assert await driver.page.evaluate("window.__picked || ''") == ""


@pytest.mark.asyncio
async def test_click_button_in_overlay_retries_after_timeout(
    driver: PlaywrightDriver,
    monkeypatch,
) -> None:
    """可见 listbox 弹层中的 button 首次 TIMEOUT 后应按文本重试点击一次。"""
    await driver.page.set_content(
        """
        <div id="overlay-list" role="listbox">
          <button id="target-btn" type="button"
                  onclick="window.__picked='load-more'">Load more</button>
        </div>
        """
    )
    core_calls = {"count": 0}

    async def fake_click_core(element, **kwargs):
        core_calls["count"] += 1
        raise ActionError(
            error_type=ErrorType.TIMEOUT,
            message="click e1 超时：simulated timeout",
        )

    monkeypatch.setattr(driver, "_click_core", fake_click_core)
    descriptor = ElementDescriptor(
        ref="e1",
        role="button",
        name="Load more",
        tag="button",
        text="Load more",
        css_path="#target-btn",
    )
    result = await driver.click(descriptor, wait_feedback=False)
    assert result == ""
    assert core_calls["count"] == 1
    assert await driver.page.evaluate("window.__picked") == "load-more"


@pytest.mark.asyncio
async def test_click_button_timeout_retry_reports_clear_error(
    driver: PlaywrightDriver,
    monkeypatch,
) -> None:
    """可见弹层中没有匹配按钮时重试一次后返回明确错误。"""
    await driver.page.set_content(
        """
        <div role="listbox">
          <button type="button">Other action</button>
        </div>
        """
    )

    async def fake_click_core(element, **kwargs):
        raise ActionError(
            error_type=ErrorType.TIMEOUT,
            message="click e1 超时：simulated timeout",
        )

    monkeypatch.setattr(driver, "_click_core", fake_click_core)
    descriptor = ElementDescriptor(
        ref="e1",
        role="button",
        name="Load more",
        tag="button",
        text="Load more",
        css_path="#missing-btn",
    )
    with pytest.raises(ActionError) as exc_info:
        await driver.click(descriptor, wait_feedback=False)
    assert exc_info.value.error_type is ErrorType.TIMEOUT
    assert "Load more" in exc_info.value.message
    assert "重试时当前可见浮层中未找到匹配选项" in exc_info.value.message


@pytest.mark.asyncio
async def test_click_option_retry_failure_returns_clear_error(
    driver: PlaywrightDriver,
) -> None:
    """重试一次仍找不到可见匹配选项时返回明确错误。"""
    await driver.page.set_content(
        """
        <div id="ac-list" role="listbox">
          <div id="other-opt" role="option"
               onclick="window.__picked='Other'">Other</div>
        </div>
        """
    )
    descriptor = _option_descriptor(name="E820", css_path="#missing-opt")
    with pytest.raises(ActionError) as exc_info:
        await driver.click(descriptor, wait_feedback=False)
    assert exc_info.value.error_type is ErrorType.NOT_FOUND
    message = exc_info.value.message
    assert "E820" in message
    assert "重试时当前可见浮层中未找到匹配选项" in message
    assert await driver.page.evaluate("window.__picked || ''") == ""
