# 配置

[English](../../getting-started/configuration.md) | 简体中文

[返回文档首页](../README.md)

ARTEMIS Web 从项目根目录的 `.env` 与环境变量读取配置。环境变量名大小写敏感；
相对目录统一解析到项目根目录。

## 最小配置

```dotenv
OPENAI_API_KEY=your-api-key
OPENAI_BASE_URL=https://your-openai-compatible-endpoint/v1
OPENAI_MODEL=your-model
```

## 常用配置

| 变量 | 默认值 | 说明 |
|---|---|---|
| `BROWSER_HEADLESS` | `true` | 默认无头运行；`--headed` 可按任务覆盖 |
| `BROWSER_ENGINE` | `chromium` | `chromium` / `firefox` / `webkit` |
| `BROWSER_TIMEOUT_MS` | `30000` | 默认 Playwright 动作超时 |
| `TASK_TIMEOUT_SECONDS` | `600` | 任务总超时 |
| `TASK_MAX_STEPS` | `0` | 最大步数；`0` 表示不限制 |
| `ARTEMIS_WEB_STAGNATION_STEPS` | `3` | 连续 N 步无页面/滚动/动作变化时停止；`0` 关闭 |
| `ARTEMIS_WEB_FINISH_CHECK` | `true` | 用独立模型校验 `finish(success)` |
| `ARTEMIS_WEB_TASK_MEMORY` | `true` | 任务字段记忆与重复填写跳过 |
| `ARTEMIS_WEB_BLOCK_PAGE_DETECTION` | `true` | 检测到反爬页面时快速失败 |
| `ARTEMIS_WEB_VISION_MODE` | `off` | `off` / `always` / `on_demand` |
| `ARTEMIS_WEB_CUSTOM_JS_ENABLED` | `false` | 启用自定义 JS 元素提取器 |
| `ARTEMIS_WEB_CUSTOM_JS_DIR` | `./filters` | 存放 `custom_extractor.js` 的目录 |
| `ARTEMIS_WEB_TRACE_MODE` | `actions` | `full` / `actions` / `off` |
| `ARTEMIS_WEB_VIDEO_ENABLED` | `true` | 是否录制浏览器视频 |
| `ARTEMIS_WEB_HIGHLIGHT_TARGET` | `true` | 在步骤截图中用红框标出操作元素 |

完整配置见 [环境变量](../reference/environment-variables.md)。

## OCR 配置

配置了 `OCR_MODEL`、`OCR_BASE_URL` 或 `OCR_API_KEY` 时使用独立 OCR 模型；
否则复用主任务模型（要求支持图片输入）。

```dotenv
OCR_MODEL=your-vision-model
OCR_BASE_URL=https://your-openai-compatible-endpoint/v1
OCR_API_KEY=your-api-key
```

## 自定义 JS 提取器

```dotenv
ARTEMIS_WEB_CUSTOM_JS_ENABLED=true
ARTEMIS_WEB_CUSTOM_JS_DIR=./filters
```

每次快照会读取 `<ARTEMIS_WEB_CUSTOM_JS_DIR>/custom_extractor.js`，详见
[自定义 JS 提取器](../user-guide/custom-js.md)。

## MCP Server

MCP Server 读取 IDE 配置中的 `env` 块或 `.env`。修改配置后需要重启 MCP Server。

## 安全

- 不要将 `.env` 提交到版本库。
- 不要在 Issue、日志、trace 或截图中放入真实密钥。
- 支持的场景下，密码与敏感表单值会在提示词和报告中脱敏。
