# 架构

[English](../../development/architecture.md) | 简体中文

[返回文档首页](../README.md)

## 整体流程

```text
任务目标（自然语言 + URL）
        │
        ▼
TaskRegistry ──► FlashRunner
                    │
                    ├─► PlaywrightDriver.snapshot()
                    │     ├─ 页面就绪与 DOM 稳定等待
                    │     ├─ 内置或自定义 JS 元素提取
                    │     ├─ 按元素身份复用 ref
                    │     ├─ 页面提示与滚动位置签名
                    │     └─ 可选截图
                    │
                    ├─► TaskMemory.reconcile(snapshot)
                    ├─► build_step_prompt()（元素、<task_memory>、历史）
                    ├─► LLM complete_json() → parse_action()
                    ├─► 执行动作（driver）
                    ├─► TaskMemory.record_action_result()
                    ├─► Transcript.add_step()
                    └─► 安全保护（超时/无进展/重复动作）
        │
        ▼
FinishChecker → TraceRecorder → Reporting → Codegen / Replay
```

## 核心模块

- **驱动**（`drivers/playwright_driver.py`）：Playwright 异步 API、快照、动作、
  页面提示、frame、对话框、trace/录屏与关闭超时。
- **页面感知**（`perception/`）：DOM 提取、自定义 JS、过滤、多级定位、DOM 稳定等待、
  反爬页面识别与 OCR。
- **模型层**（`llm/`）：OpenAI 兼容客户端、Pydantic 动作 Schema、JSON 解析、提示词
  与测试假客户端。
- **记忆**（`memory/`）：步骤记录、历史压缩与任务字段记忆。
- **Flash 执行器**（`agents/flash/runner.py`）：单模型观察-决策-执行循环、动作执行、
  重试、完成校验与安全保护。
- **Trace 与报告**（`trace/`、`reporting/`）：持久化、回放数据、Markdown/HTML/JSON 报告。
- **代码生成**（`codegen/`）：从成功 trace 生成 pytest + 同步 Playwright 测试。
- **运行时**（`runtime/`）：任务注册表、浏览器会话、人机协同。
- **接口层**（`cli/`、`mcp/`）：Typer CLI 与 FastMCP Server。

## 完成校验

`finish(success)` 时，`FinishChecker` 使用独立模型调用核对目标、压缩后的步骤
（含每步元素摘要）、最终页面正文/表格与模型 summary。证据不足时记录
`finish_check` 步骤并继续循环；连续 3 次不通过返回 `finish_unverified`。

## 安全保护

- `TaskRegistry` 中带 5 秒清理余量的硬超时
- 无进展检测：URL、标题、提示、滚动位置签名与动作键
- 重复动作检测：基于稳定目标身份
- 反爬/安全验证页检测：`anti_bot_blocked`
- 浏览器关闭步骤超时，避免进程挂起
- CLI 写完报告后可选强制退出
