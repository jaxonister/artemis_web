# Artifacts

English | [简体中文](../zh-CN/reference/artifacts.md)

[Back to documentation index](../README.md)

## Directory Layout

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

## status.json

Contains task metadata:

- `task_id`, `status`, `goal`, `summary`
- `steps`, `error`, `started_at`, `finished_at`, `duration_ms`
- `model`, `browser_engine`, `headless`
- `prompt_tokens`, `completion_tokens`, `total_tokens`
- `updated_at`

## trace.json

An ordered array of step records. Each step includes:

| Field | Description |
|---|---|
| `index` | 1-based step number |
| `action` | Action JSON (without excluded model memory) |
| `target` | Primary target element descriptor |
| `targets` | All targets for batch/sequence actions |
| `result` | `{"status": "ok"|"error", "message": "..."}` |
| `before_url` / `after_url` | URLs around the action |
| `strategy` | Locator strategy used |
| `perception` | Extraction mode, counts, caps, vision flag |
| `assertion` | Assertion ledger entry when applicable |
| `alerts` | Page alerts at the step |
| `started_at`, `duration_ms`, `timings`, `timestamp` | Timing data |

Step timings include `snapshot_ms`, `llm_ms`, `screenshot_ms`, `action_ms`,
and `feedback_ms`.

## Reports

- `notes/output.md`: evidence table and task notes
- `report.md`: Markdown report
- `report.html`: interactive report
- `report.json`: machine-readable report

## Playwright Data

`playwright/` contains the native trace (`trace.zip`) when enabled and video
files when `ARTEMIS_WEB_VIDEO_ENABLED=true`. Multi-tab tasks write
`playwright/videos.json` describing each video's URL and active state.

## Logs

Logs are written to `ARTEMIS_WEB_LOG_DIR` (default `logs/`) with daily rotation.
The default format includes timestamp, level, module, and line number.
