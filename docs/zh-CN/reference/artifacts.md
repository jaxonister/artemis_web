# 产物说明

[English](../../reference/artifacts.md) | 简体中文

[返回文档首页](../README.md)

## 目录结构

```text
traces/<task_id>/
├── status.json
├── trace.json
├── report.html
├── report.md
├── report.json
├── notes/output.md
├── screenshots/
├── dom/
├── steps/
└── playwright/
```

## status.json

包含任务元信息：

- `task_id`、`status`、`goal`、`summary`
- `steps`、`error`、`started_at`、`finished_at`、`duration_ms`
- `model`、`browser_engine`、`headless`
- `prompt_tokens`、`completion_tokens`、`total_tokens`
- `updated_at`

## trace.json

按顺序记录步骤的数组，每步字段：

| 字段 | 说明 |
|---|---|
| `index` | 从 1 开始的步骤序号 |
| `action` | 动作 JSON（不包含被排除的模型 memory） |
| `target` | 主要目标元素描述符 |
| `targets` | batch/sequence 动作的全部目标 |
| `result` | `{"status": "ok"|"error", "message": "..."}` |
| `before_url` / `after_url` | 动作前后 URL |
| `strategy` | 使用的定位策略 |
| `perception` | 提取模式、数量、配额、视觉标记 |
| `assertion` | 断言记录（如有） |
| `alerts` | 该步骤的页面提示 |
| `started_at`、`duration_ms`、`timings`、`timestamp` | 耗时信息 |

步骤耗时包含 `snapshot_ms`、`llm_ms`、`screenshot_ms`、`action_ms`、
`feedback_ms`。

## 报告

- `notes/output.md`：证据表与任务笔记
- `report.md`：Markdown 报告
- `report.html`：交互式报告
- `report.json`：机器可读报告

## Playwright 数据

`playwright/` 包含原生 trace（`trace.zip`）以及 `ARTEMIS_WEB_VIDEO_ENABLED=true`
时的录屏文件。多标签页任务写入 `playwright/videos.json`，记录每个视频的 URL
与活动状态。

## 日志

日志写入 `ARTEMIS_WEB_LOG_DIR`（默认 `logs/`），按天轮转；默认格式包含时间、
级别、模块与行号。
