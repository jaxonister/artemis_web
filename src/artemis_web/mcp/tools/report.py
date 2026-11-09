"""MCP 报告工具。"""

import json

from artemis_web.mcp.instance import mcp
from artemis_web.mcp.tools.task import error_json, get_registry
from artemis_web.reporting import build_report_model, write_reports


@mcp.tool()
async def web_get_report(task_id: str, format: str = "summary") -> str:
    """获取任务报告。

    Args:
        task_id: 任务 ID。
        format: ``summary`` 返回摘要与路径；``markdown`` 返回 Markdown 正文；
            ``json`` 返回结构化报告。
    """
    try:
        status = get_registry().get(task_id)
        if not status:
            return error_json("task_not_found", f"任务不存在：{task_id}")
        task_dir = get_registry().store.task_dir(task_id)
        write_reports(task_dir)
        if format == "markdown":
            return (task_dir / "report.md").read_text(encoding="utf-8")
        report = build_report_model(task_dir)
        if format == "json":
            return report.model_dump_json(indent=2)
        return json.dumps(
            {
                "task_id": task_id,
                "status": report.status_label,
                "duration_ms": report.duration_ms,
                "steps": report.steps_count,
                "total_tokens": report.total_tokens,
                "test_summary": report.test_summary.model_dump(),
                "report_md": str(task_dir / "report.md"),
                "report_html": str(task_dir / "report.html"),
                "report_json": str(task_dir / "report.json"),
                "output_md": str(task_dir / "notes" / "output.md"),
            },
            ensure_ascii=False,
        )
    except Exception as error:  # noqa: BLE001
        return error_json("get_report_failed", str(error))
