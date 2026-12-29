# MCP Tools

English | [简体中文](../zh-CN/reference/mcp-tools.md)

[Back to documentation index](../README.md)

Start the MCP Server with `artemis-web mcp` (stdio transport).

## Task Management

### web_run_task

Start a background task and return immediately.

| Parameter | Type | Description |
|---|---|---|
| `goal` | str | Natural-language goal including the target URL |
| `headless` | bool \| None | Override headless setting |
| `max_steps` | int \| None | Step limit; `0` or omitted means unlimited |
| `human_takeover` | bool | Allow human takeover; forces headed browser |
| `storage_state` | str \| None | Optional path to load `storage_state` JSON on launch |
| `save_storage_state` | str \| None | Optional path to save `storage_state` JSON on close |

Returns `{"task_id": "...", "status": "pending"}`.

### web_get_task_status

Parameter `task_id`. Returns the contents of `status.json`.

### web_stop_task

Parameter `task_id`. Stops a task running in the current process.

### web_resume_task

Parameter `task_id`. Resumes a task waiting for human takeover. Same-process
tasks wake directly; cross-process tasks use `resume.flag`.

### web_list_tasks

Returns `{"tasks": [...]}`.

## Observation

### web_get_page_state

Parameters: `task_id`, `view_type` (`elements` or `screenshot`).

- `elements`: URL, title, element list, extraction counts.
- `screenshot`: saves a screenshot to the task directory and returns its path.

### web_inspect_trace

Parameters: `task_id`, optional `step`. Returns task status and all steps, or
one step's details.

## Reports and Codegen

### web_get_report

Parameters: `task_id`, `format` (`summary`, `markdown`, or `json`).

- `summary`: status, duration, steps, tokens, assertion stats, report paths.
- `markdown`: `report.md` content.
- `json`: structured `report.json`.

### web_generate_test

Parameters: `task_id`, `output_path`, `test_name`, `verify`. Generates pytest
test code; `verify=true` runs it with pytest.

### web_replay_task

Parameters: `task_id`, optional `headless`. Replays a trace without calling the
model; returns `status`, `steps`, and `message`. Stops at the first failure.

## Diagnostics

### web_diagnose

Checks Python version, browser executable, API key, custom JS configuration, and
trace directory writability. Returns `verdict`, `checks`, and `next_steps`.

## Errors

All tools return errors as:

```json
{"error": "message", "code": "error_code"}
```

Common codes: `task_not_found`, `task_not_running`, `step_not_found`,
`file_exists`, `run_task_failed`, `generate_failed`.
