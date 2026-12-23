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

## Common Options

| Variable | Default | Description |
|---|---|---|
| `BROWSER_HEADLESS` | `true` | Run headless by default; `--headed` overrides per task |
| `BROWSER_ENGINE` | `chromium` | `chromium` / `firefox` / `webkit` |
| `BROWSER_TIMEOUT_MS` | `30000` | Default Playwright action timeout |
| `TASK_TIMEOUT_SECONDS` | `600` | Total task timeout |
| `TASK_MAX_STEPS` | `0` | Step limit; `0` means unlimited |
| `ARTEMIS_WEB_STAGNATION_STEPS` | `3` | Stop after N steps with no page/scroll/action change; `0` disables |
| `ARTEMIS_WEB_FINISH_CHECK` | `true` | Verify `finish(success)` with an independent model call |
| `ARTEMIS_WEB_TASK_MEMORY` | `true` | Task field memory and duplicate-fill skip |
| `ARTEMIS_WEB_BLOCK_PAGE_DETECTION` | `true` | Fast-fail on detected anti-bot pages |
| `ARTEMIS_WEB_VISION_MODE` | `off` | `off` / `always` / `on_demand` |
| `ARTEMIS_WEB_CUSTOM_JS_ENABLED` | `false` | Enable custom JS element extractor |
| `ARTEMIS_WEB_CUSTOM_JS_DIR` | `./filters` | Directory containing `custom_extractor.js` |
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
