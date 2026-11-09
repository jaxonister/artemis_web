"""MCP 测试代码生成工具。"""

import asyncio
import json
import sys
from pathlib import Path

from artemis_web.codegen.generator import TestCodeGenerator, write_test_file
from artemis_web.config.constants import DEFAULT_VERIFY_TIMEOUT_SECONDS
from artemis_web.mcp.instance import mcp
from artemis_web.mcp.tools.task import error_json, get_registry

_VERIFY_OUTPUT_LIMIT = 4000


@mcp.tool()
async def web_generate_test(
    task_id: str,
    output_path: str,
    test_name: str | None = None,
    verify: bool = False,
) -> str:
    """把任务 trace 生成 pytest 测试代码。

    Args:
        task_id: 任务 ID。
        output_path: 测试文件输出路径。
        test_name: 可选测试函数名。
        verify: 是否用 pytest 运行生成的测试。
    """
    try:
        status = get_registry().get(task_id)
        if not status:
            return error_json("task_not_found", f"任务不存在：{task_id}")
        task_dir = get_registry().store.task_dir(task_id)
        code = TestCodeGenerator(
            trace_dir=task_dir,
            test_name=test_name,
        ).generate()
        output = write_test_file(code, Path(output_path))
    except FileExistsError as error:
        return error_json("file_exists", str(error))
    except Exception as error:  # noqa: BLE001
        return error_json("generate_failed", str(error))

    payload: dict = {"task_id": task_id, "output_path": str(output)}
    if verify:
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "pytest",
            str(output),
            "-q",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            output_bytes, _ = await asyncio.wait_for(
                process.communicate(),
                timeout=DEFAULT_VERIFY_TIMEOUT_SECONDS,
            )
            payload["verify"] = {
                "exit_code": process.returncode,
                "output": output_bytes.decode(
                    "utf-8",
                    errors="replace",
                )[-_VERIFY_OUTPUT_LIMIT:],
            }
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()
            payload["verify"] = {
                "exit_code": -1,
                "output": "pytest 验证超时",
            }
    return json.dumps(payload, ensure_ascii=False)
