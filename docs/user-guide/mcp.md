# MCP / IDE Integration

English | [简体中文](../zh-CN/user-guide/mcp.md)

[Back to documentation index](../README.md)

## Start the Server

```bash
artemis-web mcp
```

The server uses FastMCP over stdio. The dependency constraint is `mcp>=1.2,<2`.

## IDE Configuration

Example configuration for Claude Code, Cursor, or another MCP client. Replace
`<path-to-artemis-web>` with the executable path in your environment:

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

Restart or reload the MCP Server after editing `.env` or the MCP configuration.

## Tools

| Tool | Purpose |
|---|---|
| `web_run_task` | Start a background task and return `task_id` |
| `web_get_task_status` | Read `status.json` for a task |
| `web_get_page_state` | Get current elements or screenshot |
| `web_inspect_trace` | Inspect all steps or one step |
| `web_get_report` | Get summary, Markdown, or JSON report |
| `web_generate_test` | Generate pytest code from a trace |
| `web_replay_task` | Replay a trace without calling the model |
| `web_resume_task` | Resume a task waiting for human takeover |
| `web_stop_task` | Stop a task in the current process |
| `web_list_tasks` | List tasks |
| `web_diagnose` | Check runtime environment |

See [MCP Tools](../reference/mcp-tools.md) for parameters and return values.

## Task Model

- Tasks run as background asyncio tasks in the MCP server process.
- Status is persisted to `traces/<task_id>/status.json`.
- Multiple tasks can run concurrently with independent browser contexts.
- Restarting the server stops unfinished tasks, but traces and status files
  remain on disk.

## Errors

All tools catch exceptions and return:

```json
{"error": "message", "code": "error_code"}
```

Common codes include `task_not_found`, `task_not_running`, `step_not_found`,
`file_exists`, `run_task_failed`, and `generate_failed`.
