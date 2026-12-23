# Environment Variables

English | [简体中文](../zh-CN/reference/environment-variables.md)

[Back to documentation index](../README.md)

Settings are loaded with `pydantic-settings` from `.env` in the project root and
from environment variables. Names are case-sensitive.

## Model

| Variable | Default | Description |
|---|---|---|
| `OPENAI_API_KEY` | empty | OpenAI-compatible API key (`SecretStr`) |
| `OPENAI_BASE_URL` | empty | OpenAI-compatible base URL |
| `OPENAI_MODEL` | `gpt-4o-mini` | Model name |
| `OPENAI_TEMPERATURE` | `0.0` | Sampling temperature |
| `OCR_MODEL` | empty | OCR model; empty reuses the task model |
| `OCR_BASE_URL` | empty | OCR base URL; falls back to `OPENAI_BASE_URL` |
| `OCR_API_KEY` | empty | OCR API key; falls back to `OPENAI_API_KEY` |
| `OCR_TEMPERATURE` | `0.0` | OCR sampling temperature |
| `ARTEMIS_WEB_OCR_TIMEOUT_SECONDS` | `30` | OCR request timeout |

## Browser

| Variable | Default | Description |
|---|---|---|
| `BROWSER_ENGINE` | `chromium` | `chromium` / `firefox` / `webkit` |
| `BROWSER_HEADLESS` | `true` | Default headless mode |
| `BROWSER_TIMEOUT_MS` | `30000` | Playwright action timeout |
| `ARTEMIS_WEB_AUTO_SWITCH_NEW_PAGE` | `true` | Switch to new tabs after load |
| `ARTEMIS_WEB_MAX_ALERTS_PER_FRAME` | `6` | Alerts retained per frame |

## Task Execution

| Variable | Default | Description |
|---|---|---|
| `TASK_MAX_STEPS` | `0` | Step limit; `0` means unlimited |
| `TASK_TIMEOUT_SECONDS` | `600` | Total task timeout |
| `ALLOW_EVAL_JS` | `false` | Allow `eval_js` action |
| `ARTEMIS_WEB_FEEDBACK_TIMEOUT_MS` | `3000` | Post-submit feedback wait |
| `ARTEMIS_WEB_CLICK_FEEDBACK_TIMEOUT_MS` | `800` | Normal click feedback wait |
| `ARTEMIS_WEB_STAGNATION_STEPS` | `3` | No-progress threshold; `0` disables |
| `ARTEMIS_WEB_FINISH_CHECK` | `true` | Verify `finish(success)` |
| `ARTEMIS_WEB_TASK_MEMORY` | `true` | Task memory and duplicate-fill skip |
| `ARTEMIS_WEB_BLOCK_PAGE_DETECTION` | `true` | Anti-bot page fast-fail |
| `ARTEMIS_WEB_AUTO_DISMISS_OVERLAYS` | `false` | Dismiss non-form overlays after navigation/reload |
| `ARTEMIS_WEB_VISION_MODE` | `off` | `off` / `always` / `on_demand` |
| `ARTEMIS_WEB_HIGHLIGHT_TARGET` | `true` | Draw red box on operated elements |
| `ARTEMIS_WEB_TRACE_MODE` | `actions` | `full` / `actions` / `off` |
| `ARTEMIS_WEB_VIDEO_ENABLED` | `true` | Record browser video |
| `ARTEMIS_WEB_CLOSE_TIMEOUT_SECONDS` | `8` | Timeout for each browser shutdown step |
| `ARTEMIS_WEB_CLI_FORCE_EXIT` | `true` | Force exit after CLI report output |

## Custom JS Extractor

| Variable | Default | Description |
|---|---|---|
| `ARTEMIS_WEB_CUSTOM_JS_ENABLED` | `false` | Enable custom JS extractor |
| `ARTEMIS_WEB_CUSTOM_JS_DIR` | `./filters` | Directory containing `custom_extractor.js` |
| `ARTEMIS_WEB_MAX_INTERACTIVE_ELEMENTS` | `150` | Interactive element quota |
| `ARTEMIS_WEB_MAX_TEXT_ELEMENTS` | `100` | Text element quota |

## Paths and Logging

| Variable | Default | Description |
|---|---|---|
| `ARTEMIS_WEB_TRACES_DIR` | `./traces` | Trace output root |
| `ARTEMIS_WEB_LOG_DIR` | `./logs` | Log directory |
| `ARTEMIS_WEB_LOG_LEVEL` | `INFO` | Log level |

Relative directories resolve against the project root.
