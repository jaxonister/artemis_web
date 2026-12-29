"""系统文件选择器上传集成测试。"""

from pathlib import Path

import pytest

from artemis_web.constants import ErrorType
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ActionError, ElementDescriptor


def _descriptor(selector: str, name: str) -> ElementDescriptor:
    return ElementDescriptor(
        ref="e1",
        role="button",
        name=name,
        css_path=selector,
    )


@pytest.mark.asyncio
async def test_upload_hidden_input_via_button_filechooser(
    driver: PlaywrightDriver,
    local_http_server: str,
    tmp_path: Path,
) -> None:
    """隐藏 file input + 按钮触发时应捕获 file chooser 并设置多文件。"""
    first = tmp_path / "a.txt"
    second = tmp_path / "b.pdf"
    first.write_text("a", encoding="utf-8")
    second.write_text("b", encoding="utf-8")
    await driver.page.goto(f"{local_http_server}/upload_chooser.html")
    await driver.upload(
        _descriptor("#trigger", "选择文件"),
        [str(first), str(second)],
    )
    assert await driver.page.evaluate("window.__picked") == ["a.txt", "b.pdf"]


@pytest.mark.asyncio
async def test_upload_via_label_filechooser(
    driver: PlaywrightDriver,
    local_http_server: str,
    tmp_path: Path,
) -> None:
    """label 关联隐藏 input 时点击 label 也应弹出 file chooser。"""
    upload_file = tmp_path / "label.txt"
    upload_file.write_text("label", encoding="utf-8")
    await driver.page.goto(f"{local_http_server}/upload_chooser.html")
    await driver.upload(
        ElementDescriptor(
            ref="e1",
            role="button",
            name="上传标签",
            tag="label",
            css_path="#label",
        ),
        [str(upload_file)],
    )
    assert await driver.page.evaluate("window.__picked") == ["label.txt"]


@pytest.mark.asyncio
async def test_upload_no_file_chooser_times_out(
    driver: PlaywrightDriver,
    local_http_server: str,
    tmp_path: Path,
) -> None:
    """点击不触发文件选择器的控件应报清晰超时错误。"""
    upload_file = tmp_path / "x.txt"
    upload_file.write_text("x", encoding="utf-8")
    await driver.page.goto(f"{local_http_server}/upload_chooser.html")
    driver._action_timeout_ms = 300
    with pytest.raises(ActionError) as exc_info:
        await driver.upload(
            _descriptor("#noop", "无选择器"),
            [str(upload_file)],
        )
    assert exc_info.value.error_type == ErrorType.TIMEOUT
    assert "文件选择器" in exc_info.value.message


@pytest.mark.asyncio
async def test_upload_missing_file_still_validated(
    driver: PlaywrightDriver,
    local_http_server: str,
    tmp_path: Path,
) -> None:
    """文件不存在时仍应报 NOT_FOUND。"""
    await driver.page.goto(f"{local_http_server}/upload_chooser.html")
    with pytest.raises(ActionError) as exc_info:
        await driver.upload(
            _descriptor("#trigger", "选择文件"),
            [str(tmp_path / "missing.txt")],
        )
    assert exc_info.value.error_type == ErrorType.NOT_FOUND
