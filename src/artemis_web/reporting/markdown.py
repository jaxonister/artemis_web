"""Markdown 执行报告。"""

from datetime import datetime

from artemis_web.reporting.builder import build_report_model_from_data
from artemis_web.reporting.report_model import ReportModel


def _format_time(timestamp: float) -> str:
    if not timestamp:
        return "—"
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")


def _format_duration(milliseconds: int) -> str:
    if milliseconds < 1000:
        return f"{milliseconds} ms"
    return f"{milliseconds / 1000:.2f} s"


def _environment_lines(report: ReportModel) -> list[str]:
    environment = report.environment
    return [
        f"- 模型：{environment.get('model') or '—'}",
        f"- 浏览器：{environment.get('browser_engine') or '—'}"
        f"（{'无头' if environment.get('headless') else '有头'}）",
        f"- 起始 URL：{environment.get('start_url') or '—'}",
        f"- 提取模式：{environment.get('extraction_mode') or '—'}",
        f"- 自定义 JS 哈希：{environment.get('custom_js_sha256') or '—'}",
        f"- 提取/丢弃元素：{environment.get('extracted_count', 0)}"
        f" / {environment.get('dropped_count', 0)}",
        f"- settle 超时：{environment.get('settle_timeout')}",
    ]


def _artifact_lines(report: ReportModel) -> list[str]:
    if not report.artifacts:
        return ["- 无"]
    return [
        f"- {name}: `{path}`"
        for name, path in report.artifacts.items()
    ]


def _failure_scene_lines(report: ReportModel) -> list[str]:
    """生成失败现场区块，便于在报告中直接查看现场证据。"""
    scene = report.failure_scene
    if not scene:
        return []
    lines = ["", "## 失败现场", ""]
    url = str(scene.get("url") or "")
    title = str(scene.get("title") or "")
    lines.append(f"- 当前 URL：{url or '—'}")
    if title:
        lines.append(f"- 页面标题：{title}")
    screenshot = str(scene.get("screenshot") or "")
    if screenshot:
        lines.append(f"- 失败截图：[{screenshot}]({screenshot})")
    dom_html = str(scene.get("dom_html") or "")
    if dom_html:
        lines.append(f"- 失败 DOM：[{dom_html}]({dom_html})")
    metadata = str(scene.get("metadata") or "")
    if metadata:
        lines.append(f"- 元数据：`{metadata}`")
    errors = scene.get("errors") or []
    if isinstance(errors, list) and errors:
        lines.append(
            "- 采集提示：" + "；".join(str(item) for item in errors)
        )
    return lines


def render_output_markdown(*, report: ReportModel) -> str:
    """生成与 ARTEMIS Outputter 对齐的 Markdown 报告。"""
    lines: list[str] = [
        "# 任务报告",
        "",
        "## Status",
        "",
        f"**{report.status_label}**",
        "",
        "## Evidence",
        "",
        "| 步骤 | 动作 | 目标 | 结果 | URL | 耗时 |",
        "|---|---|---|---|---|---|",
    ]
    for step in report.steps:
        lines.append(
            f"| {step.index} | {step.action_name} | "
            f"{step.target_summary} | {step.status} "
            f"{step.message} | {step.after_url} | "
            f"{_format_duration(step.duration_ms)} |"
        )
    if not report.steps:
        lines.append("| — | 未执行任何步骤 | — | — | — | — |")

    lines.extend(
        [
            "",
            "## 页面提示",
            "",
            "| 步骤 | 级别 | 提示 |",
            "|---|---|---|",
        ]
    )
    if report.alerts:
        for alert in report.alerts:
            lines.append(
                f"| {alert.get('step', '—')} | "
                f"{alert.get('level', '')} | "
                f"{alert.get('text', '')} |"
            )
    else:
        lines.append("| — | — | 未检测到页面提示 |")

    lines.extend(
        [
            "",
            "## Explanation",
            "",
            report.summary or "（无结论摘要）",
        ]
    )
    if report.error:
        lines.append(f"\n失败原因：{report.error}")
    lines.extend(_failure_scene_lines(report))

    lines.extend(
        [
            "",
            "## Verification Ledger",
            "",
            "| 步骤 | 检查项 | 期望 | 实际 | 状态 |",
            "|---|---|---|---|---|",
        ]
    )
    if report.assertions:
        for assertion in report.assertions:
            lines.append(
                f"| {assertion.step} | {assertion.kind} | "
                f"{assertion.expected} | {assertion.actual} | "
                f"{assertion.status} |"
            )
    else:
        lines.append("| — | 未执行断言 | — | — | unchecked |")

    summary = report.test_summary
    lines.extend(
        [
            "",
            "## Test Summary",
            "",
            f"- passed: {summary.passed}",
            f"- failed: {summary.failed}",
            f"- inconclusive: {summary.inconclusive}",
            f"- unchecked: {summary.unchecked}",
            "",
            "## Environment",
            "",
            *_environment_lines(report),
            "",
            "## Artifacts",
            "",
            *_artifact_lines(report),
            "",
            f"_生成时间：{report.generated_at}_",
            "",
        ]
    )
    return "\n".join(lines)


def render_report_markdown(*, report: ReportModel) -> str:
    """生成增强版 Markdown 报告。"""
    lines: list[str] = [
        "# 任务报告",
        "",
        "## 概览",
        "",
        "| 项目 | 值 |",
        "|---|---|",
        f"| 任务 ID | {report.task_id} |",
        f"| 状态 | {report.status_label} |",
        f"| 目标 | {report.goal} |",
        f"| 开始 | {_format_time(report.started_at)} |",
        f"| 结束 | {_format_time(report.finished_at)} |",
        f"| 耗时 | {_format_duration(report.duration_ms)} |",
        f"| 步骤数 | {report.steps_count} |",
        f"| 模型 | {report.model} |",
        f"| token | {report.prompt_tokens} + "
        f"{report.completion_tokens} = {report.total_tokens} |",
        "",
        "## 结论",
        "",
        report.summary or "（无结论摘要）",
    ]
    if report.error:
        lines.append(f"\n失败原因：{report.error}")
    lines.extend(_failure_scene_lines(report))

    lines.extend(
        [
            "",
            "## 页面提示",
            "",
            "| 步骤 | 级别 | 提示 |",
            "|---|---|---|",
        ]
    )
    if report.alerts:
        for alert in report.alerts:
            lines.append(
                f"| {alert.get('step', '—')} | "
                f"{alert.get('level', '')} | "
                f"{alert.get('text', '')} |"
            )
    else:
        lines.append("| — | — | 未检测到页面提示 |")

    lines.extend(
        [
            "",
            "## 执行步骤",
            "",
            "| 序号 | 动作 | 目标 | 策略 | 结果 | 耗时 | 截图 |",
            "|---|---|---|---|---|---|---|",
        ]
    )
    for step in report.steps:
        screenshot = (
            f"[查看]({step.screenshot})"
            if step.screenshot
            else "—"
        )
        lines.append(
            f"| {step.index} | {step.action_name} | "
            f"{step.target_summary} | {step.strategy or '—'} | "
            f"{step.status} {step.message} | "
            f"{_format_duration(step.duration_ms)} | {screenshot} |"
        )
    if not report.steps:
        lines.append("| — | 未执行任何步骤 | — | — | — | — | — |")

    lines.extend(
        [
            "",
            "## 断言汇总",
            "",
            "| 步骤 | 检查项 | 期望 | 实际 | 状态 |",
            "|---|---|---|---|---|",
        ]
    )
    if report.assertions:
        for assertion in report.assertions:
            lines.append(
                f"| {assertion.step} | {assertion.kind} | "
                f"{assertion.expected} | {assertion.actual} | "
                f"{assertion.status} |"
            )
    else:
        lines.append("| — | 未执行断言 | — | — | unchecked |")

    summary = report.test_summary
    lines.extend(
        [
            "",
            f"断言统计：passed={summary.passed}，"
            f"failed={summary.failed}，"
            f"inconclusive={summary.inconclusive}，"
            f"unchecked={summary.unchecked}",
            "",
            "## 环境",
            "",
            *_environment_lines(report),
            "",
            "## 产物",
            "",
            *_artifact_lines(report),
            "",
            f"_生成时间：{report.generated_at}_",
            "",
        ]
    )
    return "\n".join(lines)


def render_output_markdown_from_data(
    *,
    status: dict,
    steps: list[dict],
) -> str:
    """兼容入口：直接从状态与步骤生成 ARTEMIS 式报告。"""
    report = build_report_model_from_data(status=status, steps=steps)
    return render_output_markdown(report=report)


def render_markdown(*, status: dict, steps: list[dict]) -> str:
    """兼容入口：直接从状态与步骤生成增强版 Markdown。"""
    report = build_report_model_from_data(status=status, steps=steps)
    return render_report_markdown(report=report)
