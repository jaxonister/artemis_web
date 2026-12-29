"""业务测试 helper 超时配置单元测试。"""

import importlib.util

import pytest
import sys
from pathlib import Path
from types import ModuleType

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _load_helpers() -> ModuleType:
    path = PROJECT_ROOT / "tests" / "business" / "helpers.py"
    spec = importlib.util.spec_from_file_location(
        "business_test_helpers",
        path,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_default_task_budget_and_hard_timeout_margin(monkeypatch) -> None:
    """默认任务预算 840 秒，子进程硬超时 900 秒留出 60 秒收尾余量。"""
    helpers = _load_helpers()
    monkeypatch.delenv("TASK_TIMEOUT_SECONDS", raising=False)
    assert helpers.MIN_TASK_TIMEOUT_SECONDS == 840
    assert helpers.DEFAULT_TIMEOUT_SECONDS == 900
    assert helpers._resolve_task_timeout_value() == 840
    assert helpers._resolve_hard_timeout_seconds(
        timeout_seconds=helpers.DEFAULT_TIMEOUT_SECONDS
    ) == 900


def test_external_task_timeout_keeps_sixty_second_margin(monkeypatch) -> None:
    """外部设置更大的 TASK_TIMEOUT_SECONDS 时，硬超时至少多 60 秒。"""
    helpers = _load_helpers()
    monkeypatch.setenv("TASK_TIMEOUT_SECONDS", "1200")
    assert helpers._resolve_task_timeout_value() == 1200
    assert helpers._resolve_hard_timeout_seconds(timeout_seconds=900) == 1260
    assert helpers._resolve_hard_timeout_seconds(timeout_seconds=2000) == 2000


def test_small_external_task_timeout_is_raised_to_safe_minimum(
    monkeypatch,
) -> None:
    """外部设置过小任务超时时提升到最小安全值 840 秒。"""
    helpers = _load_helpers()
    monkeypatch.setenv("TASK_TIMEOUT_SECONDS", "60")
    assert helpers._resolve_task_timeout_value() == 840
    assert helpers._resolve_task_timeout_seconds() == "840"


def test_per_task_timeout_override_keeps_sixty_second_margin(
    monkeypatch,
) -> None:
    """单任务传入更大预算时，任务预算采用该值且硬超时多 60 秒。"""
    helpers = _load_helpers()
    monkeypatch.delenv("TASK_TIMEOUT_SECONDS", raising=False)
    assert helpers._resolve_task_timeout_value(
        task_timeout_seconds=1800
    ) == 1800
    assert helpers._resolve_task_timeout_seconds(
        task_timeout_seconds=1800
    ) == "1800"
    assert helpers._resolve_hard_timeout_seconds(
        timeout_seconds=helpers.DEFAULT_TIMEOUT_SECONDS,
        task_timeout_seconds=1800,
    ) == 1860


def test_per_task_timeout_respects_safety_minimum_and_env(
    monkeypatch,
) -> None:
    """单任务预算低于最小值时提升到 840 秒，环境变量更大时取环境变量。"""
    helpers = _load_helpers()
    monkeypatch.delenv("TASK_TIMEOUT_SECONDS", raising=False)
    assert helpers._resolve_task_timeout_value(
        task_timeout_seconds=600
    ) == 840
    monkeypatch.setenv("TASK_TIMEOUT_SECONDS", "2400")
    assert helpers._resolve_task_timeout_value(
        task_timeout_seconds=1800
    ) == 2400
    assert helpers._resolve_hard_timeout_seconds(
        timeout_seconds=helpers.DEFAULT_TIMEOUT_SECONDS,
        task_timeout_seconds=1800,
    ) == 2460


def test_run_natural_task_sends_sigterm_before_force_kill(
    tmp_path,
    monkeypatch,
) -> None:
    """子进程硬超时前应先发送 SIGTERM，给 CLI 留出优雅收尾时间。"""
    import os
    import sys
    import time

    helpers = _load_helpers()
    marker = tmp_path / "sigterm.marker"
    script = tmp_path / "fake_cli.py"
    script.write_text(
        f"#!{sys.executable}\n"
        "import os, signal, sys, time\n"
        "def _handle(signum, frame):\n"
        "    open(os.environ['SIGTERM_MARKER'], 'w').write('got')\n"
        "    sys.exit(0)\n"
        "signal.signal(signal.SIGTERM, _handle)\n"
        "print('任务已启动：web_test_sigterm', flush=True)\n"
        "time.sleep(30)\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    monkeypatch.setenv("SIGTERM_MARKER", str(marker))
    monkeypatch.setenv("TASK_TIMEOUT_SECONDS", "1")
    monkeypatch.setattr(helpers, "MIN_TASK_TIMEOUT_SECONDS", 0)
    monkeypatch.setattr(helpers, "TASK_TIMEOUT_MARGIN_SECONDS", 0)
    monkeypatch.setattr(helpers, "SIGTERM_GRACE_SECONDS", 5)
    monkeypatch.setattr(
        helpers,
        "resolve_cli_path",
        lambda: script,
    )
    monkeypatch.setattr(
        helpers,
        "resolve_traces_dir",
        lambda: tmp_path / "traces",
    )
    started = time.monotonic()
    with pytest.raises(AssertionError) as exc_info:
        helpers.run_natural_task("超时测试", timeout_seconds=1)
    elapsed = time.monotonic() - started
    assert "执行超时" in str(exc_info.value)
    assert marker.exists()
    assert elapsed < 10
