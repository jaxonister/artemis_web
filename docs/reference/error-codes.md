# Error Codes

English | [简体中文](../zh-CN/reference/error-codes.md)

[Back to documentation index](../README.md)

## Action Error Types

`ErrorType` values appear in step failure messages as
`失败[<error_type>]：...`.

| Error type | Meaning |
|---|---|
| `not_found` | Locator did not find the target |
| `not_visible` | Target exists but is not visible |
| `disabled` | Target is disabled |
| `ambiguous` | Locator matched multiple indistinguishable elements |
| `covered` | Target click was covered by an overlay |
| `stale_ref` | `ref` is not in the current snapshot |
| `timeout` | Operation exceeded its timeout |
| `navigation_error` | Navigation failed |
| `custom_js_error` | Custom JS extractor failed |
| `ocr_error` | OCR failed or returned invalid result |
| `anti_bot_blocked` | Anti-bot/security verification page detected |
| `llm_error` | Model request failed |
| `unknown` | Other action error |

## Task Error Values

`RunResult.error` / `status.json.error` may contain:

| Error | Meaning |
|---|---|
| `max_steps` | Reached configured step limit |
| `timeout` | Task exceeded `TASK_TIMEOUT_SECONDS` |
| `no_progress` | No page, scroll, alert, or action progress for N steps |
| `repeated_action` | Same target action repeated too many times |
| `llm_parse_error` | Model output could not be parsed after retries |
| `llm_error` | Model request failed |
| `finish_unverified` | `finish(success)` rejected repeatedly by completion check |
| `human_handoff_headless` | Human takeover requested in headless mode |
| `human_handoff_timeout` | Human takeover timed out |
| `custom_js_error` | Custom JS extractor configuration or execution error |
| `anti_bot_blocked` | Anti-bot page detected |

## MCP Tool Error Codes

MCP tools return `{"error": "...", "code": "..."}` with codes such as:

- `task_not_found`
- `task_not_running`
- `step_not_found`
- `file_exists`
- `run_task_failed`
- `generate_failed`

## CLI Exit Codes

- `0`: success
- `1`: task failed/stopped or predictable command error
- `generate --verify`: pytest exit code when verification fails
