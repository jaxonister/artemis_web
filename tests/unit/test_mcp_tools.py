"""MCP 工具单元测试。"""

import json

import pytest

from artemis_web.mcp.tools import task as task_tools
from artemis_web.mcp.tools.task import web_list_tasks
from artemis_web.runtime.task_registry import TaskRegistry
from artemis_web.trace.store import TraceStore


@pytest.mark.asyncio
async def test_web_list_tasks_returns_json(tmp_path, monkeypatch) -> None:
    """空注册表应返回空任务列表。"""
    registry = TaskRegistry(store=TraceStore(tmp_path))
    monkeypatch.setattr(task_tools, "get_registry", lambda: registry)
    result = await web_list_tasks()
    assert json.loads(result)["tasks"] == []
