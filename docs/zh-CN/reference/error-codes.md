# 错误码

[English](../../reference/error-codes.md) | 简体中文

[返回文档首页](../README.md)

## 动作错误类型

`ErrorType` 在步骤失败消息中以 `失败[<error_type>]：...` 形式出现。

| 错误类型 | 含义 |
|---|---|
| `not_found` | 定位未找到目标 |
| `not_visible` | 目标存在但不可见 |
| `disabled` | 目标被禁用 |
| `ambiguous` | 定位命中多个无法区分的元素 |
| `covered` | 点击目标被弹窗/遮罩遮挡 |
| `stale_ref` | `ref` 不在当前快照中 |
| `timeout` | 操作超时 |
| `navigation_error` | 导航失败 |
| `custom_js_error` | 自定义 JS 提取器失败 |
| `ocr_error` | OCR 失败或结果非法 |
| `anti_bot_blocked` | 检测到反爬/安全验证页面 |
| `llm_error` | 模型请求失败 |
| `unknown` | 其他动作错误 |

## 任务错误值

`RunResult.error` / `status.json.error` 可能包含：

| 错误 | 含义 |
|---|---|
| `max_steps` | 达到最大步数限制 |
| `timeout` | 超过 `TASK_TIMEOUT_SECONDS` |
| `no_progress` | 连续 N 步无页面/滚动/提示/动作进展 |
| `repeated_action` | 同一目标动作重复过多 |
| `llm_parse_error` | 重试后模型输出仍无法解析 |
| `llm_error` | 模型请求失败 |
| `finish_unverified` | `finish(success)` 连续未通过完成校验 |
| `human_handoff_headless` | 无头模式请求人工接管 |
| `human_handoff_timeout` | 人工接管超时 |
| `custom_js_error` | 自定义 JS 提取器配置或执行错误 |
| `anti_bot_blocked` | 检测到反爬页面 |

## MCP 工具错误码

MCP 工具返回 `{"error": "...", "code": "..."}`，常见 code：

- `task_not_found`
- `task_not_running`
- `step_not_found`
- `file_exists`
- `run_task_failed`
- `generate_failed`

## CLI 退出码

- `0`：成功
- `1`：任务失败/中止或可预期命令错误
- `generate --verify`：验证失败时返回 pytest 退出码
