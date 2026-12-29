"""MCP 固定脚本回放工具。"""

import json

from artemis_web.config.settings import settings
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.mcp.instance import mcp
from artemis_web.mcp.tools.task import error_json
from artemis_web.runtime.script_runner import (
    ScriptRunner,
    load_replay_steps,
)
from artemis_web.trace.store import TraceStore


@mcp.tool()
async def web_replay_task(
    task_id: str,
    headless: bool | None = None,
) -> str:
    """不调用模型，按已有任务 trace 回放固定脚本。

    Args:
        task_id: 要回放的任务 ID。
        headless: 是否无头；省略则使用配置默认值。
    """
    store = TraceStore(settings.ARTEMIS_WEB_TRACES_DIR)
    task_dir = store.task_dir(task_id)
    steps = load_replay_steps(task_dir)
    if not steps:
        return error_json(
            "replay_empty",
            f"任务没有可回放的步骤：{task_id}",
        )
    driver = PlaywrightDriver(
        engine=settings.BROWSER_ENGINE,
        headless=(
            settings.BROWSER_HEADLESS
            if headless is None
            else headless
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
    return json.dumps(result.to_dict(), ensure_ascii=False)
