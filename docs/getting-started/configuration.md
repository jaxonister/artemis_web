# Configuration

English | [简体中文](../zh-CN/getting-started/configuration.md)

[Back to documentation index](../README.md)

ARTEMIS Web reads configuration from `.env` in the project root and from
environment variables. Environment variable names are case-sensitive. Relative
directories are resolved against the project root.

## Minimal Configuration

```dotenv
OPENAI_API_KEY=your-api-key
OPENAI_BASE_URL=https://your-openai-compatible-endpoint/v1
OPENAI_MODEL=your-model
```

## LLM Channels

`LLM_CHANNEL` defaults to `openai`, which keeps the existing `OPENAI_*`
configuration and adds no extra request headers.

Both channels share `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_MODEL`, and
`OPENAI_TEMPERATURE`. To use OpenCode Go, only switch the channel and fill the
OpenCode Go gateway URL/model into `OPENAI_*`:

```dotenv
LLM_CHANNEL=opencode_go
OPENAI_API_KEY=your-opencode-go-key
OPENAI_BASE_URL=https://opencode.ai/inference/go/openai/v1
OPENAI_MODEL=your-model
OPENAI_TEMPERATURE=0.0
```

`LLM_CHANNEL` only controls channel behavior: the `opencode_go` channel
automatically sends `x-opencode-session` on every model request, while the
`openai` channel does not add that header. The header value is a UUID v4
generated per task, reused throughout that task (main loop, finish checker,
vision fallback, and OCR), and different for each task. An invalid
`LLM_CHANNEL`, or a missing shared `OPENAI_API_KEY`/`OPENAI_MODEL` under
`opencode_go`, fails fast with a clear configuration error. Task `status.json`
records `llm_channel`, `llm_model`, and `llm_session_id`. See
[Environment Variables](../reference/environment-variables.md) for details.

## Common Options

| Variable | Default | Description |
|---|---|---|
| `BROWSER_HEADLESS` | `true` | Run headless by default; `--headed` overrides per task |
| `BROWSER_ENGINE` | `chromium` | `chromium` / `firefox` / `webkit` |
| `BROWSER_TIMEOUT_MS` | `30000` | Default Playwright action timeout |
| `ARTEMIS_WEB_ACTION_TIMEOUT_MS` | `10000` | Default action timeout (ms) for element clicks/inputs; input actions retry once after timeout when still attached |
| `TASK_TIMEOUT_SECONDS` | `600` | Total task timeout |
| `ARTEMIS_WEB_STEP_TIMEOUT_SECONDS` | `120` | Per-step total timeout (snapshot + model + action + screenshot) |
| `TASK_MAX_STEPS` | `0` | Step limit; `0` means unlimited |
| `ARTEMIS_WEB_STAGNATION_STEPS` | `8` | Stop after N steps with an unchanged page-state fingerprint; `0` disables |
| `ARTEMIS_WEB_FINISH_CHECK` | `true` | Verify `finish(success)` with an independent model call |
| `ARTEMIS_WEB_TASK_MEMORY` | `true` | Task field memory and duplicate-fill skip |
| `ARTEMIS_WEB_BLOCK_PAGE_DETECTION` | `true` | Fast-fail on detected anti-bot pages |
| `ARTEMIS_WEB_VISION_MODE` | `off` | `off` / `always` / `on_demand` |
| `ARTEMIS_WEB_CUSTOM_JS_ENABLED` | `false` | Enable custom JS element extractor |
| `ARTEMIS_WEB_CUSTOM_JS_DIR` | `./filters` | Directory containing `custom_extractor.js` |
| `ARTEMIS_WEB_CUSTOM_JS_EMPTY_TIMEOUT_SECONDS` | `12` | Polling timeout when custom JS returns an empty array on non-`about:` pages |
| `ARTEMIS_WEB_CUSTOM_JS_FALLBACK_TO_BUILTIN` | `true` | Fall back to the built-in extractor after the empty-result timeout; set `false` to fail |
| `ARTEMIS_WEB_MAX_FRAMES` | `20` | Maximum frames collected per snapshot |
| `ARTEMIS_WEB_MAX_FRAME_DEPTH` | `3` | Maximum iframe nesting depth collected |
| `ARTEMIS_WEB_TRACE_MODE` | `actions` | `full` / `actions` / `off` |
| `ARTEMIS_WEB_VIDEO_ENABLED` | `true` | Record browser video |
| `ARTEMIS_WEB_HIGHLIGHT_TARGET` | `true` | Draw a red box on operated elements in screenshots |

See [Environment Variables](../reference/environment-variables.md) for the full
list.

## OCR Configuration

When `OCR_MODEL`, `OCR_BASE_URL`, or `OCR_API_KEY` is set, OCR uses a dedicated
model. Otherwise it reuses the main task model, which must support image input.

```dotenv
OCR_MODEL=your-vision-model
OCR_BASE_URL=https://your-openai-compatible-endpoint/v1
OCR_API_KEY=your-api-key
```

## Custom JS Extractor

```dotenv
ARTEMIS_WEB_CUSTOM_JS_ENABLED=true
ARTEMIS_WEB_CUSTOM_JS_DIR=./filters
```

The engine reads `<ARTEMIS_WEB_CUSTOM_JS_DIR>/custom_extractor.js` on each
snapshot. See [Custom JS Extractor](../user-guide/custom-js.md).

## MCP Server

The MCP Server reads its own `env` block from the IDE configuration or `.env`.
Restart the MCP Server after changing configuration.

## Security

- Keep `.env` out of version control.
- Do not put real keys in issues, logs, traces, or screenshots.
- Password and sensitive form values are masked in prompts and reports where
  supported.
