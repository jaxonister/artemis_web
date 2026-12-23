"""配置模块单元测试。"""

from artemis_web.config.paths import PROJECT_ROOT
from artemis_web.config.settings import Settings


def test_settings_defaults(monkeypatch) -> None:
    """未设置环境变量时应使用默认值。"""
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    settings = Settings(_env_file=None)
    assert settings.OPENAI_MODEL == "gpt-4o-mini"
    assert settings.BROWSER_ENGINE == "chromium"
    assert settings.BROWSER_HEADLESS is True
    assert settings.TASK_MAX_STEPS == 0
    assert settings.ARTEMIS_WEB_TRACE_MODE == "actions"
    assert settings.ARTEMIS_WEB_VIDEO_ENABLED is True
    assert settings.ARTEMIS_WEB_HIGHLIGHT_TARGET is True
    assert settings.ARTEMIS_WEB_AUTO_DISMISS_OVERLAYS is False
    assert settings.ARTEMIS_WEB_CLICK_FEEDBACK_TIMEOUT_MS == 800
    assert settings.ARTEMIS_WEB_CLOSE_TIMEOUT_SECONDS == 8.0
    assert settings.ARTEMIS_WEB_BLOCK_PAGE_DETECTION is True
    assert settings.ARTEMIS_WEB_FINISH_CHECK is True
    assert settings.ARTEMIS_WEB_TASK_MEMORY is True
    assert settings.ARTEMIS_WEB_CLI_FORCE_EXIT is True
    assert settings.OCR_MODEL == ""
    assert settings.OCR_TEMPERATURE == 0.0
    assert settings.ARTEMIS_WEB_OCR_TIMEOUT_SECONDS == 30.0
    assert settings.ARTEMIS_WEB_CUSTOM_JS_ENABLED is False
    assert settings.ARTEMIS_WEB_CUSTOM_JS_DIR == (
        PROJECT_ROOT / "filters"
    )


def test_settings_env_override(monkeypatch) -> None:
    """环境变量应覆盖默认值。"""
    monkeypatch.setenv("OPENAI_MODEL", "deepseek-chat")
    monkeypatch.setenv("BROWSER_HEADLESS", "false")
    settings = Settings(_env_file=None)
    assert settings.OPENAI_MODEL == "deepseek-chat"
    assert settings.BROWSER_HEADLESS is False


def test_relative_dirs_resolve_to_project_root() -> None:
    """相对目录应统一解析到项目根目录。"""
    settings = Settings(
        _env_file=None,
        ARTEMIS_WEB_TRACES_DIR="./relative_traces",
    )
    assert settings.ARTEMIS_WEB_TRACES_DIR == (
        PROJECT_ROOT / "relative_traces"
    ).resolve()
