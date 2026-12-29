"""ARTEMIS Web 命令行入口。"""

import asyncio
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

import typer
from rich.console import Console

from artemis_web.codegen.generator import TestCodeGenerator, write_test_file
from artemis_web.config.settings import settings
from artemis_web.constants import TaskStatus
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.llm.channels import create_llm_client
from artemis_web.llm.client import LLMClient
from artemis_web.llm.prompts import format_elements
from artemis_web.mcp.tools.diagnose import run_diagnosis
from artemis_web.reporting import write_reports
from artemis_web.runtime.task_registry import TaskRegistry
from artemis_web.runtime.script_runner import (
    ScriptRunner,
    load_replay_steps,
)
from artemis_web.trace.replay import TraceReplay
from artemis_web.trace.store import TraceStore
from artemis_web.utils.logger import get_logger, setup_logger

app = typer.Typer(
    help="ARTEMIS Web 自动化命令行",
    no_args_is_help=True,
)
console = Console()
logger = get_logger(__name__)

_TERMINAL_STATUSES = {
    TaskStatus.SUCCESS.value,
    TaskStatus.FAILED.value,
    TaskStatus.STOPPED.value,
}
_OUTPUT_LIMIT = 4000


def resolve_cli_headless(headed: bool) -> bool | None:
    """``--headed`` 为 True 时强制有头；否则交给配置决定。"""
    return False if headed else None


def status_to_exit_code(status: str) -> int:
    """成功返回 0，其余返回 1。"""
    return 0 if status == TaskStatus.SUCCESS.value else 1


def _prepare_logging() -> None:
    setup_logger(
        log_dir=settings.ARTEMIS_WEB_LOG_DIR,
        level=settings.ARTEMIS_WEB_LOG_LEVEL,
    )


def _store() -> TraceStore:
    return TraceStore(settings.ARTEMIS_WEB_TRACES_DIR)


def _create_llm() -> LLMClient:
    """按当前 LLM 渠道为本次 CLI 任务创建客户端。"""
    return create_llm_client()


@app.command()
def run(
    goal: str = typer.Argument(..., help="自然语言任务目标（包含目标 URL）"),
    headed: bool = typer.Option(False, "--headed", help="使用有头浏览器"),
    max_steps: int | None = typer.Option(
        None,
        "--max-steps",
        help="最大步数；0 或省略表示不限制",
    ),
    takeover: bool = typer.Option(
        False,
        "--takeover",
        help="允许人工接管（强制有头）",
    ),
    storage_state: Path | None = typer.Option(
        None,
        "--storage-state",
        help="启动时加载登录态 storage_state JSON 文件",
    ),
    save_storage_state: Path | None = typer.Option(
        None,
        "--save-storage-state",
        help="任务结束后保存登录态到指定 JSON 文件",
    ),
) -> None:
    """执行一个 Web 自动化任务。"""
    _prepare_logging()
    asyncio.run(
        _run_task(
            goal=goal,
            headed=headed,
            max_steps=max_steps,
            takeover=takeover,
            storage_state=storage_state,
            save_storage_state=save_storage_state,
        )
    )


async def _run_task(
    *,
    goal: str,
    headed: bool,
    max_steps: int | None,
    takeover: bool,
    storage_state: Path | None = None,
    save_storage_state: Path | None = None,
) -> None:
    registry = TaskRegistry(store=_store())
    task_id = await registry.start(
        goal=goal,
        human_takeover=takeover,
        llm=_create_llm(),
        headless=resolve_cli_headless(headed),
        max_steps=max_steps,
        storage_state=storage_state,
        save_storage_state=save_storage_state,
    )
    console.print(f"任务已启动：{task_id}")

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    def _request_stop(signame: str) -> None:
        if not stop_event.is_set():
            console.print(
                f"[yellow]收到 {signame}，正在保存状态、步骤与报告...[/yellow]"
            )
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(
                sig,
                _request_stop,
                sig.name,
            )
        except (NotImplementedError, RuntimeError):
            pass

    while True:
        if stop_event.is_set():
            await registry.stop(task_id)
            stop_event.clear()
        status = registry.get(task_id)
        state = status.get("status")
        if state == TaskStatus.WAITING_FOR_HUMAN.value:
            console.print(
                f"[yellow]需要人工接管：{status.get('message', '')}[/yellow]"
            )
            await asyncio.to_thread(input, "处理完成后按回车继续...")
            registry.resume(task_id)
        if state in _TERMINAL_STATUSES:
            break
        await asyncio.sleep(1)

    # 终态只会在驱动关闭、录屏封装与清单写入完成后写入；这里再等待
    # TaskRegistry 任务真正结束，确保报告生成等收尾工作全部完成。
    await registry.wait(task_id)
    status = registry.get(task_id)
    console.print_json(data=status)
    task_dir = registry.store.task_dir(task_id)
    console.print(f"trace 目录：{task_dir}")
    try:
        markdown_path, html_path = _ensure_reports(task_dir)
        console.print(f"报告：{markdown_path} / {html_path}")
    except Exception as error:  # noqa: BLE001
        console.print(f"[red]生成报告失败：{error}[/red]")
    exit_code = status_to_exit_code(str(status.get("status", "")))
    if settings.ARTEMIS_WEB_CLI_FORCE_EXIT:
        # 任务终态、驱动关闭与报告均已完成，才允许强制退出，避免 Playwright
        # 关闭协程在个别页面上不响应取消而拖住 CLI / 批处理进程。
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(exit_code)
    raise typer.Exit(code=exit_code)


def _ensure_reports(task_dir: Path) -> tuple[Path, Path]:
    """确保报告文件存在并返回 Markdown/HTML 路径。

    最终报告由 ``TaskRegistry`` 在终态写入后统一生成；CLI 仅在任务结束时
    检查报告是否齐全，缺失时才兜底补写，避免与 TaskRegistry 并发写同一文件。
    """
    markdown_path = task_dir / "report.md"
    html_path = task_dir / "report.html"
    json_path = task_dir / "report.json"
    if (
        markdown_path.exists()
        and html_path.exists()
        and json_path.exists()
    ):
        return markdown_path, html_path
    return write_reports(task_dir)


@app.command()
def mcp() -> None:
    """以 stdio 启动 MCP 服务。"""
    _prepare_logging()
    from artemis_web.mcp.server import run as run_server

    run_server()


@app.command()
def status(task_id: str = typer.Argument(..., help="任务 ID")) -> None:
    """查看任务状态。"""
    _prepare_logging()
    status_data = _store().read_status(task_id)
    if not status_data:
        console.print(f"[red]任务不存在：{task_id}[/red]")
        raise typer.Exit(code=1)
    console.print_json(data=status_data)


@app.command()
def resume(task_id: str = typer.Argument(..., help="任务 ID")) -> None:
    """恢复等待人工的任务。"""
    _prepare_logging()
    resumed = TaskRegistry(store=_store()).resume(task_id)
    console.print(f"恢复结果：{resumed}")


@app.command()
def stop(task_id: str = typer.Argument(..., help="任务 ID")) -> None:
    """中止任务（仅限当前进程内运行的任务）。"""
    _prepare_logging()

    async def _stop() -> bool:
        return await TaskRegistry(store=_store()).stop(task_id)

    stopped = asyncio.run(_stop())
    if stopped:
        console.print("任务已中止")
    else:
        console.print(
            "[yellow]任务不在当前进程运行，请通过 MCP 工具 web_stop_task 中止[/yellow]"
        )


@app.command()
def inspect(
    task_id: str = typer.Argument(..., help="任务 ID"),
    step: int | None = typer.Option(None, "--step", help="步骤序号"),
) -> None:
    """查看任务 trace。"""
    _prepare_logging()
    store = _store()
    replay = TraceReplay(store)
    if step is None:
        console.print_json(
            data={
                "status": store.read_status(task_id),
                "steps": replay.list_steps(task_id),
            }
        )
        return
    try:
        console.print_json(data=replay.get_step(task_id, step))
    except KeyError as error:
        console.print(f"[red]{error}[/red]")


@app.command()
def report(
    task_id: str = typer.Argument(..., help="任务 ID"),
    open_browser: bool = typer.Option(
        False,
        "--open",
        help="用系统浏览器打开 HTML 报告",
    ),
    report_format: str = typer.Option(
        "paths",
        "--format",
        help="输出格式：paths / md / json",
    ),
) -> None:
    """生成并查看执行报告。"""
    _prepare_logging()
    task_dir = _store().task_dir(task_id)
    if not task_dir.exists():
        console.print(f"[red]任务不存在：{task_id}[/red]")
        raise typer.Exit(code=1)
    markdown_path, html_path = write_reports(task_dir)
    if report_format == "md":
        console.print(
            (task_dir / "report.md").read_text(encoding="utf-8")
        )
        return
    if report_format == "json":
        console.print(
            (task_dir / "report.json").read_text(encoding="utf-8")
        )
        return
    console.print(f"Markdown：{markdown_path}")
    console.print(f"HTML：{html_path}")
    console.print(f"JSON：{task_dir / 'report.json'}")
    console.print(f"ARTEMIS 报告：{task_dir / 'notes' / 'output.md'}")
    if open_browser:
        subprocess.run(["open", str(html_path)], check=False)


@app.command()
def generate(
    task_id: str = typer.Argument(..., help="任务 ID"),
    output: str = typer.Option(..., "--output", help="测试文件输出路径"),
    test_name: str | None = typer.Option(None, "--test-name", help="测试函数名"),
    verify: bool = typer.Option(False, "--verify", help="用 pytest 验证生成的代码"),
) -> None:
    """根据任务 trace 生成 pytest 测试代码。"""
    _prepare_logging()
    task_dir = _store().task_dir(task_id)
    try:
        code = TestCodeGenerator(
            trace_dir=task_dir,
            test_name=test_name,
        ).generate()
        output_path = write_test_file(code, Path(output))
    except FileExistsError as error:
        console.print(f"[red]{error}[/red]")
        raise typer.Exit(code=1) from error
    console.print(f"已生成：{output_path}")

    if verify:
        result = subprocess.run(
            [sys.executable, "-m", "pytest", str(output_path), "-q"],
            capture_output=True,
            text=True,
            check=False,
        )
        console.print(result.stdout[-_OUTPUT_LIMIT:])
        if result.returncode != 0:
            console.print(result.stderr[-_OUTPUT_LIMIT:])
            raise typer.Exit(code=result.returncode)


@app.command()
def replay(
    task_id: str = typer.Argument(..., help="要回放的任务 ID"),
    headed: bool = typer.Option(
        False,
        "--headed",
        help="使用有头浏览器",
    ),
) -> None:
    """不调用模型，按已有 trace 回放固定脚本。"""
    _prepare_logging()
    task_dir = _store().task_dir(task_id)
    steps = load_replay_steps(task_dir)
    if not steps:
        console.print(f"[red]任务没有可回放的步骤：{task_id}[/red]")
        raise typer.Exit(code=1)

    async def _run() -> None:
        driver = PlaywrightDriver(
            engine=settings.BROWSER_ENGINE,
            headless=(
                False if headed else settings.BROWSER_HEADLESS
            ),
            timeout_ms=settings.BROWSER_TIMEOUT_MS,
            action_timeout_ms=settings.ARTEMIS_WEB_ACTION_TIMEOUT_MS,
            viewport_width=settings.BROWSER_VIEWPORT_WIDTH,
            viewport_height=settings.BROWSER_VIEWPORT_HEIGHT,
            storage_state=settings.ARTEMIS_WEB_STORAGE_STATE,
            save_storage_state=settings.ARTEMIS_WEB_SAVE_STORAGE_STATE,
        )
        await driver.launch()
        try:
            result = await ScriptRunner(
                driver=driver,
                steps=steps,
                task_id=f"{task_id}-replay",
                trace_dir=task_dir / "replay",
            ).run()
        finally:
            await driver.close()
        console.print_json(data=result.to_dict())
        raise typer.Exit(
            code=(
                0
                if result.status == TaskStatus.SUCCESS.value
                else 1
            )
        )

    asyncio.run(_run())


@app.command()
def extract(
    url: str = typer.Argument(..., help="目标 URL"),
) -> None:
    """提取页面元素并打印结果。"""
    _prepare_logging()

    async def _extract() -> None:
        driver = PlaywrightDriver(
            engine=settings.BROWSER_ENGINE,
            headless=True,
            timeout_ms=settings.BROWSER_TIMEOUT_MS,
            action_timeout_ms=settings.ARTEMIS_WEB_ACTION_TIMEOUT_MS,
            viewport_width=settings.BROWSER_VIEWPORT_WIDTH,
            viewport_height=settings.BROWSER_VIEWPORT_HEIGHT,
            storage_state=settings.ARTEMIS_WEB_STORAGE_STATE,
            save_storage_state=settings.ARTEMIS_WEB_SAVE_STORAGE_STATE,
        )
        await driver.launch()
        try:
            await driver.navigate(url)
            snapshot = await driver.snapshot()
            console.print(f"提取模式：{snapshot.extraction_mode}")
            console.print(f"元素数：{len(snapshot.elements)}")
            console.print(format_elements(snapshot.elements))
        finally:
            await driver.close()

    asyncio.run(_extract())


@app.command()
def diagnose() -> None:
    """检查运行环境。"""
    _prepare_logging()
    console.print_json(data=asyncio.run(run_diagnosis()))


@app.command("install-browser")
def install_browser() -> None:
    """安装 Playwright Chromium。"""
    subprocess.run(
        [
            sys.executable,
            "-m",
            "playwright",
            "install",
            settings.BROWSER_ENGINE,
        ],
        check=False,
    )


if __name__ == "__main__":
    app()
