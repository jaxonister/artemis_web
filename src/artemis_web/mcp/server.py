"""MCP Server 入口。"""

from artemis_web.mcp.instance import mcp
import artemis_web.mcp.tools  # noqa: F401  # 导入以注册全部工具


def run() -> None:
    """以 stdio 传输启动 MCP 服务。"""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    run()
