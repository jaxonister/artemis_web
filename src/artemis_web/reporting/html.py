"""HTML 执行报告。"""

from datetime import datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from artemis_web.reporting.builder import build_report_model_from_data
from artemis_web.reporting.report_model import ReportModel

_TEMPLATE_DIR = Path(__file__).parent / "templates"


def _format_duration(milliseconds: int) -> str:
    if milliseconds < 1000:
        return f"{milliseconds} ms"
    return f"{milliseconds / 1000:.2f} s"


def _format_time(timestamp: float) -> str:
    if not timestamp:
        return "—"
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")


def render_html_report(*, report: ReportModel) -> str:
    """用报告模型渲染 HTML。"""
    environment = Environment(
        loader=FileSystemLoader(str(_TEMPLATE_DIR)),
        autoescape=select_autoescape(["html"]),
    )
    environment.filters["duration"] = _format_duration
    environment.filters["datetime"] = _format_time
    template = environment.get_template("report.html.j2")
    return template.render(report=report)


def render_html(*, status: dict, steps: list[dict]) -> str:
    """兼容入口：直接从状态与步骤生成 HTML。"""
    report = build_report_model_from_data(status=status, steps=steps)
    return render_html_report(report=report)
