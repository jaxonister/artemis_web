"""共享 FastMCP 实例。"""

from mcp.server.fastmcp import FastMCP

mcp = FastMCP(
    "artemis_web",
    instructions=(
        "ARTEMIS Web 是基于 Playwright 的 Web 自动化引擎。"
        "使用 web_run_task 启动自然语言 Web 任务，web_get_task_status 查询状态，"
        "web_resume_task 在人工接管完成后恢复，web_stop_task 中止任务，"
        "web_get_page_state 查看实时元素或截图，web_inspect_trace 检查执行步骤，"
        "web_generate_test 生成 pytest 测试代码，web_diagnose 在出错时自检环境。"
    ),
)
