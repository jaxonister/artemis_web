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

- `status.json`：任务状态、摘要、错误、耗时、模型与 token 用量。
- `trace.json`：按顺序记录的全部步骤。
- `report.html`：交互式 HTML 报告。
- `report.md`：Markdown 报告。
- `report.json`：机器可读报告。
- `notes/output.md`：任务笔记与证据表。
- `screenshots/`：步骤截图；`ARTEMIS_WEB_HIGHLIGHT_TARGET=true` 时操作元素带红框。
- `dom/`：trace 模式包含 DOM 数据时的元素快照。
- `steps/`：单步 JSON 记录。
- `playwright/`：Playwright 原生 trace 和/或录屏文件。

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
`playwright/videos.json`，记录每个视频对应的 URL 与活动状态。
