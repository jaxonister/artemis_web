"""业务测试公共辅助：通过 CLI 子进程执行自然语言任务并解析结果。"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
# 子进程硬超时默认 900 秒；任务自身预算至少留出 60 秒收尾余量。
DEFAULT_TIMEOUT_SECONDS = 900
MIN_TASK_TIMEOUT_SECONDS = 840
TASK_TIMEOUT_MARGIN_SECONDS = 60
SIGTERM_GRACE_SECONDS = 15
_OUTPUT_TAIL_LENGTH = 2000
_SUMMARY_LIMIT = 600

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_TASK_ID_RE = re.compile(r"任务已启动[：:]\s*(web_[A-Za-z0-9_]+)")


@dataclass(frozen=True)
class TaskOutcome:
    """一次自然语言 CLI 任务的执行结果。

    :param task_id: 任务 ID，形如 ``web_...``。
    :param status: 任务终态（``success`` / ``failed`` / ``stopped`` 等）。
    :param summary: 任务总结文本。
    :param steps: 已执行步数。
    :param error: 错误标识或错误信息；成功时通常为 ``None``。
    :param trace_dir: 任务 trace 目录。
    :param report_html: HTML 报告路径。
    :param report_md: Markdown 报告路径。
    :param report_json: JSON 报告路径。
    :param exit_code: CLI 子进程退出码。
    :param stdout: CLI 标准输出原文（含 ANSI）。
    :param stderr: CLI 标准错误原文。
    """

    task_id: str
    status: str
    summary: str
    steps: int
    error: str | None
    trace_dir: Path
    report_html: Path
    report_md: Path
    report_json: Path
    exit_code: int
    stdout: str
    stderr: str


def _strip_ansi(text: str) -> str:
    """移除文本中的 ANSI 控制转义序列。

    :param text: 原始终端输出。
    :returns: 去除 ANSI 转义后的纯文本。
    """
    return _ANSI_ESCAPE_RE.sub("", text)


def _tail(text: str, limit: int = _OUTPUT_TAIL_LENGTH) -> str:
    """截取文本末尾，避免失败信息过长。

    :param text: 原始文本。
    :param limit: 保留的最大字符数。
    :returns: 截断后的文本。
    """
    if len(text) <= limit:
        return text
    return f"...(已截断 {len(text) - limit} 字符)...\n{text[-limit:]}"


def resolve_cli_path() -> Path:
    """定位 ``artemis-web`` 可执行文件。

    优先使用当前 Python 解释器同目录下的 ``artemis-web``，不存在时回退到
    ``PATH`` 查找结果。

    :raises AssertionError: 两处均找不到可执行文件时。
    :returns: 可执行文件路径。
    """
    candidate = Path(sys.executable).with_name("artemis-web")
    if candidate.is_file():
        return candidate
    found = shutil.which("artemis-web")
    if found:
        return Path(found)
    raise AssertionError(
        f"找不到 artemis-web 可执行文件：已检查 {candidate} 与 PATH，"
        "请确认使用项目虚拟环境运行 pytest"
    )


def resolve_traces_dir() -> Path:
    """解析 trace 根目录，与项目配置保持一致。

    :returns: trace 根目录绝对路径。
    """
    configured = os.getenv("ARTEMIS_WEB_TRACES_DIR")
    if not configured:
        return PROJECT_ROOT / "traces"
    path = Path(configured)
    if path.is_absolute():
        return path
    return (PROJECT_ROOT / path).resolve()


def _resolve_task_timeout_value(
    *,
    task_timeout_seconds: int | None = None,
) -> int:
    """计算传给子进程的任务超时秒数，保证不少于最小安全值。

    当调用方为单条长流程任务传入 ``task_timeout_seconds`` 时，取其与
    最小安全值、外部环境变量中的较大者，保证既有默认行为不变。

    :param task_timeout_seconds: 单任务可选的任务预算秒数。
    :returns: 任务超时秒数。
    """
    raw_value = os.getenv("TASK_TIMEOUT_SECONDS", "")
    try:
        existing_value = int(raw_value)
    except ValueError:
        existing_value = 0
    resolved = max(existing_value, MIN_TASK_TIMEOUT_SECONDS)
    if task_timeout_seconds is not None:
        resolved = max(resolved, task_timeout_seconds)
    return resolved


def _resolve_task_timeout_seconds(
    *,
    task_timeout_seconds: int | None = None,
) -> str:
    """返回字符串形式的任务超时秒数（兼容既有调用方）。

    :param task_timeout_seconds: 单任务可选的任务预算秒数。
    :returns: 字符串形式的超时秒数。
    """
    return str(
        _resolve_task_timeout_value(
            task_timeout_seconds=task_timeout_seconds,
        )
    )


def _resolve_hard_timeout_seconds(
    *,
    timeout_seconds: int,
    task_timeout_seconds: int | None = None,
) -> int:
    """计算子进程硬超时，至少比任务预算多 60 秒。

    :param timeout_seconds: 调用方传入的基础等待秒数。
    :param task_timeout_seconds: 单任务可选的任务预算秒数。
    :returns: 实际子进程等待秒数。
    """
    task_timeout = _resolve_task_timeout_value(
        task_timeout_seconds=task_timeout_seconds,
    )
    return max(timeout_seconds, task_timeout + TASK_TIMEOUT_MARGIN_SECONDS)


def _snapshot_task_dirs(traces_dir: Path) -> set[str]:
    """记录执行前已存在的任务目录名称集合。

    :param traces_dir: trace 根目录。
    :returns: 任务目录名称集合。
    """
    if not traces_dir.exists():
        return set()
    return {path.name for path in traces_dir.iterdir() if path.is_dir()}


def _find_new_task_id(
    *,
    traces_dir: Path,
    known_dirs: set[str],
    started_at: float,
) -> str | None:
    """在 stdout 未解析出 task_id 时，回退查找本次新生成的任务目录。

    :param traces_dir: trace 根目录。
    :param known_dirs: 执行前已存在的任务目录名称集合。
    :param started_at: 本次子进程启动时间戳。
    :returns: 找到的最新任务 ID；找不到时返回 ``None``。
    """
    if not traces_dir.exists():
        return None
    candidates: list[tuple[float, str]] = []
    for child in traces_dir.iterdir():
        if not child.is_dir() or not (child / "status.json").exists():
            continue
        updated_at = child.stat().st_mtime
        if child.name not in known_dirs or updated_at >= started_at - 2:
            candidates.append((updated_at, child.name))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def _build_failure_details(
    *,
    reason: str,
    exit_code: int | None,
    stdout: str,
    stderr: str,
) -> str:
    """拼装简洁的失败诊断信息。

    :param reason: 失败原因摘要。
    :param exit_code: 子进程退出码；超时场景可为 ``None``。
    :param stdout: 子进程标准输出。
    :param stderr: 子进程标准错误。
    :returns: 多行失败信息。
    """
    lines = [reason]
    if exit_code is not None:
        lines.append(f"exit_code={exit_code}")
    if stderr.strip():
        lines.append(f"stderr:\n{_tail(stderr)}")
    if stdout.strip():
        lines.append(f"stdout:\n{_tail(stdout)}")
    return "\n".join(lines)


def describe_outcome(outcome: TaskOutcome) -> str:
    """生成简洁的任务结果摘要，用于断言失败信息。

    :param outcome: 任务执行结果。
    :returns: 包含任务 ID、状态、退出码、总结与报告路径的诊断文本。
    """
    summary = outcome.summary.strip()
    if len(summary) > _SUMMARY_LIMIT:
        summary = f"{summary[:_SUMMARY_LIMIT]}..."
    lines = [
        f"task_id={outcome.task_id}",
        f"status={outcome.status}",
        f"exit_code={outcome.exit_code}",
        f"summary={summary or '<空>'}",
        f"error={outcome.error or '<无>'}",
        f"steps={outcome.steps}",
        f"report_html={outcome.report_html}",
    ]
    if outcome.stderr.strip():
        lines.append(f"stderr:\n{_tail(outcome.stderr)}")
    return "\n".join(lines)


def run_natural_task(
    goal: str,
    *,
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    task_timeout_seconds: int | None = None,
) -> TaskOutcome:
    """以 CLI 子进程执行一条自然语言任务并返回结构化结果。

    :param goal: 简体中文自然语言任务目标。
    :param timeout_seconds: 子进程最长等待秒数。
    :param task_timeout_seconds: 单任务可选的任务预算秒数，高于默认 840 秒时
        自动提升任务预算并将子进程硬超时保持为任务预算加 60 秒余量。
    :raises AssertionError: 找不到 CLI、执行超时、无法解析 task_id 或状态文件损坏时。
    :returns: 任务执行结果。
    """
    cli_path = resolve_cli_path()
    traces_dir = resolve_traces_dir()
    known_dirs = _snapshot_task_dirs(traces_dir)

    env = os.environ.copy()
    env["TASK_TIMEOUT_SECONDS"] = _resolve_task_timeout_seconds(
        task_timeout_seconds=task_timeout_seconds,
    )
    env["PYTHONUNBUFFERED"] = "1"
    effective_timeout = _resolve_hard_timeout_seconds(
        timeout_seconds=timeout_seconds,
        task_timeout_seconds=task_timeout_seconds,
    )

    def _decode(value: str | bytes | None) -> str:
        if isinstance(value, bytes):
            return value.decode("utf-8", errors="replace")
        return value or ""

    started_at = time.time()
    process = subprocess.Popen(
        [str(cli_path), "run", goal],
        cwd=PROJECT_ROOT,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    timed_out = False
    timeout_stdout = ""
    timeout_stderr = ""
    try:
        stdout, stderr = process.communicate(timeout=effective_timeout)
    except subprocess.TimeoutExpired as error:
        timed_out = True
        timeout_stdout = _decode(error.stdout)
        timeout_stderr = _decode(error.stderr)
        # 先发 SIGTERM 让 CLI 优雅保存状态、trace 与报告，再强杀兜底。
        process.terminate()
        try:
            out, err = process.communicate(timeout=SIGTERM_GRACE_SECONDS)
            timeout_stdout = _decode(out) or timeout_stdout
            timeout_stderr = _decode(err) or timeout_stderr
        except subprocess.TimeoutExpired:
            process.kill()
            out, err = process.communicate()
            timeout_stdout = _decode(out) or timeout_stdout
            timeout_stderr = _decode(err) or timeout_stderr
        stdout = ""
        stderr = ""
        exit_code = process.returncode
    else:
        stdout = stdout or ""
        stderr = stderr or ""
        exit_code = process.returncode

    if timed_out:
        raise AssertionError(
            _build_failure_details(
                reason=(
                    "自然语言任务执行超时（超过 "
                    f"{effective_timeout} 秒，任务预算 "
                    f"{_resolve_task_timeout_value(task_timeout_seconds=task_timeout_seconds)} 秒）"
                ),
                exit_code=exit_code,
                stdout=timeout_stdout,
                stderr=timeout_stderr,
            )
        )

    cleaned_stdout = _strip_ansi(stdout)
    match = _TASK_ID_RE.search(cleaned_stdout)
    task_id = match.group(1) if match else _find_new_task_id(
        traces_dir=traces_dir,
        known_dirs=known_dirs,
        started_at=started_at,
    )
    if not task_id:
        raise AssertionError(
            _build_failure_details(
                reason="无法从 CLI 输出解析 task_id，也未找到本次新生成的任务目录",
                exit_code=exit_code,
                stdout=stdout,
                stderr=stderr,
            )
        )

    task_dir = traces_dir / task_id
    status_path = task_dir / "status.json"
    if not status_path.exists():
        raise AssertionError(
            _build_failure_details(
                reason=f"任务 {task_id} 缺少 status.json：{status_path}",
                exit_code=exit_code,
                stdout=stdout,
                stderr=stderr,
            )
        )
    try:
        status_data = json.loads(status_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise AssertionError(
            _build_failure_details(
                reason=f"任务 {task_id} 的 status.json 无法解析：{error}",
                exit_code=exit_code,
                stdout=stdout,
                stderr=stderr,
            )
        ) from error

    raw_steps = status_data.get("steps", 0)
    try:
        steps = int(raw_steps)
    except (TypeError, ValueError):
        steps = 0
    raw_error = status_data.get("error")
    outcome = TaskOutcome(
        task_id=task_id,
        status=str(status_data.get("status", "")),
        summary=str(status_data.get("summary") or ""),
        steps=steps,
        error=str(raw_error) if raw_error is not None else None,
        trace_dir=task_dir,
        report_html=task_dir / "report.html",
        report_md=task_dir / "report.md",
        report_json=task_dir / "report.json",
        exit_code=exit_code,
        stdout=stdout,
        stderr=stderr,
    )
    print(
        f"自然语言任务结果：task_id={outcome.task_id} "
        f"status={outcome.status} steps={outcome.steps} "
        f"report={outcome.report_html}"
    )
    return outcome
