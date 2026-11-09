"""DOM 稳定等待单元测试。"""

import pytest

from artemis_web.perception.stability import wait_for_dom_stable


@pytest.mark.asyncio
async def test_wait_returns_true_on_stable_page(driver_page) -> None:
    """页面不再变化时应返回 True。"""
    await driver_page.set_content("<div>stable</div>")
    assert await wait_for_dom_stable(driver_page, timeout_ms=1000) is True
