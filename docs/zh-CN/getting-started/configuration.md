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

## LLM 渠道

`LLM_CHANNEL` 默认为 `openai`，保持现有 `OPENAI_*` 配置与请求行为不变，
不添加任何额外请求头。

两个渠道共用 `OPENAI_API_KEY`、`OPENAI_BASE_URL`、`OPENAI_MODEL` 与
`OPENAI_TEMPERATURE`。使用 OpenCode Go 时只需切换渠道，并把 OpenCode Go
的网关地址/模型填入 `OPENAI_*`：

```dotenv
LLM_CHANNEL=opencode_go
OPENAI_API_KEY=your-opencode-go-key
OPENAI_BASE_URL=https://opencode.ai/inference/go/openai/v1
OPENAI_MODEL=your-model
OPENAI_TEMPERATURE=0.0
```

`LLM_CHANNEL` 只控制渠道行为：`opencode_go` 渠道会在每次模型请求自动携带
`x-opencode-session`，`openai` 渠道不添加该请求头。标头值为每个任务生成的
UUID v4：任务内保持不变（主循环、完成校验、视觉回退与 OCR 共享），不同任务
使用不同值。非法 `LLM_CHANNEL`，或 `opencode_go` 渠道下缺少共用的
`OPENAI_API_KEY`/`OPENAI_MODEL`，会在配置阶段清晰报错。任务 `status.json`
会记录 `llm_channel`、`llm_model` 与 `llm_session_id`。详细说明见
[环境变量](../reference/environment-variables.md)。

## 常用配置

| 变量 | 默认值 | 说明 |
|---|---|---|
| `BROWSER_HEADLESS` | `true` | 默认无头运行；`--headed` 可按任务覆盖 |
| `BROWSER_ENGINE` | `chromium` | `chromium` / `firefox` / `webkit` |
| `BROWSER_TIMEOUT_MS` | `30000` | 默认 Playwright 动作超时 |
| `ARTEMIS_WEB_ACTION_TIMEOUT_MS` | `10000` | 元素点击/输入等动作默认超时（毫秒）；输入超时后元素仍 attached 会重试一次 |
| `TASK_TIMEOUT_SECONDS` | `600` | 任务总超时 |
| `ARTEMIS_WEB_STEP_TIMEOUT_SECONDS` | `120` | 单步整体超时（快照 + 模型 + 动作 + 截图） |
| `TASK_MAX_STEPS` | `0` | 最大步数；`0` 表示不限制 |
| `ARTEMIS_WEB_STAGNATION_STEPS` | `8` | 页面状态指纹连续 N 步未变化时停止；`0` 关闭 |
| `ARTEMIS_WEB_FINISH_CHECK` | `true` | 用独立模型校验 `finish(success)` |
| `ARTEMIS_WEB_TASK_MEMORY` | `true` | 任务字段记忆与重复填写跳过 |
| `ARTEMIS_WEB_BLOCK_PAGE_DETECTION` | `true` | 检测到反爬页面时快速失败 |
| `ARTEMIS_WEB_VISION_MODE` | `off` | `off` / `always` / `on_demand` |
| `ARTEMIS_WEB_CUSTOM_JS_ENABLED` | `false` | 启用自定义 JS 元素提取器 |
| `ARTEMIS_WEB_CUSTOM_JS_DIR` | `./filters` | 存放 `custom_extractor.js` 的目录 |
| `ARTEMIS_WEB_CUSTOM_JS_EMPTY_TIMEOUT_SECONDS` | `12` | 非 `about:` 页面 custom JS 返回空数组时的轮询等待超时（秒） |
| `ARTEMIS_WEB_CUSTOM_JS_FALLBACK_TO_BUILTIN` | `true` | 空结果超时后是否降级到内置提取器；设为 `false` 时失败 |
| `ARTEMIS_WEB_MAX_FRAMES` | `20` | 单次快照最多收集的 frame 数量 |
| `ARTEMIS_WEB_MAX_FRAME_DEPTH` | `3` | 单次快照最多收集的 iframe 嵌套深度 |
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
