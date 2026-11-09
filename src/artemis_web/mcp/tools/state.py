"""MCP 页面状态工具。"""

import base64
import json

from artemis_web.mcp.instance import mcp
from artemis_web.mcp.tools.task import error_json, get_registry


@mcp.tool()
async def web_get_page_state(
    task_id: str,
    view_type: str = "elements",
    apply_filter: bool = True,
) -> str:
    """查看运行中任务的当前页面状态。

    Args:
        task_id: 任务 ID。
        view_type: ``elements`` 返回元素列表，``screenshot`` 保存并返回截图路径。
        apply_filter: 是否应用自定义元素过滤器。
    """
    try:
        runner = get_registry().get_runner(task_id)
        if runner is None:
            return error_json(
                "task_not_running",
                f"任务未在运行，无法读取实时页面：{task_id}",
            )
        snapshot = await runner.driver.snapshot(
            screenshot=(view_type == "screenshot"),
            apply_filter=apply_filter,
        )
        if view_type == "screenshot":
            task_dir = get_registry().store.task_dir(task_id)
            screenshot_path = task_dir / "live_screenshot.png"
            screenshot_path.write_bytes(
                base64.b64decode(snapshot.screenshot_base64)
            )
            return json.dumps(
                {
                    "task_id": task_id,
                    "url": snapshot.url,
                    "title": snapshot.title,
                    "screenshot_path": str(screenshot_path),
                },
                ensure_ascii=False,
            )
        return json.dumps(
            {
                "task_id": task_id,
                "url": snapshot.url,
                "title": snapshot.title,
                "elements": [
                    element.model_dump() for element in snapshot.elements
                ],
                "extracted_count": snapshot.extracted_count,
                "dropped_count": snapshot.dropped_count,
            },
            ensure_ascii=False,
        )
    except Exception as error:  # noqa: BLE001
        return error_json("get_page_state_failed", str(error))
