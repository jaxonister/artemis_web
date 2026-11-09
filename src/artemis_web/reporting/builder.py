"""从 status.json 与 trace.json 构建报告模型。"""

import json
from datetime import datetime
from pathlib import Path

from artemis_web.reporting.report_model import (
    AssertionItem,
    ReportModel,
    StepViewModel,
    TestSummary,
)

_STATUS_LABELS = {
    "success": "SUCCESS",
    "failed": "FAILED",
    "stopped": "PARTIAL",
    "waiting_for_human": "PARTIAL",
    "running": "PARTIAL",
    "pending": "PARTIAL",
}


def _target_summary(target: dict | None) -> str:
    if not target:
        return "—"
    parts: list[str] = []
    if target.get("role"):
        parts.append(str(target["role"]))
    if target.get("name"):
        parts.append(f'"{target["name"]}"')
    if target.get("ref"):
        parts.append(f"[{target['ref']}]")
    return " ".join(parts) or "—"


def build_report_model_from_data(
    *,
    status: dict,
    steps: list[dict],
    task_dir: Path | None = None,
) -> ReportModel:
    """根据状态与步骤数据构建报告模型。

    :param status: status.json 内容。
    :param steps: trace.json 内容。
    :param task_dir: 可选任务目录，用于检查产物文件。
    :return: 报告模型。
    """
    step_views: list[StepViewModel] = []
    assertions: list[AssertionItem] = []
    alert_items: list[dict] = []
    seen_alerts: set[str] = set()
    passed = 0
    failed = 0
    inconclusive = 0
    unchecked = 0

    max_duration = max(
        (int(step.get("duration_ms", 0) or 0) for step in steps),
        default=0,
    )
    for step in steps:
        index = int(step.get("index", 0) or 0)
        action = step.get("action", {})
        result = step.get("result", {})
        assertion = step.get("assertion")
        step_alerts = step.get("alerts", []) or []
        for alert in step_alerts:
            text = str(alert.get("text", ""))
            if text and text not in seen_alerts:
                seen_alerts.add(text)
                alert_items.append({"step": index, **alert})
        duration_ms = int(step.get("duration_ms", 0) or 0)
        bar_percent = (
            int(duration_ms / max_duration * 100)
            if max_duration > 0
            else 0
        )
        screenshot = f"screenshots/{index:04d}.png"
        if task_dir is not None and not (
            Path(task_dir) / screenshot
        ).exists():
            screenshot = ""
        step_views.append(
            StepViewModel(
                index=index,
                action_name=str(action.get("action") or ""),
                reason=str(action.get("reason") or ""),
                target_summary=_target_summary(step.get("target")),
                strategy=str(step.get("strategy") or ""),
                status=str(result.get("status") or ""),
                message=str(result.get("message") or ""),
                before_url=str(step.get("before_url") or ""),
                after_url=str(step.get("after_url") or ""),
                duration_ms=duration_ms,
                duration_bar_percent=bar_percent,
                screenshot=screenshot,
                assertion=assertion,
                alerts=step_alerts,
                perception=step.get("perception", {}) or {},
                action_json=json.dumps(action, ensure_ascii=False),
            )
        )
        if str(action.get("action", "")) == "assert":
            if assertion is None:
                inconclusive += 1
            else:
                status_value = str(assertion.get("status", ""))
                if status_value == "passed":
                    passed += 1
                elif status_value == "failed":
                    failed += 1
                else:
                    inconclusive += 1
                assertions.append(
                    AssertionItem(
                        step=index,
                        kind=str(assertion.get("kind", "")),
                        expected=str(assertion.get("expected", "")),
                        actual=str(assertion.get("actual", "")),
                        status=status_value or "unchecked",
                    )
                )

    last_perception: dict = {}
    for step in reversed(steps):
        perception = step.get("perception") or {}
        if perception:
            last_perception = perception
            break

    first_navigate = ""
    for step in steps:
        action = step.get("action", {})
        if (
            action.get("action") == "navigate"
            and action.get("url")
        ):
            first_navigate = str(action["url"])
            break

    environment = {
        "model": status.get("model") or "",
        "browser_engine": status.get("browser_engine") or "",
        "headless": bool(status.get("headless", False)),
        "start_url": first_navigate,
        "extraction_mode": last_perception.get("extraction_mode", ""),
        "custom_js_sha256": last_perception.get(
            "custom_js_sha256",
            "",
        ),
        "extracted_count": last_perception.get("extracted_count", 0),
        "dropped_count": last_perception.get("dropped_count", 0),
        "settle_timeout": last_perception.get("settle_timeout", False),
        "interactive_count": last_perception.get("interactive_count", 0),
        "text_count": last_perception.get("text_count", 0),
        "truncated_by_cap": last_perception.get(
            "truncated_by_cap",
            False,
        ),
        "cap_interactive": last_perception.get("cap_interactive", 0),
        "cap_text": last_perception.get("cap_text", 0),
        "vision_used": last_perception.get("vision_used", False),
    }

    artifacts = build_artifacts(task_dir) if task_dir is not None else {}

    return ReportModel(
        task_id=str(status.get("task_id") or ""),
        status_label=_STATUS_LABELS.get(
            str(status.get("status") or ""),
            "FAILED",
        ),
        goal=str(status.get("goal") or ""),
        start_url=first_navigate,
        started_at=float(status.get("started_at", 0.0) or 0.0),
        finished_at=float(status.get("finished_at", 0.0) or 0.0),
        duration_ms=int(status.get("duration_ms", 0) or 0),
        model=str(status.get("model") or ""),
        browser_engine=str(status.get("browser_engine") or ""),
        headless=bool(status.get("headless", False)),
        steps_count=int(status.get("steps", len(steps)) or 0),
        prompt_tokens=int(status.get("prompt_tokens", 0) or 0),
        completion_tokens=int(
            status.get("completion_tokens", 0) or 0
        ),
        total_tokens=int(status.get("total_tokens", 0) or 0),
        summary=str(status.get("summary") or ""),
        error=str(status.get("error") or ""),
        steps=step_views,
        assertions=assertions,
        alerts=alert_items,
        test_summary=TestSummary(
            passed=passed,
            failed=failed,
            inconclusive=inconclusive,
            unchecked=unchecked,
        ),
        environment=environment,
        artifacts=artifacts,
        generated_at=datetime.now().isoformat(timespec="seconds"),
    )


def build_artifacts(task_dir: Path) -> dict:
    """检查任务目录下实际存在的产物。"""
    task_dir = Path(task_dir)
    artifacts: dict[str, str] = {}
    trace_zip = task_dir / "playwright" / "trace.zip"
    if trace_zip.exists():
        artifacts["playwright_trace"] = str(
            trace_zip.relative_to(task_dir)
        )
    video_dir = task_dir / "playwright" / "video"
    if video_dir.exists():
        videos = sorted(video_dir.glob("*"))
        if videos:
            artifacts["video"] = str(
                videos[0].relative_to(task_dir)
            )
    screenshots = task_dir / "screenshots"
    if screenshots.exists():
        artifacts["screenshots"] = "screenshots/"
    dom_dir = task_dir / "dom"
    if dom_dir.exists():
        artifacts["dom"] = "dom/"
    for name in ("report.json", "report.md", "report.html"):
        if (task_dir / name).exists():
            artifacts[name] = name
    output_note = task_dir / "notes" / "output.md"
    if output_note.exists():
        artifacts["output_note"] = "notes/output.md"
    return artifacts


def build_report_model(task_dir: Path) -> ReportModel:
    """读取任务目录并构建报告模型。"""
    task_dir = Path(task_dir)
    status_path = task_dir / "status.json"
    trace_path = task_dir / "trace.json"
    status = (
        json.loads(status_path.read_text(encoding="utf-8"))
        if status_path.exists()
        else {}
    )
    steps = (
        json.loads(trace_path.read_text(encoding="utf-8"))
        if trace_path.exists()
        else []
    )
    return build_report_model_from_data(
        status=status,
        steps=steps,
        task_dir=task_dir,
    )
