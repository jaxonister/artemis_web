# 环境变量

[English](../../reference/environment-variables.md) | 简体中文

[返回文档首页](../README.md)

配置通过 `pydantic-settings` 从项目根目录 `.env` 与环境变量加载，变量名大小写
敏感。

## 模型

| 变量 | 默认值 | 说明 |
|---|---|---|
| `LLM_CHANNEL` | `openai` | LLM 渠道：`openai` / `opencode_go`；只控制渠道行为，非法值在配置阶段报错 |
| `OPENAI_API_KEY` | 空 | OpenAI 兼容接口密钥（`SecretStr`），两个渠道共用 |
| `OPENAI_BASE_URL` | 空 | OpenAI 兼容接口地址，两个渠道共用 |
| `OPENAI_MODEL` | `gpt-4o-mini` | 模型名称，两个渠道共用 |
| `OPENAI_TEMPERATURE` | `0.0` | 采样温度，两个渠道共用 |
| `OCR_MODEL` | 空 | OCR 模型；留空复用任务模型 |
| `OCR_BASE_URL` | 空 | OCR 接口地址；留空复用 `OPENAI_BASE_URL` |
| `OCR_API_KEY` | 空 | OCR 密钥；留空复用 `OPENAI_API_KEY` |
| `OCR_TEMPERATURE` | `0.0` | OCR 采样温度 |
| `ARTEMIS_WEB_OCR_TIMEOUT_SECONDS` | `30` | OCR 请求超时 |

### 渠道与 `x-opencode-session`

- `LLM_CHANNEL=openai` 为默认值，完全保持现有 `OPENAI_*` 行为，不添加额外请求头。
- `LLM_CHANNEL=opencode_go` 共用同一套 `OPENAI_*` 配置（将 OpenCode Go 的网关
  地址/模型填入 `OPENAI_BASE_URL`/`OPENAI_MODEL`），仅渠道行为不同；缺少共用
  API Key 或模型时会给出清晰报错。
- `LLM_CHANNEL` 只控制是否发送 `x-opencode-session`。`opencode_go` 渠道的所有
  模型请求（主循环、视觉回退重试、完成校验，以及走网关的 OCR）都会携带
  `x-opencode-session`。其值为每个任务自动生成的 UUID v4，同一任务内固定，
  不同任务之间不同；一次 CLI `run` 任务或一次 MCP `web_run_task` 调用即一个
  会话。
- `OCR_*` 留空时复用任务模型与同一会话。显式配置 `OCR_*` 且 `OCR_BASE_URL`
  指向共用的 `OPENAI_BASE_URL` 网关（或留空）时，OCR 继续携带同一任务会话
  标头；若 `OCR_BASE_URL` 指向其它独立供应商，则按该供应商配置创建客户端，
  不附加 OpenCode Go 会话标头。
- 任务 `status.json` 记录非密钥可观测字段 `llm_channel`、`llm_model`、
  `llm_session_id`；API Key 与完整请求头不会写入日志。

## 浏览器

| 变量 | 默认值 | 说明 |
|---|---|---|
| `BROWSER_ENGINE` | `chromium` | `chromium` / `firefox` / `webkit` |
| `BROWSER_HEADLESS` | `true` | 默认无头模式 |
| `BROWSER_TIMEOUT_MS` | `30000` | Playwright 动作超时 |
| `ARTEMIS_WEB_ACTION_TIMEOUT_MS` | `10000` | 驱动元素动作（点击/输入等）超时毫秒数；输入动作超时后若元素仍 attached 会重试一次 |
| `BROWSER_VIEWPORT_WIDTH` | `1280` | 启动视口宽度 |
| `BROWSER_VIEWPORT_HEIGHT` | `800` | 启动视口高度 |
| `ARTEMIS_WEB_STORAGE_STATE` | 空 | 启动时加载登录态 `storage_state` JSON；文件不存在会报错 |
| `ARTEMIS_WEB_SAVE_STORAGE_STATE` | 空 | 关闭浏览器前保存上下文 `storage_state` JSON |
| `ARTEMIS_WEB_DOWNLOAD_DIR` | `./downloads` | 没有任务目录时的默认下载目录 |
| `ARTEMIS_WEB_AUTO_SWITCH_NEW_PAGE` | `true` | 新标签页加载完成后自动切换；活动弹窗自行关闭时回退到 opener 或最近可用页面 |
| `ARTEMIS_WEB_MAX_ALERTS_PER_FRAME` | `6` | 每个 frame 保留的提示条数 |
| `ARTEMIS_WEB_MAX_FRAMES` | `20` | 单次快照最多收集的 frame 数量 |
| `ARTEMIS_WEB_MAX_FRAME_DEPTH` | `3` | 单次快照最多收集的 iframe 嵌套深度 |

`storage_state` 文件可能包含 cookie 与 localStorage 登录凭证，不要打印或提交
到仓库，请将保存路径加入 `.gitignore`。CLI `run` 支持 `--storage-state` 与
`--save-storage-state`；MCP `web_run_task` 同步支持同名可选参数。

## 任务执行

| 变量 | 默认值 | 说明 |
|---|---|---|
| `TASK_MAX_STEPS` | `0` | 最大步数；`0` 不限制 |
| `TASK_TIMEOUT_SECONDS` | `600` | 任务总超时 |
| `ARTEMIS_WEB_STEP_TIMEOUT_SECONDS` | `120` | 单步整体超时（快照 + 模型调用 + 动作 + 截图，秒）；动作自带 `timeout_ms` 仍生效 |
| `ALLOW_EVAL_JS` | `false` | 是否允许 `eval_js` 动作 |
| `ARTEMIS_WEB_FEEDBACK_TIMEOUT_MS` | `3000` | 提交后反馈等待 |
| `ARTEMIS_WEB_CLICK_FEEDBACK_TIMEOUT_MS` | `800` | 普通点击反馈等待 |
| `ARTEMIS_WEB_STAGNATION_STEPS` | `8` | 无进展页面状态指纹阈值（URL/标题/提示/滚动/元素值摘要）；`0` 关闭 |
| `ARTEMIS_WEB_FINISH_CHECK` | `true` | 校验 `finish(success)` |
| `ARTEMIS_WEB_FINISH_CHECK_TIMEOUT_SECONDS` | `180` | `finish(success)` 完成校验独立超时（秒），不受普通单步超时限制，仍受任务剩余时间约束 |
| `ARTEMIS_WEB_TASK_MEMORY` | `true` | 任务记忆与重复填写跳过 |
| `ARTEMIS_WEB_BLOCK_PAGE_DETECTION` | `true` | 反爬页面快速失败 |
| `ARTEMIS_WEB_AUTO_DISMISS_OVERLAYS` | `false` | 导航/刷新后自动关闭非表单弹窗 |
| `ARTEMIS_WEB_VISION_MODE` | `off` | `off` / `always` / `on_demand` |
| `ARTEMIS_WEB_HIGHLIGHT_TARGET` | `true` | 截图标注操作元素红框 |
| `ARTEMIS_WEB_TRACE_MODE` | `actions` | `full` / `actions` / `off` |
| `ARTEMIS_WEB_VIDEO_ENABLED` | `true` | 是否录制浏览器视频 |
| `ARTEMIS_WEB_CLOSE_TIMEOUT_SECONDS` | `8` | 浏览器关闭各步骤超时（总关闭另按倍数兜底超时） |
| `ARTEMIS_WEB_CLI_FORCE_EXIT` | `true` | CLI 在任务收尾与报告完成后强制退出 |

## 自定义 JS 提取器

| 变量 | 默认值 | 说明 |
|---|---|---|
| `ARTEMIS_WEB_CUSTOM_JS_ENABLED` | `false` | 启用自定义 JS 提取器 |
| `ARTEMIS_WEB_CUSTOM_JS_DIR` | `./filters` | 存放 `custom_extractor.js` 的目录 |
| `ARTEMIS_WEB_CUSTOM_JS_EMPTY_TIMEOUT_SECONDS` | `12` | 非 `about:` 页面 custom JS 返回空数组时的轮询等待超时（秒）；`about:` 初始页仍立即返回 |
| `ARTEMIS_WEB_CUSTOM_JS_FALLBACK_TO_BUILTIN` | `true` | custom JS 超时后仍返回 `empty_result` 时是否降级到内置 `DomExtractor`；降级会记录 warning，并写入 `extraction_mode=builtin` 与 `extraction_warning`；设为 `false` 时以 `custom_js_error` 失败 |
| `ARTEMIS_WEB_MAX_INTERACTIVE_ELEMENTS` | `150` | 交互元素配额 |
| `ARTEMIS_WEB_MAX_TEXT_ELEMENTS` | `100` | 文本元素配额 |

## 目录与日志

| 变量 | 默认值 | 说明 |
|---|---|---|
| `ARTEMIS_WEB_TRACES_DIR` | `./traces` | trace 输出根目录 |
| `ARTEMIS_WEB_LOG_DIR` | `./logs` | 日志目录 |
| `ARTEMIS_WEB_LOG_LEVEL` | `INFO` | 日志级别 |

相对目录统一解析到项目根目录。
