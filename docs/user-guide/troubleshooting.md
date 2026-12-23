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

No-progress detection compares URL, title, alerts, action key, and page/container
scroll position. Legitimate scrolling does not trigger it, but repeated actions
that do not change page state still stop the task. Increase
`ARTEMIS_WEB_STAGNATION_STEPS` or set it to `0` if needed.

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

`TASK_TIMEOUT_SECONDS` defaults to 600 seconds. `TaskRegistry` also enforces a
hard timeout with a 5-second cleanup grace period. Check the step timings in
`trace.json` or the HTML report.

## Browser Shutdown or Hanging CLI

The driver closes each step with a timeout controlled by
`ARTEMIS_WEB_CLOSE_TIMEOUT_SECONDS` (default 8 seconds). By default the CLI
force-exits after writing the report (`ARTEMIS_WEB_CLI_FORCE_EXIT=true`).

## Anti-Bot Page Detected

If an anti-bot/security verification page is detected, the task fails with
`anti_bot_blocked` without calling the model. Handle verification manually with
a headed browser if appropriate for your workflow.
