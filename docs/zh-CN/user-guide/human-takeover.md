# 人工接管

[English](../../user-guide/human-takeover.md) | 简体中文

[返回文档首页](../README.md)

人工接管用于在任务执行中暂停浏览器，由人工完成验证码、短信、扫码等步骤，
处理完成后原地继续。

## 触发方式

模型通过 `request_human` 动作请求接管：

```json
{"action": "request_human", "message": "请完成短信验证码"}
```

是否需要暂停由模型根据用户任务提示词判断，引擎不维护固定关键词列表。

## 前置要求

- 浏览器必须为有头模式。无头模式下 `request_human` 会立即失败并提示使用
  `--takeover`。
- CLI：

```bash
artemis-web run "打开 https://example.com 并登录" --takeover
```

`--takeover` 允许人工接管并强制有头模式。

## CLI 流程

1. 任务状态变为 `waiting_for_human`。
2. CLI 打印请求信息。
3. 在浏览器窗口中完成人工步骤。
4. 在终端按回车，任务从当前页面继续。

未注入处理器时，引擎抛出 `HumanHandoffRequired` 交给调用方处理。

## MCP 流程

1. `web_run_task` 启动任务；使用 `human_takeover: true` 允许接管。
2. 轮询 `web_get_task_status` 直到状态为 `waiting_for_human`。
3. 在浏览器中完成人工步骤。
4. 调用 `web_resume_task(task_id)`。

跨进程恢复通过任务目录下的 `resume.flag` 生效。

## 超时

默认人工等待超时为 300 秒；超时后任务以 `human_handoff_timeout` 失败。
