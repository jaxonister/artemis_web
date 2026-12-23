# MCP / IDE 集成

[English](../../user-guide/mcp.md) | 简体中文

[返回文档首页](../README.md)

## 启动服务

```bash
artemis-web mcp
```

服务使用 FastMCP，通过 stdio 传输，依赖约束为 `mcp>=1.2,<2`。

## IDE 配置

以下示例适用于 Claude Code、Cursor 等 MCP 客户端。将 `<path-to-artemis-web>`
替换为当前环境中的 `artemis-web` 可执行文件路径：

```json
{
  "mcpServers": {
    "artemis_web": {
      "command": "<path-to-artemis-web>",
      "args": ["mcp"],
      "env": {
        "OPENAI_API_KEY": "your-api-key",
        "OPENAI_BASE_URL": "https://your-openai-compatible-endpoint/v1",
        "OPENAI_MODEL": "your-model"
      }
    }
  }
}
```

修改 `.env` 或 MCP 配置后需要重启/重新加载 MCP Server。

## 工具

| 工具 | 用途 |
|---|---|
| `web_run_task` | 启动后台任务并返回 `task_id` |
| `web_get_task_status` | 读取任务 `status.json` |
| `web_get_page_state` | 获取当前元素或截图 |
| `web_inspect_trace` | 查看全部步骤或单步详情 |
| `web_get_report` | 获取摘要、Markdown 或 JSON 报告 |
| `web_generate_test` | 根据 trace 生成 pytest 代码 |
| `web_replay_task` | 不调用模型回放 trace |
| `web_resume_task` | 恢复等待人工的任务 |
| `web_stop_task` | 中止当前进程内任务 |
| `web_list_tasks` | 列出任务 |
| `web_diagnose` | 检查运行环境 |

参数与返回结构见 [MCP 工具](../reference/mcp-tools.md)。

## 任务模型

- 任务在 MCP 服务进程内以后台 asyncio 任务运行。
- 状态持久化到 `traces/<task_id>/status.json`。
- 同一进程可并发多个任务，每个任务使用独立浏览器上下文。
- 服务重启会终止未完成任务，但 trace 与状态文件仍保留。

## 错误格式

所有工具捕获异常并返回：

```json
{"error": "错误信息", "code": "error_code"}
```

常见错误码：`task_not_found`、`task_not_running`、`step_not_found`、
`file_exists`、`run_task_failed`、`generate_failed`。
