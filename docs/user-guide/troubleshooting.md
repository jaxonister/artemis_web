# Troubleshooting

English | [简体中文](../zh-CN/user-guide/troubleshooting.md)

[Back to documentation index](../README.md)

## Environment Check Fails

Run:

```bash
artemis-web diagnose
```

Common fixes:

- Browser missing: `artemis-web install-browser`
- Wrong Python version: use Python 3.11+
- API key missing: set `OPENAI_API_KEY` in `.env` or the MCP `env` block
- Trace directory not writable: check `ARTEMIS_WEB_TRACES_DIR`

## Model Authentication or Quota Errors

Check `OPENAI_API_KEY`, `OPENAI_BASE_URL`, and `OPENAI_MODEL`. If using MCP,
restart or reload the MCP Server after editing configuration.

## Task Stops with `no_progress`

Inspect the last steps:

```bash
artemis-web inspect <task_id>
```

No-progress detection compares a page-state fingerprint: URL, title, alerts,
scroll position, and an element/value summary (role, tag, name, value,
checked, visibility, enabled). It does not include the action itself, so
varying actions cannot bypass the guard; after 8 consecutive unchanged states
(`ARTEMIS_WEB_STAGNATION_STEPS`) the task fails with `no_progress`. Page
error/warning text is included in step feedback and the failure summary. The
check is based on the next observation after each action: when an action does
change the page, observing the new state in the next step resets the
consecutive no-progress counter. Other
early stops: 3 consecutive failures of the same untargeted action fail with
`repeated_action`, and 15 consecutive untargeted keyboard actions (such as
`press_key` without `ref`) fail with `input_loop`. Increase
`ARTEMIS_WEB_STAGNATION_STEPS` or set it to `0` if needed.

Step feedback also includes field-level form validation messages after a
submit/save click that does not navigate (for example
`页面校验失败：phone_pro_input - ...`), so fix the reported field instead of
repeating the click. For collapsed detail sections that only show a section
heading or summary field, the system prompt guides clicking the related heading
or add button to expand the section first, and Select2/custom dropdowns should
be operated with `choose` or the internal search input rather than repeated
attribute reads.

## CAPTCHA or Manual Confirmation

Use headed mode with takeover:

```bash
artemis-web run "..." --headed --takeover
```

The CLI prompts you to complete the manual step and press Enter. With MCP, poll
until `waiting_for_human`, then call `web_resume_task`.

## Custom JS Extractor Does Not Apply

- Set `ARTEMIS_WEB_CUSTOM_JS_ENABLED=true`
- Ensure `<ARTEMIS_WEB_CUSTOM_JS_DIR>/custom_extractor.js` exists
- Run `artemis-web extract <url>` and check extraction mode and element count
- Check logs for dropped invisible or ambiguous elements

## Task Timeout or Stuck Step

`TASK_TIMEOUT_SECONDS` defaults to 600 seconds, and
`ARTEMIS_WEB_STEP_TIMEOUT_SECONDS` defaults to 120 seconds for the whole step
(snapshot + model call + action + screenshot). `TaskRegistry` also enforces a
hard timeout with a 15-second cleanup grace period. A single-step timeout fails
with `step_timeout`; a task timeout fails with `timeout`. Existing steps, final
status, and reports are still written. Check step timings in `trace.json` or
the HTML report.

## Consecutive Action Parse Failures

Malformed model actions are retried with concise Chinese error hints. Five
consecutive parse failures, or three consecutive failures of the same error
category, trip the circuit breaker with `action_parse_circuit_open`.
`status.json` stores `parse_failure_stats` and `last_raw_output` for diagnosis.

## Graceful Stop

`SIGTERM`/`SIGINT` to the CLI (or `web_stop_task`/`registry.stop`) cancels the
running task gracefully: current status, completed steps, and
`report.html`/`report.md`/`report.json` are written before exiting.

Cleanup order is fixed: transcript/step records are completed first, then the
browser driver is closed (including context close, video finalization, and the
`videos.json` manifest), then the terminal status is written, and finally the
report is generated. The terminal status is never exposed before the driver
finishes closing; after observing a terminal status the CLI still waits for the
`TaskRegistry` task to finish and confirms the report exists before deciding
whether to force-exit. `TaskRegistry` is the sole writer of the final report;
the CLI only regenerates it when files are missing.

## Browser Shutdown or Hanging CLI

Each driver shutdown step is protected by
`ARTEMIS_WEB_CLOSE_TIMEOUT_SECONDS` (default 8 seconds), and `TaskRegistry`
applies an overall shutdown fallback timeout. A failed or timed-out shutdown
logs a warning and still writes the terminal status and report without hanging
the task. If the browser context did not close cleanly, video recording may be
incomplete: a warning is logged and the video manifest is skipped; missing or
zero-byte video files are also skipped and never referenced by the report. By
default the CLI force-exits only after task cleanup and the report are complete
(`ARTEMIS_WEB_CLI_FORCE_EXIT=true`).

## Anti-Bot Page Detected

If an anti-bot/security verification page is detected, the task fails with
`anti_bot_blocked` without calling the model. Handle verification manually with
a headed browser if appropriate for your workflow.
