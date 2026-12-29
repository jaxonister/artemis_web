"""CLI 单元测试。"""

from typer.testing import CliRunner

from artemis_web.cli.main import (
    app,
    resolve_cli_headless,
    status_to_exit_code,
)


def test_cli_help_lists_commands() -> None:
    """帮助信息应列出核心命令。"""
    result = CliRunner().invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "run" in result.output
    assert "mcp" in result.output
    assert "generate" in result.output


def test_cli_run_has_no_url_option() -> None:
    """run 命令不再接受独立的 --url 参数。"""
    result = CliRunner().invoke(app, ["run", "--help"])
    assert result.exit_code == 0
    assert "--url" not in result.output


def test_cli_headless_resolution() -> None:
    """--headed 关闭时交给配置，开启时强制有头。"""
    assert resolve_cli_headless(headed=True) is False
    assert resolve_cli_headless(headed=False) is None


def test_cli_exit_code() -> None:
    """成功返回 0，其余返回 1。"""
    assert status_to_exit_code("success") == 0
    assert status_to_exit_code("failed") == 1


class _BlockingLlm:
    """第一步完成后挂起，用于验证 CLI 收到 SIGTERM 的优雅收尾。"""

    def __init__(self) -> None:
        import asyncio

        self.calls = 0
        self.started = asyncio.Event()

    async def complete_json(self, **kwargs) -> dict:
        import asyncio

        self.calls += 1
        if self.calls == 1:
            return {
                "action": "navigate",
                "url": "data:text/html;charset=utf-8,<div>step1</div>",
            }
        self.started.set()
        await asyncio.sleep(30)
        return {"action": "finish", "status": "success", "summary": "x"}


def test_cli_run_sigterm_saves_state_and_reports(tmp_path, monkeypatch) -> None:
    """CLI 收到 SIGTERM 时应保存状态、已有步骤并生成报告。"""
    import asyncio
    import json
    import os
    import signal

    import pytest
    import typer

    from artemis_web.cli import main as cli_main
    from artemis_web.trace.store import TraceStore

    store = TraceStore(tmp_path / "traces")
    llm = _BlockingLlm()
    monkeypatch.setattr(cli_main, "_store", lambda: store)
    monkeypatch.setattr(cli_main, "_create_llm", lambda: llm)
    monkeypatch.setattr(cli_main, "_prepare_logging", lambda: None)
    old_handler = signal.getsignal(signal.SIGTERM)

    async def _run() -> None:
        loop = asyncio.get_running_loop()
        task = asyncio.create_task(
            cli_main._run_task(
                goal="优雅停止",
                headed=False,
                max_steps=None,
                takeover=False,
            )
        )
        await asyncio.wait_for(llm.started.wait(), timeout=10)
        os.kill(os.getpid(), signal.SIGTERM)
        with pytest.raises(typer.Exit) as exc_info:
            await asyncio.wait_for(task, timeout=15)
        assert exc_info.value.exit_code == 1
        loop.remove_signal_handler(signal.SIGTERM)

    try:
        asyncio.run(_run())
    finally:
        signal.signal(signal.SIGTERM, old_handler)

    task_dirs = [
        child
        for child in (tmp_path / "traces").iterdir()
        if child.is_dir() and (child / "status.json").exists()
    ]
    assert len(task_dirs) == 1
    task_dir = task_dirs[0]
    status = json.loads(
        (task_dir / "status.json").read_text(encoding="utf-8")
    )
    assert status["status"] == "stopped"
    trace = json.loads(
        (task_dir / "trace.json").read_text(encoding="utf-8")
    )
    assert trace and trace[0]["action"]["action"] == "navigate"
    for name in ("report.html", "report.md", "report.json"):
        assert (task_dir / name).exists(), name


def test_cli_waits_for_close_and_registry_task_before_force_exit(
    tmp_path,
    monkeypatch,
) -> None:
    """CLI 必须在驱动关闭与注册表收尾完成后才允许强制退出。"""
    import asyncio

    import pytest
    import typer

    from artemis_web.cli import main as cli_main
    from artemis_web.config.settings import settings
    from artemis_web.drivers.playwright_driver import PlaywrightDriver
    from artemis_web.drivers.types import PageSnapshot
    from artemis_web.runtime.task_registry import TaskRegistry
    from artemis_web.trace.store import TraceStore

    store = TraceStore(tmp_path / "traces")
    close_started = asyncio.Event()
    allow_close = asyncio.Event()
    close_completed = asyncio.Event()

    class SlowCloseDriver(PlaywrightDriver):
        """关闭需等待放行的假驱动。"""

        def __init__(self) -> None:
            super().__init__(headless=True)

        async def launch(self) -> None:
            return None

        async def snapshot(
            self,
            *,
            screenshot: bool = False,
            deadline: float | None = None,
        ) -> PageSnapshot:
            return PageSnapshot(
                url="https://example.test/",
                title="Demo",
            )

        @property
        def current_url(self) -> str:
            return "https://example.test/"

        async def capture_screenshot_base64(self) -> str:
            return ""

        async def close(self) -> None:
            close_started.set()
            await allow_close.wait()
            close_completed.set()

    class FinishLlm:
        async def complete_json(self, **kwargs) -> dict:
            return {
                "action": "finish",
                "status": "success",
                "summary": "完成",
            }

    driver = SlowCloseDriver()

    def _fake_build_driver(
        self,
        *,
        task_id,
        human_takeover,
        driver_factory,
        headless,
        storage_state=None,
        save_storage_state=None,
    ):
        return driver

    monkeypatch.setattr(
        TaskRegistry,
        "_build_driver",
        _fake_build_driver,
    )
    monkeypatch.setattr(cli_main, "_store", lambda: store)
    monkeypatch.setattr(
        cli_main,
        "_create_llm",
        lambda: FinishLlm(),
    )
    monkeypatch.setattr(cli_main, "_prepare_logging", lambda: None)
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_CLI_FORCE_EXIT",
        True,
    )
    exit_codes: list[int] = []
    monkeypatch.setattr(
        cli_main.os,
        "_exit",
        lambda code: exit_codes.append(code),
    )
    wait_calls: list[str] = []
    wait_states: list[dict] = []
    original_wait = TaskRegistry.wait

    async def _spy_wait(self, task_id: str) -> None:
        wait_calls.append(task_id)
        await original_wait(self, task_id)
        wait_states.append(
            {
                "close_completed": close_completed.is_set(),
                "report_exists": (
                    store.task_dir(task_id) / "report.html"
                ).exists(),
            }
        )

    monkeypatch.setattr(TaskRegistry, "wait", _spy_wait)

    async def _run() -> None:
        task = asyncio.create_task(
            cli_main._run_task(
                goal="等待收尾",
                headed=False,
                max_steps=None,
                takeover=False,
            )
        )
        await asyncio.wait_for(close_started.wait(), timeout=10)
        await asyncio.sleep(1.2)
        assert exit_codes == []
        assert not task.done()
        allow_close.set()
        with pytest.raises(typer.Exit) as exc_info:
            await asyncio.wait_for(task, timeout=15)
        assert exc_info.value.exit_code == 0

    asyncio.run(_run())
    assert exit_codes == [0]
    assert len(wait_calls) == 1
    assert wait_states[0]["close_completed"] is True
    assert wait_states[0]["report_exists"] is True
