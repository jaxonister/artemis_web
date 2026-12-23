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

无进展判断比较 URL、标题、页面提示、动作键以及页面/容器滚动位置。真实滚动不会
误判，但重复且不改变页面状态的动作仍会停止任务。需要时可增大
`ARTEMIS_WEB_STAGNATION_STEPS` 或设为 `0`。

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

`TASK_TIMEOUT_SECONDS` 默认 600 秒。`TaskRegistry` 还会用 `asyncio.wait_for` 加
5 秒清理余量做硬超时。可在 `trace.json` 或 HTML 报告中查看步骤耗时。

## 浏览器关闭异常或 CLI 挂起

驱动关闭各步骤受 `ARTEMIS_WEB_CLOSE_TIMEOUT_SECONDS`（默认 8 秒）保护。CLI 默认在
写完报告后强制退出（`ARTEMIS_WEB_CLI_FORCE_EXIT=true`）。

## 检测到反爬页面

命中反爬/安全验证页时，任务不调用模型，直接以 `anti_bot_blocked` 失败。如流程
允许，可使用有头浏览器人工处理验证。
