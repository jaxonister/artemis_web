"""MCP 任务工具。"""

import json

from artemis_web.config.settings import settings
from artemis_web.constants import TaskStatus
from artemis_web.llm.channels import create_llm_client
from artemis_web.llm.client import LLMClient
from artemis_web.mcp.instance import mcp
from artemis_web.runtime.task_registry import TaskRegistry
from artemis_web.trace.store import TraceStore

_registry: TaskRegistry | None = None


def get_registry() -> TaskRegistry:
    """返回全局任务注册表。"""
    global _registry
    if _registry is None:
        _registry = TaskRegistry(
            store=TraceStore(settings.ARTEMIS_WEB_TRACES_DIR)
        )
    return _registry


def set_registry(registry: TaskRegistry) -> None:
    """替换全局任务注册表，主要用于测试。"""
    global _registry
    _registry = registry


def error_json(code: str, message: str) -> str:
    """构造统一错误响应。"""
    return json.dumps({"error": message, "code": code}, ensure_ascii=False)


def _create_llm() -> LLMClient:
    """按当前 LLM 渠道为本次 ``web_run_task`` 调用创建客户端。"""
    return create_llm_client()


@mcp.tool()
async def web_run_task(
    goal: str,
    headless: bool | None = None,
    max_steps: int | None = None,
    human_takeover: bool = False,
    storage_state: str | None = None,
    save_storage_state: str | None = None,
) -> str:
    """启动一个 Web 自动化任务。

    Args:
        goal: 自然语言任务目标（包含要访问的 URL）。
        headless: 是否无头；省略则使用配置默认值。
        max_steps: 最大步数；0 或省略表示不限制，执行到任务完成或触发保护。
        human_takeover: 是否允许人工接管（会强制有头浏览器）。
        storage_state: 可选，启动时加载登录态 storage_state JSON 文件路径。
        save_storage_state: 可选，任务结束后保存登录态 JSON 文件路径。
    """
    try:
        task_id = await get_registry().start(
            goal=goal,
            human_takeover=human_takeover,
            llm=_create_llm(),
            headless=headless,
            max_steps=max_steps,
            storage_state=storage_state,
            save_storage_state=save_storage_state,
        )
        return json.dumps(
            {"task_id": task_id, "status": TaskStatus.PENDING.value},
            ensure_ascii=False,
        )
    except Exception as error:  # noqa: BLE001
        return error_json("run_task_failed", str(error))


@mcp.tool()
async def web_get_task_status(task_id: str) -> str:
    """查询任务状态与进度。"""
    try:
        status = get_registry().get(task_id)
        if not status:
            return error_json("task_not_found", f"任务不存在：{task_id}")
        return json.dumps(status, ensure_ascii=False)
    except Exception as error:  # noqa: BLE001
        return error_json("get_status_failed", str(error))


@mcp.tool()
async def web_resume_task(task_id: str) -> str:
    """人工处理完成后恢复任务。"""
    try:
        resumed = get_registry().resume(task_id)
        return json.dumps(
            {"task_id": task_id, "resumed": resumed},
            ensure_ascii=False,
        )
    except Exception as error:  # noqa: BLE001
        return error_json("resume_failed", str(error))


@mcp.tool()
async def web_stop_task(task_id: str) -> str:
    """中止任务。"""
    try:
        stopped = await get_registry().stop(task_id)
        return json.dumps(
            {"task_id": task_id, "stopped": stopped},
            ensure_ascii=False,
        )
    except Exception as error:  # noqa: BLE001
        return error_json("stop_failed", str(error))


@mcp.tool()
async def web_list_tasks() -> str:
    """列出所有任务。"""
    try:
        return json.dumps(
            {"tasks": get_registry().list_tasks()},
            ensure_ascii=False,
        )
    except Exception as error:  # noqa: BLE001
        return error_json("list_tasks_failed", str(error))
