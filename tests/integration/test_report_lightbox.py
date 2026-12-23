"""报告截图灯箱导航集成测试。"""

import base64
from pathlib import Path

import pytest

from artemis_web.reporting.builder import build_report_model_from_data
from artemis_web.reporting.html import render_html_report

_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0l"
    "EQVR42mP8/x8AAusB9Y9Z0YQAAAAASUVORK5CYII="
)


@pytest.mark.asyncio
async def test_lightbox_prev_next_and_keyboard(driver_page, tmp_path) -> None:
    """灯箱应支持按步骤切换、计数、首尾禁用和键盘操作。"""
    screenshots = tmp_path / "screenshots"
    screenshots.mkdir()
    (screenshots / "0001.png").write_bytes(_PNG)
    (screenshots / "0002.png").write_bytes(_PNG)
    steps = [
        {
            "index": 1,
            "action": {"action": "click", "ref": "e1"},
            "target": {"role": "button", "name": "登录"},
            "result": {"status": "ok", "message": "成功"},
        },
        {
            "index": 2,
            "action": {"action": "fill", "ref": "e2"},
            "target": {"role": "textbox", "name": "用户名"},
            "result": {"status": "ok", "message": "成功"},
        },
    ]
    model = build_report_model_from_data(
        status={"task_id": "t", "status": "success", "goal": "登录"},
        steps=steps,
        task_dir=tmp_path,
    )
    report_path = tmp_path / "report.html"
    report_path.write_text(
        render_html_report(report=model),
        encoding="utf-8",
    )
    await driver_page.goto(report_path.as_uri())

    links = driver_page.locator(".shot-link")
    assert await links.count() == 2
    await links.nth(0).click()
    assert await driver_page.locator("#lightbox").is_visible()
    assert (
        await driver_page.locator("#lightbox-counter").inner_text()
    ) == "1 / 2"
    assert await driver_page.locator("#lightbox-prev").is_disabled()
    assert not await driver_page.locator("#lightbox-next").is_disabled()
    assert "0001.png" in (
        await driver_page.locator("#lightbox-image").get_attribute("src") or ""
    )

    await driver_page.locator("#lightbox-next").click()
    assert (
        await driver_page.locator("#lightbox-counter").inner_text()
    ) == "2 / 2"
    assert await driver_page.locator("#lightbox-next").is_disabled()
    assert "0002.png" in (
        await driver_page.locator("#lightbox-image").get_attribute("src") or ""
    )

    await driver_page.keyboard.press("ArrowLeft")
    assert (
        await driver_page.locator("#lightbox-counter").inner_text()
    ) == "1 / 2"

    await driver_page.evaluate(
        """
        () => {
          const lightbox = document.getElementById('lightbox');
          const fire = (type, x) => {
            const touch = new Touch({
              identifier: 1,
              target: lightbox,
              clientX: x,
              clientY: 200,
            });
            lightbox.dispatchEvent(new TouchEvent(type, {
              touches: type === 'touchend' ? [] : [touch],
              changedTouches: [touch],
              bubbles: true,
              cancelable: true,
            }));
          };
          fire('touchstart', 300);
          fire('touchend', 100);
        }
        """
    )
    assert (
        await driver_page.locator("#lightbox-counter").inner_text()
    ) == "2 / 2"

    await driver_page.keyboard.press("Escape")
    assert await driver_page.locator("#lightbox").is_hidden()


@pytest.mark.asyncio
async def test_intercepted_step_is_not_counted_as_failed(
    driver_page,
    tmp_path,
) -> None:
    """finish_check 应显示为校验拦截，且不出现在失败筛选中。"""
    model = build_report_model_from_data(
        status={"task_id": "t", "status": "success", "goal": "登录"},
        steps=[
            {
                "index": 1,
                "action": {
                    "action": "finish_check",
                    "completed": False,
                    "reason": "缺少上传",
                    "missing": ["上传图片"],
                },
                "result": {
                    "status": "error",
                    "message": "完成校验未通过：缺少上传",
                },
            },
            {
                "index": 2,
                "action": {"action": "read", "kind": "text"},
                "result": {"status": "ok", "message": "读取成功"},
            },
        ],
        task_dir=tmp_path,
    )
    report_path = tmp_path / "report.html"
    report_path.write_text(
        render_html_report(report=model),
        encoding="utf-8",
    )
    await driver_page.goto(report_path.as_uri())
    await driver_page.locator('[data-filter="failed"]').click()
    assert await driver_page.locator("#step-1").is_hidden()
    assert (
        await driver_page.locator("#step-1").get_attribute("data-status")
    ) == "intercepted"


@pytest.mark.asyncio
async def test_lightbox_hides_nav_for_single_screenshot(
    driver_page,
    tmp_path,
) -> None:
    """只有一张截图时隐藏上一张/下一张按钮。"""
    screenshots = tmp_path / "screenshots"
    screenshots.mkdir()
    (screenshots / "0001.png").write_bytes(_PNG)
    model = build_report_model_from_data(
        status={"task_id": "t", "status": "success", "goal": "登录"},
        steps=[
            {
                "index": 1,
                "action": {"action": "click", "ref": "e1"},
                "target": {"role": "button", "name": "登录"},
                "result": {"status": "ok", "message": "成功"},
            }
        ],
        task_dir=tmp_path,
    )
    report_path = tmp_path / "report.html"
    report_path.write_text(
        render_html_report(report=model),
        encoding="utf-8",
    )
    await driver_page.goto(report_path.as_uri())
    await driver_page.locator(".shot-link").first.click()
    assert await driver_page.locator("#lightbox-prev").is_hidden()
    assert await driver_page.locator("#lightbox-next").is_hidden()
