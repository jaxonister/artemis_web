# 环境变量

[English](../../reference/environment-variables.md) | 简体中文

[返回文档首页](../README.md)

配置通过 `pydantic-settings` 从项目根目录 `.env` 与环境变量加载，变量名大小写
敏感。

## 模型

| 变量 | 默认值 | 说明 |
|---|---|---|
| `OPENAI_API_KEY` | 空 | OpenAI 兼容接口密钥（`SecretStr`） |
| `OPENAI_BASE_URL` | 空 | OpenAI 兼容接口地址 |
| `OPENAI_MODEL` | `gpt-4o-mini` | 模型名称 |
| `OPENAI_TEMPERATURE` | `0.0` | 采样温度 |
| `OCR_MODEL` | 空 | OCR 模型；留空复用任务模型 |
| `OCR_BASE_URL` | 空 | OCR 接口地址；留空复用 `OPENAI_BASE_URL` |
| `OCR_API_KEY` | 空 | OCR 密钥；留空复用 `OPENAI_API_KEY` |
| `OCR_TEMPERATURE` | `0.0` | OCR 采样温度 |
| `ARTEMIS_WEB_OCR_TIMEOUT_SECONDS` | `30` | OCR 请求超时 |

## 浏览器

| 变量 | 默认值 | 说明 |
|---|---|---|
| `BROWSER_ENGINE` | `chromium` | `chromium` / `firefox` / `webkit` |
| `BROWSER_HEADLESS` | `true` | 默认无头模式 |
| `BROWSER_TIMEOUT_MS` | `30000` | Playwright 动作超时 |
| `ARTEMIS_WEB_AUTO_SWITCH_NEW_PAGE` | `true` | 新标签页加载完成后自动切换 |
| `ARTEMIS_WEB_MAX_ALERTS_PER_FRAME` | `6` | 每个 frame 保留的提示条数 |

## 任务执行

| 变量 | 默认值 | 说明 |
|---|---|---|
| `TASK_MAX_STEPS` | `0` | 最大步数；`0` 不限制 |
| `TASK_TIMEOUT_SECONDS` | `600` | 任务总超时 |
| `ALLOW_EVAL_JS` | `false` | 是否允许 `eval_js` 动作 |
| `ARTEMIS_WEB_FEEDBACK_TIMEOUT_MS` | `3000` | 提交后反馈等待 |
| `ARTEMIS_WEB_CLICK_FEEDBACK_TIMEOUT_MS` | `800` | 普通点击反馈等待 |
| `ARTEMIS_WEB_STAGNATION_STEPS` | `3` | 无进展阈值；`0` 关闭 |
| `ARTEMIS_WEB_FINISH_CHECK` | `true` | 校验 `finish(success)` |
| `ARTEMIS_WEB_TASK_MEMORY` | `true` | 任务记忆与重复填写跳过 |
| `ARTEMIS_WEB_BLOCK_PAGE_DETECTION` | `true` | 反爬页面快速失败 |
| `ARTEMIS_WEB_AUTO_DISMISS_OVERLAYS` | `false` | 导航/刷新后自动关闭非表单弹窗 |
| `ARTEMIS_WEB_VISION_MODE` | `off` | `off` / `always` / `on_demand` |
| `ARTEMIS_WEB_HIGHLIGHT_TARGET` | `true` | 截图标注操作元素红框 |
| `ARTEMIS_WEB_TRACE_MODE` | `actions` | `full` / `actions` / `off` |
| `ARTEMIS_WEB_VIDEO_ENABLED` | `true` | 是否录制浏览器视频 |
| `ARTEMIS_WEB_CLOSE_TIMEOUT_SECONDS` | `8` | 浏览器关闭各步骤超时 |
| `ARTEMIS_WEB_CLI_FORCE_EXIT` | `true` | CLI 写完报告后强制退出 |

## 自定义 JS 提取器

| 变量 | 默认值 | 说明 |
|---|---|---|
| `ARTEMIS_WEB_CUSTOM_JS_ENABLED` | `false` | 启用自定义 JS 提取器 |
| `ARTEMIS_WEB_CUSTOM_JS_DIR` | `./filters` | 存放 `custom_extractor.js` 的目录 |
| `ARTEMIS_WEB_MAX_INTERACTIVE_ELEMENTS` | `150` | 交互元素配额 |
| `ARTEMIS_WEB_MAX_TEXT_ELEMENTS` | `100` | 文本元素配额 |

## 目录与日志

| 变量 | 默认值 | 说明 |
|---|---|---|
| `ARTEMIS_WEB_TRACES_DIR` | `./traces` | trace 输出根目录 |
| `ARTEMIS_WEB_LOG_DIR` | `./logs` | 日志目录 |
| `ARTEMIS_WEB_LOG_LEVEL` | `INFO` | 日志级别 |

相对目录统一解析到项目根目录。
