# Vision and OCR

English | [简体中文](../zh-CN/user-guide/vision-and-ocr.md)

[Back to documentation index](../README.md)

## Vision Mode

```dotenv
ARTEMIS_WEB_VISION_MODE=off
```

| Value | Behavior |
|---|---|
| `off` | Text and element list only (default) |
| `always` | Attach the current screenshot to every step |
| `on_demand` | Attach a screenshot when needed |

`on_demand` attaches a screenshot when:

- the previous error was `covered`, `not_found`, or `stale_ref`
- the previous action was `screenshot`
- the page contains a canvas
- a dialog exists without a visible close control
- fewer than three interactive elements are available

When an image is attached, the prompt tells the model to prefer element refs
and use `click_xy` only when the target is missing from the element list.
Coordinates are viewport coordinates and are bounds-checked before clicking.

The `screenshot` action only saves a file for evidence; it does not return the
image to the model.

## OCR Actions

### ocr

```json
{"action": "ocr", "ref": "e5", "reason": "read text from image"}
```

Captures the target element (or `selector` / `xpath`) and sends it to the OCR
model. The prompt is a general text extraction request.

### solve_captcha

```json
{"action": "solve_captcha", "input_ref": "e3", "image_ref": "e5"}
```

Finds the image next to the input, extracts text, validates that it looks like
a CAPTCHA answer, and fills the input. `image_ref` is optional; when omitted,
the engine searches near `input_ref`.

## OCR Model Configuration

If `OCR_MODEL`, `OCR_BASE_URL`, or `OCR_API_KEY` is set, OCR uses that dedicated
model. Otherwise it reuses the main task model, which must support image input.

With `LLM_CHANNEL=opencode_go`, OCR that uses the shared `OPENAI_*` gateway
(either the task model or explicit `OCR_*` values whose `OCR_BASE_URL` is
empty or points to `OPENAI_BASE_URL`) shares the task's `x-opencode-session`
header. An explicit `OCR_BASE_URL` pointing to another provider is treated as
an independent OCR provider without an OpenCode Go session header. Note that
`LLM_CHANNEL` only controls this channel behavior; both channels share the
same `OPENAI_*` settings.

```dotenv
OCR_MODEL=your-vision-model
OCR_BASE_URL=https://your-openai-compatible-endpoint/v1
OCR_API_KEY=your-api-key
OCR_TEMPERATURE=0.0
ARTEMIS_WEB_OCR_TIMEOUT_SECONDS=30
```

OCR failures return `ocr_error`; the engine does not guess CAPTCHA text or
automatically switch to human takeover. Use `request_human` when needed.
