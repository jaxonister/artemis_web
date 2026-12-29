# MCP 工具

[English](../../reference/mcp-tools.md) | 简体中文

[返回文档首页](../README.md)

通过 `artemis-web mcp` 启动 MCP Server（stdio 传输）。

## 任务管理

### web_run_task

启动后台任务并立即返回。

| 参数 | 类型 | 说明 |
|---|---|---|
| `goal` | str | 自然语言目标，包含目标 URL |
| `headless` | bool \| None | 覆盖无头配置 |
| `max_steps` | int \| None | 最大步数；`0` 或省略不限制 |
| `human_takeover` | bool | 允许人工接管，强制有头浏览器 |
| `storage_state` | str \| None | 可选，启动时加载登录态 `storage_state` JSON 文件路径 |
| `save_storage_state` | str \| None | 可选，关闭时保存登录态 JSON 文件路径 |

返回 `{"task_id": "...", "status": "pending"}`。

### web_get_task_status

参数 `task_id`，返回 `status.json` 内容。

### web_stop_task

参数 `task_id`，中止当前进程内运行的任务。

### web_resume_task

参数 `task_id`，恢复等待人工的任务。同进程直接唤醒；跨进程通过 `resume.flag` 生效。

### web_list_tasks

返回 `{"tasks": [...]}`。

## 页面观察

### web_get_page_state

参数：`task_id`、`view_type`（`elements` 或 `screenshot`）。

- `elements`：URL、标题、元素列表、提取统计。
- `screenshot`：保存截图到任务目录并返回路径。

### web_inspect_trace

参数：`task_id`、可选 `step`。返回任务状态与全部步骤，或单步详情。

## 报告与代码生成

### web_get_report

参数：`task_id`、`format`（`summary`、`markdown`、`json`）。

- `summary`：状态、耗时、步数、token、断言统计与报告路径。
- `markdown`：`report.md` 正文。
- `json`：结构化 `report.json`。

### web_generate_test

参数：`task_id`、`output_path`、`test_name`、`verify`。生成 pytest 测试代码；
`verify=true` 时用 pytest 运行。

### web_replay_task

参数：`task_id`、可选 `headless`。不调用模型回放 trace，返回 `status`、`steps`、
`message`；遇到第一个失败步骤即停止。

## 诊断

### web_diagnose

检查 Python 版本、浏览器可执行文件、API Key、自定义 JS 配置与 trace 目录可写性，
返回 `verdict`、`checks`、`next_steps`。

## 错误格式

所有工具返回：

```json
{"error": "错误信息", "code": "error_code"}
```

常见错误码：`task_not_found`、`task_not_running`、`step_not_found`、
`file_exists`、`run_task_failed`、`generate_failed`。
