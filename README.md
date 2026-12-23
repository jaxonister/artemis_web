# ARTEMIS Web

English | [简体中文](README.zh-CN.md)

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](LICENSE)
![Python](https://img.shields.io/badge/Python-3.11%2B-blue)
![Playwright](https://img.shields.io/badge/Playwright-Chromium-2EAD33)

ARTEMIS Web is an AI-powered Web automation engine built on Playwright.
Describe a task in natural language, and the agent observes the page, performs
actions, verifies the result, and leaves a complete trace and report behind.
It can also replay successful runs and generate runnable pytest + Playwright
test code.

## Table of Contents

- [Overview](#overview)
- [How It Works](#how-it-works)
- [Requirements](#requirements)
- [Installation](#installation)
- [Quick Start](#quick-start)
- [CLI Usage](#cli-usage)
- [MCP / IDE Integration](#mcp--ide-integration)
- [Configuration](#configuration)
- [Task Memory and Form Handling](#task-memory-and-form-handling)
- [Outputs and Reports](#outputs-and-reports)
- [Test Generation and Replay](#test-generation-and-replay)
- [Troubleshooting](#troubleshooting)
- [Documentation](#documentation)
- [Project Structure](#project-structure)
- [Development and Testing](#development-and-testing)
- [Contributing and Security](#contributing-and-security)
- [Release Packaging](#release-packaging)
- [License](#license)

## Overview

ARTEMIS Web is designed for browser automation tasks where the UI path is
described in natural language rather than fixed selectors:

- **Natural-language tasks** — open a site, log in, fill forms, search, create
  records, and verify the outcome.
- **Flash execution loop** — a single model observes the current page, chooses
  an action, executes it, and continues until `finish` or a safety guard stops it.
- **Reliable page perception** — DOM/accessibility extraction with semantic
  locators, iframe support, viewport-aware snapshots, and screenshot fallback.
- **Task memory** — tracks filled fields and failed attempts across steps to
  avoid duplicate input and to survive history compaction.
- **Evidence-based completion** — before `finish(success)`, an independent model
  checks the goal, trace, and final page evidence.
- **Trace, report, replay, and codegen** — every run produces screenshots, a
  trace, Markdown/HTML/JSON reports, and can generate pytest test code.
- **CLI and MCP** — run tasks from a terminal or connect the engine to an IDE
  through an MCP Server.
- **Human takeover** — pause for CAPTCHA, SMS, QR-code scanning, or other
  human-only steps, then continue in place.

## How It Works

```text
Natural-language task
        │
        ▼
Playwright page snapshot (DOM / accessibility / alerts)
        │
        ▼
Flash loop: observe → decide → execute → verify
        │
        ├── Task memory (filled fields, failed attempts, progress notes)
        ├── Trace (steps, screenshots, element snapshots, actions)
        └── Safety guards (timeout, no-progress, repeated action, anti-bot)
        │
        ▼
Report / replay / pytest code generation
```

Key concepts:

- **Flash loop**: the model receives the current URL, title, alerts, element
  list, task memory, and recent history, then returns one action JSON at a time.
- **Task memory**: records field states (`pending`, `verified`, `masked`,
  `not_persisted`, `cleared`) and injects `<task_memory>` into the prompt.
- **Finish verification**: `finish(success)` is rejected if the trace and final
  page do not contain enough evidence.
- **Trace and report**: each step is persisted under `traces/<task_id>/`.
- **Human takeover**: `request_human` pauses a headed browser until the user
  finishes the manual step.

## Requirements

- Python 3.11 or newer
- Playwright Chromium (installed with `artemis-web install-browser`)
- An OpenAI-compatible Chat Completions endpoint and API key
- Optional: a separate multimodal model for OCR (`OCR_MODEL`)
- A supported browser environment (macOS, Linux, or Windows; headed mode needs a
  desktop session or a virtual display)

## Installation

Clone the repository and create a virtual environment:

```bash
git clone <repository-url>
cd artemis_web

python3.11 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
```

Install the package and browser:

```bash
pip install -e ".[dev]"
artemis-web install-browser
```

Create the local configuration file:

```bash
cp .env.example .env
```

Set the required model variables in `.env`:

```dotenv
OPENAI_API_KEY=your-api-key
OPENAI_BASE_URL=https://your-openai-compatible-endpoint/v1
OPENAI_MODEL=your-model
```

Optional OCR configuration:

```dotenv
OCR_MODEL=your-vision-model
# OCR_BASE_URL and OCR_API_KEY are optional; they fall back to OPENAI_*.
```

Run the environment self-check:

```bash
artemis-web diagnose
```

## Quick Start

Run your first task in headed mode:

```bash
artemis-web run "Open https://example.com, click Login, and complete the form" --headed
```

Notes:

- The target URL must be included in the task goal; there is no separate
  `--url` option.
- `--headed` uses a visible browser; omit it to use `BROWSER_HEADLESS`.
- `--takeover` allows human takeover for CAPTCHA or manual confirmation and
  forces headed mode.
- `--max-steps N` limits steps for debugging; `0` or omitted means no step limit.
- When a task needs human input, the CLI prompts you to finish it and press Enter.

After the task finishes, inspect the run and open the report:

```bash
artemis-web inspect <task_id>
artemis-web report <task_id> --open
```

More task examples:

```bash
# Search and read results
artemis-web run "Open https://example.com, search for Playwright, and read the first result"

# Create a record and verify it after a refresh
artemis-web run "Open https://example.com/items, create an item named Demo, wait 5 seconds, refresh, and verify it appears"

# Form with a file upload
artemis-web run "Open https://example.com/upload, upload /path/to/file.pdf, and confirm the upload succeeds"
```

## CLI Usage

| Command | Purpose |
|---|---|
| `run "<goal>"` | Run a natural-language Web task |
| `status <task_id>` | Show task status |
| `inspect <task_id> [--step N]` | Show trace steps or one step |
| `report <task_id> [--open]` | Generate/open reports (`md`, `json`, `html`) |
| `generate <task_id> --output <path>` | Generate pytest + Playwright test code |
| `replay <task_id>` | Replay recorded actions without calling the model |
| `extract <url>` | Inspect extracted page elements |
| `diagnose` | Check Python, browser, API key, and directories |
| `mcp` | Start the MCP Server over stdio |
| `install-browser` | Install the configured Playwright browser |

Examples:

```bash
artemis-web run "Open https://example.com and read the page title" --headed
artemis-web status web_123
artemis-web inspect web_123 --step 3
artemis-web report web_123 --open
artemis-web report web_123 --format json
artemis-web replay web_123 --headed
```

## MCP / IDE Integration

Start the MCP Server:

```bash
artemis-web mcp
```

Example IDE configuration (replace `<path-to-artemis-web>` with the
`artemis-web` executable path in your environment):

```json
{
  "mcpServers": {
    "artemis_web": {
      "command": "<path-to-artemis-web>",
      "args": ["mcp"],
      "env": {
        "OPENAI_API_KEY": "your-api-key",
        "OPENAI_BASE_URL": "https://your-openai-compatible-endpoint/v1",
        "OPENAI_MODEL": "your-model"
      }
    }
  }
}
```

Main MCP tools:

- `web_run_task` / `web_get_task_status` / `web_stop_task`
- `web_get_page_state` / `web_inspect_trace`
- `web_get_report` / `web_generate_test` / `web_replay_task`
- `web_list_tasks` / `web_diagnose`
- `web_resume_task` for human takeover

Restart the MCP Server after changing `.env` or MCP configuration. See
[MCP Interface](doc/MCP接口.md) for the complete tool reference.

## Configuration

The main configuration lives in `.env` (see `.env.example`):

| Variable | Default | Description |
|---|---|---|
| `OPENAI_API_KEY` | empty | OpenAI-compatible API key |
| `OPENAI_BASE_URL` | empty | API base URL |
| `OPENAI_MODEL` | `gpt-4o-mini` | Model name |
| `OCR_MODEL` | empty | Optional OCR model; falls back to the task model |
| `BROWSER_HEADLESS` | `true` | Headless browser by default |
| `BROWSER_ENGINE` | `chromium` | `chromium` / `firefox` / `webkit` |
| `TASK_TIMEOUT_SECONDS` | `600` | Task total timeout |
| `ARTEMIS_WEB_STAGNATION_STEPS` | `3` | No-progress stop threshold; `0` disables |
| `ARTEMIS_WEB_TASK_MEMORY` | `true` | Task memory and duplicate-fill skip |
| `ARTEMIS_WEB_FINISH_CHECK` | `true` | Independent completion verification |
| `ARTEMIS_WEB_BLOCK_PAGE_DETECTION` | `true` | Fast-fail on anti-bot pages |
| `ARTEMIS_WEB_VISION_MODE` | `off` | `off` / `always` / `on_demand` |
| `ARTEMIS_WEB_CUSTOM_JS_ENABLED` | `false` | Enable custom JS extractor |
| `ARTEMIS_WEB_CUSTOM_JS_DIR` | `./filters` | Directory containing `custom_extractor.js` |
| `ARTEMIS_WEB_TRACE_MODE` | `actions` | `full` / `actions` / `off` |
| `ARTEMIS_WEB_VIDEO_ENABLED` | `true` | Record browser video |

The full list is documented in [Configuration and Logging](doc/配置与日志.md).

Custom JS extractor:

```bash
mkdir -p filters
cp filters/custom_extractor.example.js filters/custom_extractor.js
```

Then set `ARTEMIS_WEB_CUSTOM_JS_ENABLED=true` in `.env`. The file must return
the fixed element contract; see [Page Perception and Filtering](doc/页面感知与过滤.md).

## Task Memory and Form Handling

Task memory prevents the agent from forgetting what it already did:

- Element lines include `value="..."` when an input already has a value.
- Filled fields are tracked as `pending` → `verified` (or `not_persisted` when
  the value is reset by the page).
- Duplicate writes of the same value to the same field are skipped automatically.
- Password and sensitive fields are masked as `***`.
- Failed attempts are recorded so the agent does not repeat the same ineffective
  interaction (for example, a date field that ignores `fill`).
- The model may add an optional top-level `memory` field to any action; recent
  notes are preserved across history compaction.

## Outputs and Reports

Each task writes to `traces/<task_id>/`:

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

Open `report.html` to review:

- Step timeline with actions, targets, results, timing, and page alerts
- Screenshot lightbox with previous/next navigation and keyboard/swipe support
- Failure filter and search
- Completion-check interception reasons and missing evidence
- Video playback and light/dark theme support

## Test Generation and Replay

Generate runnable pytest test code from a successful task:

```bash
artemis-web generate <task_id> --output tests/generated/test_login.py --verify
```

`--verify` runs the generated test with pytest. Generated tests use sync
Playwright APIs and support iframe prefixes, XPath disambiguation, assertions,
and `read(alerts)`.

Replay an existing trace without calling the model:

```bash
artemis-web replay <task_id> --headed
```

Replay stops at the first failed step and reports its step number.

## Troubleshooting

- **Environment check fails** — run `artemis-web diagnose` and follow its
  suggestions. Reinstall the browser with `artemis-web install-browser`.
- **Model authentication or quota errors** — verify `OPENAI_API_KEY`,
  `OPENAI_BASE_URL`, and `OPENAI_MODEL` in `.env`. Restart the MCP Server after
  editing `.env`.
- **Task stops with `no_progress`** — inspect the last steps with
  `artemis-web inspect <task_id>`; scrolling and page changes are included in
  progress detection, but repeated no-op actions still stop the run.
- **CAPTCHA or manual confirmation** — run with `--headed --takeover`, or use
  `request_human`; the CLI waits for Enter after you finish the manual step.
- **Custom JS extractor does not apply** — make sure
  `ARTEMIS_WEB_CUSTOM_JS_ENABLED=true` and the file exists at
  `<ARTEMIS_WEB_CUSTOM_JS_DIR>/custom_extractor.js`.
- **Browser shutdown or hanging processes** — see the timeout settings in
  [Configuration and Logging](doc/配置与日志.md); the CLI force-exits after writing
  the report by default.

## Documentation

The detailed documentation is currently written in Chinese:

- [System Design](doc/系统设计.md)
- [Configuration and Logging](doc/配置与日志.md)
- [Browser Driver](doc/浏览器驱动.md)
- [Page Perception and Filtering](doc/页面感知与过滤.md)
- [Element Operations](doc/元素操作.md)
- [Flash Execution Engine](doc/Flash执行引擎.md)
- [Trace and Reports](doc/Trace与报告.md)
- [Test Code Generation](doc/测试代码生成.md)
- [MCP Interface](doc/MCP接口.md)
- [CLI Usage](doc/CLI使用.md)

## Project Structure

```text
src/artemis_web/
├── config/        Configuration and paths
├── utils/         Logging
├── drivers/       Playwright driver
├── perception/    DOM extraction, filtering, locating, stability waits
├── tools/         Action tools
├── llm/           OpenAI-compatible client and action schema
├── memory/        Step records, task memory, history compaction
├── agents/flash/  Flash execution loop
├── trace/         Trace storage, recording, replay
├── reporting/     Markdown/HTML/JSON reports
├── codegen/       pytest test code generation
├── runtime/       Task registry and human handoff
├── mcp/           MCP Server
└── cli/           Command line
```

## Development and Testing

Install development dependencies and run the offline test suite:

```bash
pip install -e ".[dev]"
pytest tests \
  --ignore=tests/integration/test_ceshiren_live.py \
  --ignore=tests/integration/test_yunxi_live.py
```

Live-site tests require a configured `.env` and may perform real operations:

```bash
pytest tests/integration/test_ceshiren_live.py -v -s
```

Guidelines:

- Do not commit `.env` or API keys.
- `traces/`, `logs/`, and `tests/generated/` are runtime artifacts and are not
  part of the offline test collection.
- Update the relevant document under `doc/` when behavior changes.
- Use Simplified Chinese for commit messages in the form `type: description`.

## Contributing and Security

Issues and pull requests are welcome. Before opening a PR:

1. Keep changes focused and follow the existing architecture and code style.
2. Add or update tests for new behavior.
3. Run the offline test suite and report any tests that were not run.
4. Do not include credentials, tokens, or private customer data in issues,
   traces, screenshots, or logs.

For security-sensitive reports, avoid posting secrets or exploitable details in a
public issue.

## Release Packaging

Pushing a version tag such as `v0.1.0` triggers the GitHub Actions workflow
`.github/workflows/release.yml`, which:

1. Builds the source distribution and wheel with `python -m build`.
2. Uploads the packages as workflow artifacts.
3. Creates a GitHub Release with the built files attached.

To create a release locally:

```bash
git tag v0.1.0
git push origin v0.1.0
```

## License

This project is licensed under the
[MIT + NO CLAUDE License (MITNC-1.0)](LICENSE),
SPDX identifier: `LicenseRef-MITNC-1.0`.
