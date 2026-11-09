"""执行报告生成包。"""

from pathlib import Path

from artemis_web.reporting.builder import build_report_model
from artemis_web.reporting.html import render_html, render_html_report
from artemis_web.reporting.markdown import (
    render_markdown,
    render_output_markdown,
    render_report_markdown,
)
from artemis_web.reporting.report_model import ReportModel

__all__ = [
    "ReportModel",
    "build_report_model",
    "render_html",
    "render_html_report",
    "render_markdown",
    "render_output_markdown",
    "render_report_markdown",
    "write_reports",
]


def write_reports(task_dir: Path) -> tuple[Path, Path]:
    """生成 ARTEMIS 式报告与增强版报告。

    :param task_dir: 任务目录。
    :return: (Markdown 路径, HTML 路径)。
    """
    task_dir = Path(task_dir)
    report = build_report_model(task_dir)
    notes_dir = task_dir / "notes"
    notes_dir.mkdir(parents=True, exist_ok=True)

    report.artifacts.setdefault("output_note", "notes/output.md")
    report.artifacts.setdefault("report_md", "report.md")
    report.artifacts.setdefault("report_html", "report.html")
    report.artifacts.setdefault("report_json", "report.json")

    output_path = notes_dir / "output.md"
    output_path.write_text(
        render_output_markdown(report=report),
        encoding="utf-8",
    )

    markdown_path = task_dir / "report.md"
    markdown_path.write_text(
        render_report_markdown(report=report),
        encoding="utf-8",
    )

    html_path = task_dir / "report.html"
    html_path.write_text(
        render_html_report(report=report),
        encoding="utf-8",
    )

    json_path = task_dir / "report.json"
    json_path.write_text(
        report.model_dump_json(indent=2),
        encoding="utf-8",
    )
    return markdown_path, html_path
