# 视觉模式与 OCR

[English](../../user-guide/vision-and-ocr.md) | 简体中文

[返回文档首页](../README.md)

## 视觉模式

```dotenv
ARTEMIS_WEB_VISION_MODE=off
```

| 值 | 行为 |
|---|---|
| `off` | 仅文本与元素列表（默认） |
| `always` | 每一步都附带当前截图 |
| `on_demand` | 按需附带截图 |

`on_demand` 在以下情况附带截图：

- 上一步错误为 `covered`、`not_found` 或 `stale_ref`
- 上一步动作是 `screenshot`
- 页面包含 canvas
- 存在弹窗但元素列表中没有“关闭”控件
- 可用交互元素少于 3 个

附带截图时，提示词会要求模型优先使用元素 ref，只有目标不在元素列表时才使用
`click_xy`。坐标基于当前视口，点击前会做越界校验。

`screenshot` 动作只用于保存截图留痕，不会把图片返回给模型。

## OCR 动作

### ocr

```json
{"action": "ocr", "ref": "e5", "reason": "读取图片文字"}
```

对目标元素（或 `selector` / `xpath`）截图并发送给 OCR 模型，提示词为通用文字提取。

### solve_captcha

```json
{"action": "solve_captcha", "input_ref": "e3", "image_ref": "e5"}
```

识别输入框旁的验证码图片，校验结果格式后填入输入框。`image_ref` 可选，省略时
会在 `input_ref` 附近查找图片。

## OCR 模型配置

配置了 `OCR_MODEL`、`OCR_BASE_URL` 或 `OCR_API_KEY` 时使用独立 OCR 模型；
否则复用主任务模型（要求支持图片输入）。

使用 `LLM_CHANNEL=opencode_go` 时，走共用 `OPENAI_*` 网关的 OCR（复用任务
模型，或显式 `OCR_*` 且 `OCR_BASE_URL` 留空/指向 `OPENAI_BASE_URL`）会共享
任务的 `x-opencode-session` 会话标头；若 `OCR_BASE_URL` 指向其它独立供应商，
则按独立 OCR 配置处理，不附加 OpenCode Go 会话标头。`LLM_CHANNEL` 只控制该
渠道行为，两个渠道共用同一套 `OPENAI_*` 配置。

```dotenv
OCR_MODEL=your-vision-model
OCR_BASE_URL=https://your-openai-compatible-endpoint/v1
OCR_API_KEY=your-api-key
OCR_TEMPERATURE=0.0
ARTEMIS_WEB_OCR_TIMEOUT_SECONDS=30
```

OCR 失败返回 `ocr_error`；引擎不会猜测验证码，也不会自动切换人工接管。
需要时由模型调用 `request_human`。
