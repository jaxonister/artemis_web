# 常见问题排查

[English](../../user-guide/troubleshooting.md) | 简体中文

[返回文档首页](../README.md)

## 环境自检失败

运行：

```bash
artemis-web diagnose
```

常见处理：

- 浏览器缺失：`artemis-web install-browser`
- Python 版本过低：使用 Python 3.11+
- API Key 缺失：在 `.env` 或 MCP `env` 块中设置 `OPENAI_API_KEY`
- trace 目录不可写：检查 `ARTEMIS_WEB_TRACES_DIR`

## 模型鉴权或额度错误

检查 `OPENAI_API_KEY`、`OPENAI_BASE_URL`、`OPENAI_MODEL`。使用 MCP 时，修改配置后
重启/重新加载 MCP Server。

## 任务因 `no_progress` 停止

查看最后几步：

```bash
artemis-web inspect <task_id>
```

无进展判断比较页面状态指纹：URL、标题、页面提示、滚动位置以及元素/值摘要
（role、tag、name、value、checked、可见性、可用性），不包含动作本身，因此换不同
动作也无法绕过保护；连续 8 步状态未变化（`ARTEMIS_WEB_STAGNATION_STEPS`）时以
`no_progress` 停止任务，页面错误/警告文本会进入步骤反馈与失败摘要。判定基于
动作后的下一次观察快照：若某一步动作确实改变了页面，下一步观察到新状态后会重置
连续无进展计数。其他提前止损：
同一无目标动作连续失败 3 次以 `repeated_action` 失败；连续 15 次无目标键盘输入
（如未指定 `ref` 的 `press_key`）以 `input_loop` 失败。需要时可增大
`ARTEMIS_WEB_STAGNATION_STEPS` 或设为 `0`。

点击提交/保存按钮后若页面未导航，步骤反馈会附带字段级表单校验信息（如
`页面校验失败：phone_pro_input - ...`），应按提示修正字段而不是重复点击。对于
只显示折叠区标题或汇总字段的明细区域，系统提示会引导先点击相关标题或添加按钮
展开再操作明细；Select2/自定义下拉应使用 `choose` 或内部搜索输入框，不要对
无变化字段反复读取属性。

## 验证码或人工确认

使用有头模式并允许接管：

```bash
artemis-web run "..." --headed --takeover
```

CLI 会提示完成人工步骤后按回车继续。使用 MCP 时轮询到 `waiting_for_human` 后
调用 `web_resume_task`。

## 自定义 JS 未生效

- 设置 `ARTEMIS_WEB_CUSTOM_JS_ENABLED=true`
- 确认 `<ARTEMIS_WEB_CUSTOM_JS_DIR>/custom_extractor.js` 存在
- 运行 `artemis-web extract <url>` 查看提取模式与元素数量
- 在日志中查看被丢弃的不可见或歧义元素

## 任务超时或单步卡住

`TASK_TIMEOUT_SECONDS` 默认 600 秒；`ARTEMIS_WEB_STEP_TIMEOUT_SECONDS` 默认 120
秒，覆盖单步整体（快照 + 模型调用 + 动作 + 截图）。`TaskRegistry` 还会用
`asyncio.wait_for` 加 15 秒清理余量做硬超时。单步超时以 `step_timeout` 失败，
任务超时以 `timeout` 失败；已有步骤、最终状态与报告仍会写入。可在 `trace.json`
或 HTML 报告中查看步骤耗时。

## 连续动作解析失败

模型输出非法动作时会带精简中文提示重试；连续 5 次解析失败或同一类错误连续 3 次
会触发熔断并以 `action_parse_circuit_open` 提前失败，`status.json` 保存
`parse_failure_stats` 与 `last_raw_output` 便于排查。

## 优雅停止

向 CLI 发送 `SIGTERM`/`SIGINT`（或调用 `web_stop_task`/`registry.stop`）会优雅
中止任务：退出前保存当前状态、已执行步骤以及 `report.html`/`report.md`/
`report.json`。

收尾顺序固定为：补齐步骤 trace 记录 → 关闭浏览器驱动（含 context.close、
录屏封装与 `videos.json` 清单写入）→ 写入 `success`/`failed`/`stopped` 终态 →
生成报告。终态写入前不会暴露终态；CLI 轮询到终态后还会等待 `TaskRegistry`
任务真正结束，确认报告存在后才决定是否强制退出。最终报告由 `TaskRegistry`
在终态写入后统一生成，CLI 仅在报告缺失时兜底补写。

## 浏览器关闭异常或 CLI 挂起

驱动关闭各步骤受 `ARTEMIS_WEB_CLOSE_TIMEOUT_SECONDS`（默认 8 秒）保护，`TaskRegistry`
另有总关闭兜底超时。关闭失败或超时都会记录 warning，并继续写入终态与报告，
不会卡死任务。浏览器上下文未正常关闭时，录屏可能未完成封装，此时会记录 warning
并跳过写入录屏清单；缺失或大小为 0 的录屏文件同样会被跳过，不会进入报告。
CLI 默认在确认任务收尾与报告完成后强制退出（`ARTEMIS_WEB_CLI_FORCE_EXIT=true`）。

## 检测到反爬页面

命中反爬/安全验证页时，任务不调用模型，直接以 `anti_bot_blocked` 失败。如流程
允许，可使用有头浏览器人工处理验证。
