# Reports and Artifacts

English | [简体中文](../zh-CN/user-guide/reports.md)

[Back to documentation index](../README.md)

Every task writes artifacts under `ARTEMIS_WEB_TRACES_DIR/<task_id>/`
(default `traces/<task_id>/`).

## Files

```text
traces/<task_id>/
├── status.json
├── trace.json
├── report.html
├── report.md
├── report.json
├── notes/output.md
├── screenshots/
├── dom/
├── steps/
└── playwright/
```

- `status.json`: task state, summary, error, timing, model, token usage, plus
  running progress (`last_action`, `last_status`, `last_message`, `last_error`)
  and parse-failure stats when applicable.
- `trace.json`: ordered step records.
- `report.html`: interactive report.
- `report.md`: Markdown report.
- `report.json`: machine-readable report.
- `notes/output.md`: task notes and evidence table.
- `screenshots/`: step screenshots; operated elements are outlined in red when
  `ARTEMIS_WEB_HIGHLIGHT_TARGET=true`.
- `dom/`: element snapshots when trace mode includes DOM data.
- `steps/`: per-step JSON records.
- `playwright/`: Playwright trace and/or video files.

Steps, DOM snapshots, screenshots, and running status are persisted
incrementally after each completed step. On task timeout or cancellation the
existing steps are flushed and the final status and `report.html` / `report.md`
/ `report.json` are still generated.

## HTML Report

Open `report.html` or run:

```bash
artemis-web report <task_id> --open
```

Features:

- Step timeline with action, target, result, timing, and alerts
- Failure filter and search
- Screenshot lightbox with previous/next navigation, keyboard arrows, Escape,
  and touch swipe
- Completion-check interception shown in amber as 「校验拦截」 with the reason
  and missing evidence, excluded from the failed filter
- Dynamic content such as step messages is HTML-escaped, so tags and quotes in
  messages render as text without breaking the page structure
- iframe metadata from `read(kind="frame")` shows a truncated `srcdoc` summary
  in `report.html`; the full content remains in `trace.json` and `report.json`
- Video playback for the active page in multi-tab tasks
- Light/dark theme and print support

## Trace Modes

```dotenv
ARTEMIS_WEB_TRACE_MODE=actions
```

| Mode | Contents |
|---|---|
| `full` | DOM snapshots, screenshots, and source data; slowest |
| `actions` | Action timeline only (default) |
| `off` | No trace recording |

## Video

`ARTEMIS_WEB_VIDEO_ENABLED=true` records browser video. Multi-tab tasks write
`playwright/videos.json` mapping each video to its URL and active state. A
video is recorded in the manifest only after `context.close()` finalizes it and
the file exists with size greater than 0; missing files, empty files, or videos
from a context that timed out during close are skipped with a warning and never
referenced by the report.
