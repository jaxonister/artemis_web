# 报告与产物

[English](../../user-guide/reports.md) | 简体中文

[返回文档首页](../README.md)

每个任务都会把产物写入 `ARTEMIS_WEB_TRACES_DIR/<task_id>/`
（默认 `traces/<task_id>/`）。

## 文件结构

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

- `status.json`：任务状态、摘要、错误、耗时、模型与 token 用量，以及运行进度
  （`last_action`、`last_status`、`last_message`、`last_error`）；解析失败时还
  包含解析失败统计。
- `trace.json`：按顺序记录的全部步骤。
- `report.html`：交互式 HTML 报告。
- `report.md`：Markdown 报告。
- `report.json`：机器可读报告。
- `notes/output.md`：任务笔记与证据表。
- `screenshots/`：步骤截图；`ARTEMIS_WEB_HIGHLIGHT_TARGET=true` 时操作元素带红框。
- `dom/`：trace 模式包含 DOM 数据时的元素快照。
- `steps/`：单步 JSON 记录。
- `playwright/`：Playwright 原生 trace 和/或录屏文件。

每完成一步会立即增量写入步骤、DOM 快照、截图与运行状态。任务超时或被中止时
也会补齐已有步骤，并生成最终状态与 `report.html` / `report.md` /
`report.json`。

## HTML 报告

打开 `report.html` 或运行：

```bash
artemis-web report <task_id> --open
```

主要能力：

- 步骤时间线：动作、目标、结果、耗时、页面提示
- 失败筛选与搜索
- 截图灯箱：上一张/下一张、键盘方向键、Esc、触屏滑动
- 完成校验拦截以琥珀色“校验拦截”展示，包含拦截原因与缺少的证据，不计入失败筛选
- 步骤消息等动态内容统一进行 HTML 转义，消息中的标签与引号按文本显示，避免破坏页面结构
- `read(kind="frame")` 读取的 iframe 元数据在报告 HTML 中对 `srcdoc` 做截断摘要展示，完整内容仍保留在 `trace.json` 与 `report.json` 中
- 多标签页任务展示当前活动页面录屏
- 深浅色主题与打印支持

## Trace 模式

```dotenv
ARTEMIS_WEB_TRACE_MODE=actions
```

| 模式 | 内容 |
|---|---|
| `full` | DOM 快照、截图与源码数据，最慢 |
| `actions` | 仅动作时间线（默认） |
| `off` | 不记录 trace |

## 录屏

`ARTEMIS_WEB_VIDEO_ENABLED=true` 时录制浏览器视频。多标签页任务会写入
`playwright/videos.json`，记录每个视频对应的 URL 与活动状态。录屏在
`context.close()` 完成封装并校验文件存在且大小大于 0 后才写入清单；缺失、
空文件或上下文关闭超时产生的录屏会被跳过并记录 warning，报告不会引用无效视频。
