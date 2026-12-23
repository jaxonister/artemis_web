# Human Takeover

English | [简体中文](../zh-CN/user-guide/human-takeover.md)

[Back to documentation index](../README.md)

Human takeover pauses a task so a person can handle CAPTCHA, SMS, QR-code
scanning, or other manual steps, then continues in place.

## Triggering Takeover

The model requests takeover with the `request_human` action:

```json
{"action": "request_human", "message": "请完成短信验证码"}
```

Whether a task pauses is decided by the model based on the user's goal; the
engine does not maintain a fixed keyword list.

## Requirements

- The browser must be headed. With a headless browser, `request_human` fails
  immediately with a message to use `--takeover`.
- CLI:

```bash
artemis-web run "Open https://example.com and log in" --takeover
```

`--takeover` allows takeover and forces headed mode.

## CLI Flow

1. Task status becomes `waiting_for_human`.
2. The CLI prints the request message.
3. Complete the manual step in the browser window.
4. Press Enter in the terminal; the task continues from the current page.

If no handler is injected, the engine raises `HumanHandoffRequired` for the
caller to handle.

## MCP Flow

1. `web_run_task` starts a task; use `human_takeover: true` to allow takeover.
2. Poll `web_get_task_status` until status is `waiting_for_human`.
3. Complete the manual step in the browser.
4. Call `web_resume_task(task_id)`.

Across processes, resume works by writing a `resume.flag` in the task directory.

## Timeout

The default human wait timeout is 300 seconds. When it expires, the task fails
with `human_handoff_timeout`.
