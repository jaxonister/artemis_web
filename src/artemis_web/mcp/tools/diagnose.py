"""MCP 环境自检工具。"""

import json
import platform
import sys
from pathlib import Path

from artemis_web.config.settings import settings
from artemis_web.mcp.instance import mcp


async def run_diagnosis() -> dict:
    """执行环境自检并返回结构化结果。"""
    checks: list[dict] = []

    checks.append(
        {
            "name": "python",
            "ok": sys.version_info >= (3, 11),
            "detail": platform.python_version(),
        }
    )

    try:
        from playwright.async_api import async_playwright

        async with async_playwright() as playwright:
            executable = playwright.chromium.executable_path
        checks.append(
            {
                "name": "playwright_chromium",
                "ok": Path(executable).exists(),
                "detail": executable,
            }
        )
    except Exception as error:  # noqa: BLE001
        checks.append(
            {
                "name": "playwright_chromium",
                "ok": False,
                "detail": str(error),
            }
        )

    checks.append(
        {
            "name": "openai_api_key",
            "ok": settings.OPENAI_API_KEY is not None,
            "detail": (
                "已配置"
                if settings.OPENAI_API_KEY is not None
                else "缺少 OPENAI_API_KEY"
            ),
        }
    )

    filter_source = settings.ARTEMIS_WEB_ELEMENT_FILTER_JS
    if filter_source:
        candidate = Path(filter_source).expanduser()
        if candidate.is_file():
            checks.append(
                {
                    "name": "element_filter_js",
                    "ok": True,
                    "detail": str(candidate),
                }
            )
        elif not filter_source.strip().endswith(".js"):
            checks.append(
                {
                    "name": "element_filter_js",
                    "ok": True,
                    "detail": "内联 JS",
                }
            )
        else:
            checks.append(
                {
                    "name": "element_filter_js",
                    "ok": False,
                    "detail": f"文件不存在：{filter_source}",
                }
            )
    else:
        checks.append(
            {
                "name": "element_filter_js",
                "ok": True,
                "detail": "未启用",
            }
        )

    try:
        traces_dir = Path(settings.ARTEMIS_WEB_TRACES_DIR).expanduser()
        traces_dir.mkdir(parents=True, exist_ok=True)
        probe = traces_dir / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        checks.append(
            {
                "name": "traces_dir",
                "ok": True,
                "detail": str(traces_dir),
            }
        )
    except Exception as error:  # noqa: BLE001
        checks.append(
            {
                "name": "traces_dir",
                "ok": False,
                "detail": str(error),
            }
        )

    failed = [check for check in checks if not check["ok"]]
    return {
        "verdict": "ready" if not failed else "degraded",
        "checks": checks,
        "next_steps": [
            f"修复：{check['name']} — {check['detail']}"
            for check in failed
        ],
    }


@mcp.tool()
async def web_diagnose() -> str:
    """检查 ARTEMIS Web 运行环境并返回修复建议。"""
    return json.dumps(await run_diagnosis(), ensure_ascii=False)
