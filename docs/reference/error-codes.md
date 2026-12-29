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
| `ambiguous` | Locator matched multiple indistinguishable elements and no strategy could uniquely disambiguate them |
| `covered` | Target click was covered; the driver first tries the nearest label/associated checkbox/radio/switch control and native/force fallbacks, and repeated covered clicks add alternative suggestions |
| `stale_ref` | `ref` is not in the current snapshot, or the target became detached during an input action; refresh the snapshot and retry |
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
| `step_timeout` | A single step exceeded `ARTEMIS_WEB_STEP_TIMEOUT_SECONDS` |
| `no_progress` | Page state fingerprint (URL, title, scroll position, alerts, elements/value summary) unchanged for N steps; failure summary includes page error/warning text when present |
| `repeated_action` | Same target action repeated too many times without target state change, or the same untargeted action failing repeatedly |
| `input_loop` | Consecutive untargeted keyboard inputs (such as `press_key` without `ref`) reached the 15-step threshold |
| `llm_parse_error` | Model output could not be parsed after retries |
| `action_parse_circuit_open` | Consecutive action parse failures tripped the circuit breaker (5 total or 3 of the same error category); see `parse_failure_stats` and `last_raw_output` in `status.json` |
| `llm_error` | Model request failed |
| `finish_unverified` | `finish(success)` rejected repeatedly by completion check |
| `finish_check_unavailable` | Completion check infrastructure failed repeatedly (timeout/network); distinct from `step_timeout` |
| `human_handoff_headless` | Human takeover requested in headless mode |
| `human_handoff_timeout` | Human takeover timed out |
| `custom_js_error` | Custom JS extractor configuration or execution error |
| `anti_bot_blocked` | Anti-bot page detected (including block pages detected after a snapshot context-destroyed failure) |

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
