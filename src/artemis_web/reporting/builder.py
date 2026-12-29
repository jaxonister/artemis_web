"""从 status.json 与 trace.json 构建报告模型。"""

import json
import re
from datetime import datetime
from pathlib import Path

from artemis_web.reporting.labels import action_label
from artemis_web.reporting.report_model import (
    AssertionItem,
    PerformanceSummary,
    ReportModel,
    SlowStepItem,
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

_TIMING_KEYS = (
    "snapshot_ms",
    "llm_ms",
    "screenshot_ms",
    "action_ms",
    "feedback_ms",
)


def _normalize_timings(timings: dict) -> dict:
    """拆分动作耗时与反馈等待，兼容旧 trace 的未重置计时。"""
    data = {
        key: int(timings.get(key, 0) or 0)
        for key in _TIMING_KEYS
    }
    action_ms = data.get("action_ms", 0)
    feedback_ms = data.get("feedback_ms", 0)
    if feedback_ms > action_ms:
        # 旧 trace 未按步骤重置反馈计时，反馈值不可信。
        feedback_ms = 0
    data["action_ms"] = max(action_ms - feedback_ms, 0)
    data["feedback_ms"] = feedback_ms
    return data


_MESSAGE_PREVIEW_CHARS = 300
_MESSAGE_PREVIEW_LINES = 3
_MESSAGE_LONG_LINES = 6
_FRAME_SRCDOC_PREVIEW_CHARS = 80
_SEARCH_TEXT_CHARS = 500
_HTML_TAG_PATTERN = re.compile(r"<[^>]+>")


def _message_is_long(message: str) -> bool:
    """判断步骤消息是否需要折叠。"""
    return (
        len(message) > _MESSAGE_PREVIEW_CHARS
        or len(message.splitlines()) > _MESSAGE_LONG_LINES
    )


def _message_preview(message: str) -> str:
    """生成步骤消息预览。"""
    lines = message.splitlines()
    preview = "\n".join(lines[:_MESSAGE_PREVIEW_LINES])
    if len(preview) > _MESSAGE_PREVIEW_CHARS:
        return preview[:_MESSAGE_PREVIEW_CHARS] + "…"
    if len(lines) > _MESSAGE_PREVIEW_LINES:
        return preview + "\n…"
    return preview


def _summarize_frame_message(message: str) -> str:
    """对 frame 读取结果中的 srcdoc 做摘要，保留其余元数据。

    仅处理 ``读取结果：`` 前缀且内容为 frame 元数据列表的消息；完整内容仍保留在
    原始 trace 与 report.json 中。
    """
    prefix = "读取结果："
    if not message.startswith(prefix):
        return message
    try:
        frames = json.loads(message[len(prefix):])
    except (TypeError, ValueError):
        return message
    if not isinstance(frames, list) or not frames:
        return message
    summarized: list[dict] = []
    is_changed = False
    for frame in frames:
        if (
            not isinstance(frame, dict)
            or "frame_index" not in frame
            or "depth" not in frame
        ):
            return message
        copied = dict(frame)
        srcdoc = copied.get("srcdoc")
        if (
            isinstance(srcdoc, str)
            and len(srcdoc) > _FRAME_SRCDOC_PREVIEW_CHARS
        ):
            copied["srcdoc"] = (
                f"{srcdoc[:_FRAME_SRCDOC_PREVIEW_CHARS]}…"
                f"（srcdoc 共 {len(srcdoc)} 字符，"
                "完整内容见 report.json / trace.json）"
            )
            is_changed = True
        summarized.append(copied)
    if not is_changed:
        return message
    return prefix + json.dumps(summarized, ensure_ascii=False)


def _search_text(
    *,
    index: int,
    action_name: str,
    target_summary: str,
    reason: str,
    message: str,
) -> str:
    """生成步骤搜索文本：去除 HTML 标签、压缩空白并限制长度。"""
    parts = (
        str(index),
        action_name,
        action_label(action_name),
        target_summary,
        reason,
        message,
    )
    text = " ".join(part for part in parts if part)
    text = _HTML_TAG_PATTERN.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip().lower()
    if len(text) > _SEARCH_TEXT_CHARS:
        return text[:_SEARCH_TEXT_CHARS] + "…"
    return text


def _derive_report_title(*, goal: str, task_id: str) -> str:
    """从任务目标首行推导报告名称。"""
    for line in goal.splitlines():
        text = line.strip()
        if not text:
            continue
        text = re.sub(r"^\d+\s*[.、)．]\s*", "", text)
        text = re.sub(r"^[-*]\s*", "", text).strip()
        if not text:
            continue
        url_match = re.search(r"https?://([^/\s，,]+)", text)
        if url_match:
            prefix = text[: url_match.start()].strip(" ：:，,。")
            if prefix and prefix not in {"访问网址", "打开", "访问"}:
                return prefix[:60]
            host = url_match.group(1)
            if host.startswith("www."):
                host = host[4:]
            return f"{host} 自动化任务"[:60]
        return text[:60]
    return f"任务 {task_id}" if task_id else "任务报告"


def _build_performance(
    step_views: list[StepViewModel],
) -> PerformanceSummary:
    """汇总各阶段耗时并挑选最慢步骤。"""
    totals = {key: 0 for key in _TIMING_KEYS}
    has_timings = False
    for view in step_views:
        if not view.timings_net:
            continue
        has_timings = True
        for key in _TIMING_KEYS:
            totals[key] += int(view.timings_net.get(key, 0) or 0)

    total_ms = sum(view.duration_ms for view in step_views)
    action_ms = totals["action_ms"]
    accounted = (
        totals["snapshot_ms"]
        + totals["llm_ms"]
        + totals["screenshot_ms"]
        + action_ms
        + totals["feedback_ms"]
    )
    other_ms = max(total_ms - accounted, 0) if has_timings else 0

    def percent(value: int) -> int:
        if not has_timings or total_ms <= 0:
            return 0
        return int(round(value / total_ms * 100))

    slowest_views = sorted(
        step_views,
        key=lambda view: view.duration_ms,
        reverse=True,
    )[:5]
    max_duration = slowest_views[0].duration_ms if slowest_views else 0
    slowest_steps = [
        SlowStepItem(
            index=view.index,
            action_name=view.action_name,
            target_summary=view.target_summary,
            duration_ms=view.duration_ms,
            bar_percent=(
                int(view.duration_ms / max_duration * 100)
                if max_duration > 0
                else 0
            ),
        )
        for view in slowest_views
    ]

    return PerformanceSummary(
        has_timings=has_timings,
        snapshot_ms=totals["snapshot_ms"],
        llm_ms=totals["llm_ms"],
        screenshot_ms=totals["screenshot_ms"],
        action_ms=action_ms,
        feedback_ms=totals["feedback_ms"],
        other_ms=other_ms,
        total_ms=total_ms,
        average_step_ms=(
            total_ms // len(step_views) if step_views else 0
        ),
        snapshot_percent=percent(totals["snapshot_ms"]),
        llm_percent=percent(totals["llm_ms"]),
        screenshot_percent=percent(totals["screenshot_ms"]),
        action_percent=percent(action_ms),
        feedback_percent=percent(totals["feedback_ms"]),
        other_percent=percent(other_ms),
        slowest_steps=slowest_steps,
    )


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
        raw_timings = step.get("timings") or {}
        timings = {
            key: int(raw_timings.get(key, 0) or 0)
            for key in _TIMING_KEYS
        } if raw_timings else {}
        timings_net = _normalize_timings(timings) if timings else {}
        sub_actions: list[dict] = []
        raw_sub_steps = action.get("steps")
        if isinstance(raw_sub_steps, list):
            action_targets = step.get("targets") or []
            for sub_index, sub_step in enumerate(raw_sub_steps, start=1):
                if not isinstance(sub_step, dict):
                    continue
                sub_target = (
                    action_targets[sub_index - 1]
                    if sub_index - 1 < len(action_targets)
                    else {}
                )
                sub_actions.append(
                    {
                        "index": sub_index,
                        "action": str(sub_step.get("action") or ""),
                        "target_summary": _target_summary(sub_target),
                        "text": str(sub_step.get("text") or ""),
                        "key": str(sub_step.get("key") or ""),
                        "value": str(sub_step.get("value") or ""),
                    }
                )
        message = str(result.get("message") or "")
        action_name = str(action.get("action") or "")
        reason = str(action.get("reason") or "")
        target_summary = _target_summary(step.get("target"))
        is_frame_read = (
            action_name == "read"
            and str(action.get("kind") or "") == "frame"
        )
        display_message = (
            _summarize_frame_message(message)
            if is_frame_read
            else message
        )
        is_finish_check = action_name == "finish_check"
        result_status = str(result.get("status") or "")
        check_missing = action.get("missing") or []
        if not isinstance(check_missing, list):
            check_missing = []
        step_views.append(
            StepViewModel(
                index=index,
                action_name=action_name,
                reason=reason,
                target_summary=target_summary,
                strategy=str(step.get("strategy") or ""),
                status=result_status,
                display_status=(
                    "intercepted" if is_finish_check else result_status
                ),
                is_finish_check=is_finish_check,
                check_reason=reason,
                check_missing=[
                    str(item) for item in check_missing if item
                ],
                message=message,
                display_message=display_message,
                message_preview=_message_preview(display_message),
                message_is_long=_message_is_long(display_message),
                search_text=_search_text(
                    index=index,
                    action_name=action_name,
                    target_summary=target_summary,
                    reason=reason,
                    message=display_message,
                ),
                before_url=str(step.get("before_url") or ""),
                after_url=str(step.get("after_url") or ""),
                duration_ms=duration_ms,
                duration_bar_percent=bar_percent,
                screenshot=screenshot,
                assertion=assertion,
                alerts=step_alerts,
                perception=step.get("perception", {}) or {},
                action_json=json.dumps(action, ensure_ascii=False),
                sub_actions=sub_actions,
                timings=timings,
                timings_net=timings_net,
                assertion_failed=bool(
                    assertion
                    and str(assertion.get("status", "")) == "failed"
                ),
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
        "extraction_warning": last_perception.get(
            "extraction_warning",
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
        "viewport": last_perception.get("viewport", {}),
    }

    artifacts = build_artifacts(task_dir) if task_dir is not None else {}
    raw_failure_scene = status.get("failure_scene")
    failure_scene = (
        dict(raw_failure_scene)
        if isinstance(raw_failure_scene, dict)
        else {}
    )

    return ReportModel(
        task_id=str(status.get("task_id") or ""),
        report_title=_derive_report_title(
            goal=str(status.get("goal") or ""),
            task_id=str(status.get("task_id") or ""),
        ),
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
        performance=_build_performance(step_views),
        environment=environment,
        artifacts=artifacts,
        failure_scene=failure_scene,
        generated_at=datetime.now().isoformat(timespec="seconds"),
    )


def _video_artifacts(*, task_dir: Path) -> dict[str, str]:
    """选择录屏产物，优先当前活动页面对应的视频。

    Playwright 为每个标签页单独录制视频。旧实现按文件名排序取第一个，
    多标签页任务会展示最早（通常是旧页面）的录屏。
    缺失或大小为 0 的录屏文件不会进入产物列表。
    """
    video_dir = task_dir / "playwright" / "video"
    manifest = task_dir / "playwright" / "videos.json"
    entries: list[dict] = []
    if manifest.exists():
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            entries = [
                entry
                for entry in data.get("videos", [])
                if isinstance(entry, dict)
            ]
        except Exception:  # noqa: BLE001
            entries = []

    def is_playable(path: Path) -> bool:
        try:
            return path.is_file() and path.stat().st_size > 0
        except OSError:
            return False

    def resolve(entry: dict) -> Path | None:
        raw_file = entry.get("file")
        if not isinstance(raw_file, str) or not raw_file.strip():
            return None
        raw = Path(raw_file)
        path = raw if raw.is_absolute() else task_dir / "playwright" / raw
        return path if is_playable(path) else None

    def display_path(path: Path) -> str:
        try:
            return str(path.resolve().relative_to(task_dir.resolve()))
        except ValueError:
            return str(path)

    artifacts: dict[str, str] = {}
    if entries:
        active = next(
            (entry for entry in entries if entry.get("is_active")),
            entries[-1],
        )
        ordered = [active] + [
            entry for entry in entries if entry is not active
        ]
        index = 0
        for entry in ordered:
            path = resolve(entry)
            if path is None:
                continue
            key = "video" if index == 0 else f"video_{index + 1}"
            artifacts[key] = display_path(path)
            index += 1
        return artifacts

    videos = sorted(
        (
            path
            for path in video_dir.glob("*")
            if is_playable(path)
        ),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    if videos:
        artifacts["video"] = display_path(videos[0])
    return artifacts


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
        artifacts.update(_video_artifacts(task_dir=task_dir))
    # 截图、DOM、报告文件本身不重复列在产物区；报告只保留 trace 与录屏。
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
