"""CLI 单元测试。"""

from typer.testing import CliRunner

from artemis_web.cli.main import (
    app,
    resolve_cli_headless,
    status_to_exit_code,
)


def test_cli_help_lists_commands() -> None:
    """帮助信息应列出核心命令。"""
    result = CliRunner().invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "run" in result.output
    assert "mcp" in result.output
    assert "generate" in result.output


def test_cli_run_has_no_url_option() -> None:
    """run 命令不再接受独立的 --url 参数。"""
    result = CliRunner().invoke(app, ["run", "--help"])
    assert result.exit_code == 0
    assert "--url" not in result.output


def test_cli_headless_resolution() -> None:
    """--headed 关闭时交给配置，开启时强制有头。"""
    assert resolve_cli_headless(headed=True) is False
    assert resolve_cli_headless(headed=False) is None


def test_cli_exit_code() -> None:
    """成功返回 0，其余返回 1。"""
    assert status_to_exit_code("success") == 0
    assert status_to_exit_code("failed") == 1
