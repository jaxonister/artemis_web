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
│   └── failure_snapshot.png      # optional failure scene screenshot
├── dom/
│   ├── failure_snapshot.html     # optional failure scene HTML
│   └── failure_snapshot.json     # optional failure scene metadata
├── steps/
└── playwright/
```

## status.json

Contains task metadata:

- `task_id`, `status`, `goal`, `summary`
- `steps`, `error`, `started_at`, `finished_at`, `duration_ms`
- `model`, `browser_engine`, `headless`
- `prompt_tokens`, `completion_tokens`, `total_tokens`
- `failure_scene` (when a snapshot failed): URL, title, relative paths to the
  failure screenshot/DOM/metadata, and any capture errors
- `parse_failure_stats` / `last_raw_output` (when action parsing failed):
  total/consecutive counts by error category and the last raw model output
- `last_action`, `last_status`, `last_message`, `last_error` (running
  progress, updated after each completed step)
- `updated_at`

`status.json`, `trace.json`, `steps/NNNN.json`, `dom/NNNN.json`, and step
screenshots are written incrementally after every completed step, not only at
task end. On task timeout or cancellation, existing steps are flushed, the
final status is written, and `report.html` / `report.md` / `report.json` are
still generated.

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
| `perception` | Extraction mode, counts, caps, vision flag, `extraction_warning`, and frame metadata |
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
`playwright/videos.json` describing each video's URL and active state. Videos
are written to the manifest only after context close finalizes them and the
file exists with non-zero size; missing files, empty files, or videos whose
context timed out during close are excluded from the manifest and report.

## Logs

Logs are written to `ARTEMIS_WEB_LOG_DIR` (default `logs/`) with daily rotation.
The default format includes timestamp, level, module, and line number.
