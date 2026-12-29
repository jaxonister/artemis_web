# Environment Variables

English | [简体中文](../zh-CN/reference/environment-variables.md)

[Back to documentation index](../README.md)

Settings are loaded with `pydantic-settings` from `.env` in the project root and
from environment variables. Names are case-sensitive.

## Model

| Variable | Default | Description |
|---|---|---|
| `LLM_CHANNEL` | `openai` | LLM channel: `openai` / `opencode_go`; only controls channel behavior; invalid values fail at config load |
| `OPENAI_API_KEY` | empty | OpenAI-compatible API key (`SecretStr`), shared by both channels |
| `OPENAI_BASE_URL` | empty | OpenAI-compatible base URL, shared by both channels |
| `OPENAI_MODEL` | `gpt-4o-mini` | Model name, shared by both channels |
| `OPENAI_TEMPERATURE` | `0.0` | Sampling temperature, shared by both channels |
| `OCR_MODEL` | empty | OCR model; empty reuses the task model |
| `OCR_BASE_URL` | empty | OCR base URL; falls back to `OPENAI_BASE_URL` |
| `OCR_API_KEY` | empty | OCR API key; falls back to `OPENAI_API_KEY` |
| `OCR_TEMPERATURE` | `0.0` | OCR sampling temperature |
| `ARTEMIS_WEB_OCR_TIMEOUT_SECONDS` | `30` | OCR request timeout |

### Channels and `x-opencode-session`

- `LLM_CHANNEL=openai` is the default and keeps the existing `OPENAI_*`
  behavior exactly; no extra request headers are added.
- `LLM_CHANNEL=opencode_go` uses the same `OPENAI_*` configuration (fill the
  OpenCode Go gateway URL/model into `OPENAI_BASE_URL`/`OPENAI_MODEL`). Only
  the channel behavior changes: a missing shared API key or model raises a
  clear error.
- `LLM_CHANNEL` only controls whether `x-opencode-session` is sent. The
  `opencode_go` channel sends `x-opencode-session` on every model request
  (main loop, vision fallback retries, finish checker, and OCR when using the
  gateway). The value is a UUID v4 generated per task, fixed within a task,
  and different between tasks. One CLI `run` task or one MCP `web_run_task`
  call is one session.
- OCR reuses the task model and session when `OCR_*` is empty. If separate
  `OCR_*` values are set and `OCR_BASE_URL` points to the shared
  `OPENAI_BASE_URL` gateway (or is empty), OCR still carries the same task
  session header. If `OCR_BASE_URL` points to another provider, that
  provider's settings are used without an OpenCode Go session header.
- Task `status.json` records non-secret observability fields `llm_channel`,
  `llm_model`, and `llm_session_id`; API keys and headers are never logged.

## Browser

| Variable | Default | Description |
|---|---|---|
| `BROWSER_ENGINE` | `chromium` | `chromium` / `firefox` / `webkit` |
| `BROWSER_HEADLESS` | `true` | Default headless mode |
| `BROWSER_TIMEOUT_MS` | `30000` | Playwright action timeout |
| `ARTEMIS_WEB_ACTION_TIMEOUT_MS` | `10000` | Driver action timeout (ms) for clicks/inputs and other element actions; input actions retry once after a timeout when the element is still attached |
| `BROWSER_VIEWPORT_WIDTH` | `1280` | Initial viewport width |
| `BROWSER_VIEWPORT_HEIGHT` | `800` | Initial viewport height |
| `ARTEMIS_WEB_STORAGE_STATE` | empty | Load saved login state (`storage_state` JSON); missing file fails launch |
| `ARTEMIS_WEB_SAVE_STORAGE_STATE` | empty | Save context `storage_state` JSON on browser close |
| `ARTEMIS_WEB_DOWNLOAD_DIR` | `./downloads` | Default download directory when no task directory is available |
| `ARTEMIS_WEB_AUTO_SWITCH_NEW_PAGE` | `true` | Switch to new tabs after load; when the active popup closes itself the driver falls back to its opener or the most recent open page |
| `ARTEMIS_WEB_MAX_ALERTS_PER_FRAME` | `6` | Alerts retained per frame |
| `ARTEMIS_WEB_MAX_FRAMES` | `20` | Maximum frames collected in a snapshot |
| `ARTEMIS_WEB_MAX_FRAME_DEPTH` | `3` | Maximum iframe nesting depth collected |

`storage_state` files may contain cookies and localStorage credentials; never
print or commit them. Add the file path to `.gitignore`. The CLI `run` command
also accepts `--storage-state` and `--save-storage-state`; `web_run_task`
accepts the same optional paths.

## Task Execution

| Variable | Default | Description |
|---|---|---|
| `TASK_MAX_STEPS` | `0` | Step limit; `0` means unlimited |
| `TASK_TIMEOUT_SECONDS` | `600` | Total task timeout |
| `ARTEMIS_WEB_STEP_TIMEOUT_SECONDS` | `120` | Per-step total timeout (snapshot + model call + action + screenshot); action `timeout_ms` still applies |
| `ALLOW_EVAL_JS` | `false` | Allow `eval_js` action |
| `ARTEMIS_WEB_FEEDBACK_TIMEOUT_MS` | `3000` | Post-submit feedback wait |
| `ARTEMIS_WEB_CLICK_FEEDBACK_TIMEOUT_MS` | `800` | Normal click feedback wait |
| `ARTEMIS_WEB_STAGNATION_STEPS` | `8` | No-progress fingerprint threshold (URL/title/alerts/scroll/elements-value summary); `0` disables |
| `ARTEMIS_WEB_FINISH_CHECK` | `true` | Verify `finish(success)` |
| `ARTEMIS_WEB_FINISH_CHECK_TIMEOUT_SECONDS` | `180` | Dedicated timeout for the `finish(success)` completion check (not bound by the per-step timeout; still bounded by remaining task time) |
| `ARTEMIS_WEB_TASK_MEMORY` | `true` | Task memory and duplicate-fill skip |
| `ARTEMIS_WEB_BLOCK_PAGE_DETECTION` | `true` | Anti-bot page fast-fail |
| `ARTEMIS_WEB_AUTO_DISMISS_OVERLAYS` | `false` | Dismiss non-form overlays after navigation/reload |
| `ARTEMIS_WEB_VISION_MODE` | `off` | `off` / `always` / `on_demand` |
| `ARTEMIS_WEB_HIGHLIGHT_TARGET` | `true` | Draw red box on operated elements |
| `ARTEMIS_WEB_TRACE_MODE` | `actions` | `full` / `actions` / `off` |
| `ARTEMIS_WEB_VIDEO_ENABLED` | `true` | Record browser video |
| `ARTEMIS_WEB_CLOSE_TIMEOUT_SECONDS` | `8` | Timeout for each browser shutdown step (total shutdown has a separate bounded timeout) |
| `ARTEMIS_WEB_CLI_FORCE_EXIT` | `true` | Force exit after task cleanup and report output |

## Custom JS Extractor

| Variable | Default | Description |
|---|---|---|
| `ARTEMIS_WEB_CUSTOM_JS_ENABLED` | `false` | Enable custom JS extractor |
| `ARTEMIS_WEB_CUSTOM_JS_DIR` | `./filters` | Directory containing `custom_extractor.js` |
| `ARTEMIS_WEB_CUSTOM_JS_EMPTY_TIMEOUT_SECONDS` | `12` | Polling timeout (seconds) when custom JS returns an empty array on non-`about:` pages; `about:` pages still return immediately |
| `ARTEMIS_WEB_CUSTOM_JS_FALLBACK_TO_BUILTIN` | `true` | Fall back to the built-in `DomExtractor` when custom JS still returns `empty_result` after the timeout; the fallback logs a warning and records `extraction_mode=builtin` plus `extraction_warning`. Set to `false` to fail with `custom_js_error` |
| `ARTEMIS_WEB_MAX_INTERACTIVE_ELEMENTS` | `150` | Interactive element quota |
| `ARTEMIS_WEB_MAX_TEXT_ELEMENTS` | `100` | Text element quota |

## Paths and Logging

| Variable | Default | Description |
|---|---|---|
| `ARTEMIS_WEB_TRACES_DIR` | `./traces` | Trace output root |
| `ARTEMIS_WEB_LOG_DIR` | `./logs` | Log directory |
| `ARTEMIS_WEB_LOG_LEVEL` | `INFO` | Log level |

Relative directories resolve against the project root.
