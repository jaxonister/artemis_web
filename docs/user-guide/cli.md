# CLI Usage

English | [简体中文](../zh-CN/user-guide/cli.md)

[Back to documentation index](../README.md)

## Commands

```text
artemis-web [OPTIONS] COMMAND [ARGS]...
```

| Command | Description |
|---|---|
| `run` | Run a natural-language Web task |
| `mcp` | Start the MCP Server over stdio |
| `status` | Show task status |
| `resume` | Resume a task waiting for human takeover |
| `stop` | Stop a task running in the current process |
| `inspect` | Show task trace or one step |
| `report` | Generate and view reports |
| `generate` | Generate pytest test code from a trace |
| `replay` | Replay a trace without calling the model |
| `extract` | Extract and print page elements |
| `diagnose` | Check the runtime environment |
| `install-browser` | Install the configured Playwright browser |

## run

```bash
artemis-web run "Open https://example.com and click Login" --headed
```

Options:

- `--headed`: use a visible browser
- `--max-steps N`: step limit; `0` or omitted means unlimited
- `--takeover`: allow human takeover, forces headed mode

The task goal must include the target URL. While running, the CLI prints
progress. If a task enters `waiting_for_human`, finish the manual step in the
browser and press Enter to continue. Sending `SIGTERM`/`SIGINT` stops the task
gracefully: current status, completed steps, and `report.html`/`report.md`/
`report.json` are written before exit.

## status / resume / stop

```bash
artemis-web status <task_id>
artemis-web resume <task_id>
artemis-web stop <task_id>
```

- `resume` works across processes through a `resume.flag` in the task directory.
- `stop` only affects tasks running in the current process.

## inspect

```bash
artemis-web inspect <task_id>
artemis-web inspect <task_id> --step 3
```

Prints task status and trace steps, or one step with its action, target,
result, alerts, perception metadata, and timings.

## report

```bash
artemis-web report <task_id>
artemis-web report <task_id> --open
artemis-web report <task_id> --format md
artemis-web report <task_id> --format json
```

Generates `notes/output.md`, `report.md`, `report.html`, and `report.json`.
`--format` accepts `paths` (default), `md`, or `json`. `--open` opens the HTML
report in the system browser.

## generate

```bash
artemis-web generate <task_id> \
  --output tests/generated/test_login.py --verify
```

Options:

- `--output PATH`: required output file; existing files are not overwritten
- `--test-name NAME`: optional pytest function name
- `--verify`: run the generated file with pytest

Generated tests use synchronous Playwright APIs and support iframe prefixes,
XPath disambiguation, assertions, and `read(alerts)`.

## replay

```bash
artemis-web replay <task_id> [--headed]
```

Replays recorded actions without calling the model. Stops at the first failed
step and returns its step number.

## extract

```bash
artemis-web extract https://example.com
```

Opens the URL, extracts elements, and prints the extraction mode, element count,
and formatted element list. Whether custom JS is used is controlled by
`ARTEMIS_WEB_CUSTOM_JS_ENABLED`.

## diagnose

```bash
artemis-web diagnose
```

Checks the Python version, browser executable, API key, custom JS configuration,
and trace directory writability, then prints remediation suggestions.

## install-browser

```bash
artemis-web install-browser
```

Equivalent to `python -m playwright install <configured engine>`.

## Exit Codes

- `0`: task succeeded
- `1`: task failed or stopped, or a predictable error such as a missing task or
  existing output file
- `generate --verify`: returns pytest's exit code when verification fails

## Task Directory

Task files are stored under `ARTEMIS_WEB_TRACES_DIR/<task_id>/`, by default
`traces/<task_id>/`. See [Artifacts](../reference/artifacts.md).
