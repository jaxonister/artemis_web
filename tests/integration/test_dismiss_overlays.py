"""一键关闭非表单弹窗测试。"""

import pytest

from artemis_web.config.settings import settings


@pytest.mark.asyncio
async def test_dismiss_overlays_skips_form_dialog(driver) -> None:
    """应关闭广告弹窗，保留包含输入框的表单弹窗。"""
    await driver.page.set_content(
        """
        <div class="modal" id="ad1"
             style="position:fixed;left:10px;top:10px;width:200px;height:100px">
          广告一<button class="close"
             onclick="document.getElementById('ad1').remove()">×</button>
        </div>
        <div class="modal" id="ad2"
             style="position:fixed;left:10px;top:150px;width:200px;height:100px">
          广告二<button class="close"
             onclick="document.getElementById('ad2').remove()">关闭</button>
        </div>
        <div role="dialog" id="login"
             style="position:fixed;left:10px;top:300px;width:240px;height:140px">
          <input aria-label="用户名">
          <button class="close"
             onclick="document.getElementById('login').remove()">×</button>
        </div>
        """
    )
    dismissed = await driver.dismiss_overlays(max_count=5)
    assert len(dismissed) == 2
    assert await driver.page.locator("#ad1").count() == 0
    assert await driver.page.locator("#ad2").count() == 0
    assert await driver.page.locator("#login").count() == 1


@pytest.mark.asyncio
async def test_dismiss_overlays_respects_max_count(driver) -> None:
    """关闭数量不应超过 max_count。"""
    await driver.page.set_content(
        """
        <div class="modal" id="a"
             style="position:fixed;left:0;top:0;width:100px;height:100px">
          <button class="close"
             onclick="document.getElementById('a').remove()">×</button>
        </div>
        <div class="modal" id="b"
             style="position:fixed;left:0;top:120px;width:100px;height:100px">
          <button class="close"
             onclick="document.getElementById('b').remove()">×</button>
        </div>
        """
    )
    dismissed = await driver.dismiss_overlays(max_count=1)
    assert len(dismissed) == 1
    assert await driver.page.locator("#b").count() == 1


@pytest.mark.asyncio
async def test_auto_dismiss_after_navigate(driver, monkeypatch) -> None:
    """开启自动清理后，导航完成应关闭非表单弹窗。"""
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_AUTO_DISMISS_OVERLAYS",
        True,
    )
    html = (
        "<div class=\"modal\" id=\"ad\" "
        "style=\"position:fixed;left:0;top:0;width:100px;height:100px\">"
        "<button class=\"close\" "
        "onclick=\"document.getElementById('ad').remove()\">×</button>"
        "</div>"
    )
    await driver.navigate(f"data:text/html,{html}")
    assert await driver.page.locator("#ad").count() == 0
