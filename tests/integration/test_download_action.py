"""文件下载动作集成测试。"""

from pathlib import Path

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.constants import ErrorType, TaskStatus
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ActionError, ElementDescriptor


def _descriptor(selector: str, name: str, *, role: str = "button") -> ElementDescriptor:
    return ElementDescriptor(
        ref="e1",
        role=role,
        name=name,
        css_path=selector,
    )


@pytest.mark.asyncio
async def test_download_declared_link_and_read(
    driver: PlaywrightDriver,
    local_http_server: str,
    tmp_path: Path,
) -> None:
    """点击 <a download> 应落盘、记录元信息并可被 read(downloads) 读取。"""
    driver._download_dir = tmp_path / "downloads"
    await driver.page.goto(f"{local_http_server}/download.html")
    record = await driver.download(
        _descriptor("#declared", "下载文本", role="link"),
        timeout_ms=5000,
    )
    target = Path(record["path"])
    assert target == tmp_path / "downloads" / "declared.txt"
    assert target.read_text(encoding="utf-8") == "hello-download"
    assert record["filename"] == "declared.txt"
    assert record["suggested_filename"] == "declared.txt"
    assert record["size"] == len(b"hello-download")
    assert record["url"]
    assert record["duration_ms"] >= 0
    assert driver.downloads[-1]["filename"] == "declared.txt"

    summary = await driver.read(kind="downloads")
    assert '"declared.txt"' in summary


@pytest.mark.asyncio
async def test_download_blob_and_sanitize_filename(
    driver: PlaywrightDriver,
    local_http_server: str,
    tmp_path: Path,
) -> None:
    """Blob 下载应保存指定文件名；危险路径应被清洗。"""
    driver._download_dir = tmp_path / "downloads"
    await driver.page.goto(f"{local_http_server}/download.html")
    record = await driver.download(
        _descriptor("#blob", "下载 Blob", role="link"),
        filename="../../evil/../blob.txt",
        timeout_ms=5000,
    )
    target = Path(record["path"])
    assert target.parent == tmp_path / "downloads"
    assert ".." not in target.name
    assert "/" not in target.name
    assert target.name == "evilblob.txt"
    assert target.read_text(encoding="utf-8") == "blob-content-中文"


@pytest.mark.asyncio
async def test_download_duplicate_name_does_not_overwrite(
    driver: PlaywrightDriver,
    local_http_server: str,
    tmp_path: Path,
) -> None:
    """重名下载应自动改名，不覆盖已有文件。"""
    driver._download_dir = tmp_path / "downloads"
    await driver.page.goto(f"{local_http_server}/download.html")
    descriptor = _descriptor("#declared", "下载文本", role="link")
    first = await driver.download(descriptor, filename="report.txt", timeout_ms=5000)
    second = await driver.download(descriptor, filename="report.txt", timeout_ms=5000)
    assert first["filename"] == "report.txt"
    assert second["filename"] == "report (1).txt"
    assert Path(first["path"]).is_file()
    assert Path(second["path"]).is_file()


@pytest.mark.asyncio
async def test_download_timeout_raises_action_error(
    driver: PlaywrightDriver,
    local_http_server: str,
    tmp_path: Path,
) -> None:
    """没有下载事件时应返回清晰的超时 ActionError。"""
    driver._download_dir = tmp_path / "downloads"
    await driver.page.goto(f"{local_http_server}/download.html")
    with pytest.raises(ActionError) as exc_info:
        await driver.download(
            _descriptor("#noop", "无下载"),
            timeout_ms=200,
        )
    assert exc_info.value.error_type == ErrorType.TIMEOUT
    assert "下载" in exc_info.value.message
    assert "超时" in exc_info.value.message


@pytest.mark.asyncio
async def test_runner_download_and_assert_download_exists(
    driver: PlaywrightDriver,
    local_http_server: str,
    tmp_path: Path,
    fake_llm,
) -> None:
    """runner 应执行 download，并通过 assert(download_exists) 校验。"""
    driver._download_dir = tmp_path / "downloads"
    await driver.page.goto(f"{local_http_server}/download.html")
    descriptor = _descriptor("#declared", "下载文本", role="link")
    await driver.download(descriptor, filename="report.xlsx", timeout_ms=5000)

    fake_llm.responses = [
        {
            "action": "assert",
            "kind": "download_exists",
            "value": "report.xlsx",
        },
        {"action": "finish", "status": "success", "summary": "下载完成"},
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=3)
    result = await runner.run(goal="下载报表")
    assert result.status == TaskStatus.SUCCESS
    assertion = runner.transcript.steps[0].assertion
    assert assertion is not None
    assert assertion["status"] == "passed"

    # 执行 download 动作本身
    fake_llm.responses = [
        {"action": "download", "ref": "e1", "filename": "from_runner.txt"},
        {"action": "finish", "status": "success", "summary": "下载完成"},
    ]
    snapshot = await driver.snapshot()
    ref = next(
        element.ref
        for element in snapshot.elements
        if element.css_path == "#declared"
        or element.name == "下载文本"
    )
    fake_llm.responses[0]["ref"] = ref
    runner2 = FlashRunner(driver=driver, llm=fake_llm, max_steps=3)
    result2 = await runner2.run(goal="下载报表")
    assert result2.status == TaskStatus.SUCCESS
    assert "下载完成" in runner2.transcript.steps[0].message
    assert (tmp_path / "downloads" / "from_runner.txt").is_file()


@pytest.mark.asyncio
async def test_assert_download_exists_fails_when_missing(
    driver: PlaywrightDriver,
    local_http_server: str,
    tmp_path: Path,
    fake_llm,
) -> None:
    """download_exists 未命中时应失败。"""
    driver._download_dir = tmp_path / "downloads"
    await driver.page.goto(f"{local_http_server}/download.html")
    fake_llm.responses = [
        {
            "action": "assert",
            "kind": "download_exists",
            "value": "missing.txt",
        },
        {"action": "finish", "status": "success", "summary": "结束"},
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=3)
    await runner.run(goal="校验下载")
    assertion = runner.transcript.steps[0].assertion
    assert assertion is not None
    assert assertion["status"] == "failed"
