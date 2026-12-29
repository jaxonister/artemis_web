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
- [Business Validation Videos](#business-validation-videos)
  - [Complex Business Workflow Validation (50+ Steps)](#complex-business-workflow-validation-50-steps)
- [Troubleshooting](#troubleshooting)
- [Documentation](#documentation)
- [Project Structure](#project-structure)
- [Development and Testing](#development-and-testing)
- [Contributing and Security](#contributing-and-security)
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

Restart the MCP Server after changing `.env` or MCP configuration.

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
| `BROWSER_VIEWPORT_WIDTH` | `1280` | Initial viewport width |
| `BROWSER_VIEWPORT_HEIGHT` | `800` | Initial viewport height |
| `ARTEMIS_WEB_STORAGE_STATE` | empty | Load saved login state JSON (keep it in `.gitignore`) |
| `ARTEMIS_WEB_SAVE_STORAGE_STATE` | empty | Save login state JSON when the browser closes |
| `TASK_TIMEOUT_SECONDS` | `600` | Task total timeout |
| `ARTEMIS_WEB_STEP_TIMEOUT_SECONDS` | `120` | Per-step total timeout (snapshot + model + action + screenshot) |
| `ARTEMIS_WEB_STAGNATION_STEPS` | `8` | No-progress stop threshold; `0` disables |
| `ARTEMIS_WEB_TASK_MEMORY` | `true` | Task memory and duplicate-fill skip |
| `ARTEMIS_WEB_FINISH_CHECK` | `true` | Independent completion verification |
| `ARTEMIS_WEB_BLOCK_PAGE_DETECTION` | `true` | Fast-fail on anti-bot pages |
| `ARTEMIS_WEB_VISION_MODE` | `off` | `off` / `always` / `on_demand` |
| `ARTEMIS_WEB_CUSTOM_JS_ENABLED` | `false` | Enable custom JS extractor |
| `ARTEMIS_WEB_CUSTOM_JS_DIR` | `./filters` | Directory containing `custom_extractor.js` |
| `ARTEMIS_WEB_CUSTOM_JS_EMPTY_TIMEOUT_SECONDS` | `12` | Empty-result polling timeout for slow SPAs |
| `ARTEMIS_WEB_CUSTOM_JS_FALLBACK_TO_BUILTIN` | `true` | Fall back to the built-in extractor after empty-result timeout; set `false` to fail |
| `ARTEMIS_WEB_MAX_FRAMES` | `20` | Maximum frames collected per snapshot |
| `ARTEMIS_WEB_MAX_FRAME_DEPTH` | `3` | Maximum iframe nesting depth collected |
| `ARTEMIS_WEB_TRACE_MODE` | `actions` | `full` / `actions` / `off` |
| `ARTEMIS_WEB_VIDEO_ENABLED` | `true` | Record browser video |

The full list is available in `.env.example` and
`src/artemis_web/config/settings.py`.

Custom JS extractor:

```bash
mkdir -p filters
cp filters/custom_extractor.example.js filters/custom_extractor.js
```

Then set `ARTEMIS_WEB_CUSTOM_JS_ENABLED=true` in `.env`. The file must return
the fixed element contract; see `filters/README.md` for details.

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

## Business Validation Videos

These recordings are the main browser videos from the latest full business
validation run of `artemis-web` against real public websites: 14 natural-language
tasks, **13 PASSED + 1 XFAIL** (Mercury Tours: the external site currently has
no available seats, so the task fails honestly and is marked XFAIL). Videos are
stored in [`docs/videos/business/`](docs/videos/business/); each entry provides
an inline player and a direct link fallback for renderers that do not embed
video.

| # | Site | Task scope | Result | Video |
| --- | --- | --- | --- | --- |
| 1 | Advantage Online Shopping | Wait for SPA home → LAPTOPS → HP Chromebook quantity 2 → verify cart name, quantity and $599.98 (no payment) | PASSED | [Open](docs/videos/business/01-advantage-online-shopping.webm) |
| 2 | Automation Exercise | Register new user → search Blue Top → add quantity 2 to cart → verify name, quantity and Rs. 1000 total | PASSED | [Open](docs/videos/business/02-automation-exercise.webm) |
| 3 | Conduit | Register user → publish article with title, body and tag `automaton` → verify article detail and My Posts list | PASSED | [Open](docs/videos/business/03-conduit.webm) |
| 4 | DemoQA Practice Form | Fill all Practice Form fields (name, email, gender, mobile, date, subjects, hobbies, address, state/city) → submit → verify confirmation modal | PASSED | [Open](docs/videos/business/04-demoqa-practice-form.webm) |
| 5 | DemoQA Nested Frames | Verify main → `frame1` → child frame three-level nesting, parent/child text and isolation → verify again after refresh | PASSED | [Open](docs/videos/business/05-demoqa-nested-frames.webm) |
| 6 | Expand Testing Notes | Register and sign in → create Work note → edit title → verify updated title and description in list | PASSED | [Open](docs/videos/business/06-expand-testing-notes.webm) |
| 7 | GlobalSQA Banking | Bank Manager adds customer and opens account → customer logs in → deposit 100 → verify balance and transaction record | PASSED | [Open](docs/videos/business/07-globalsqa-banking.webm) |
| 8 | GlobalSQA Frames And Windows | Safely dismiss Google vignette overlay → wait for lazy-loaded iFrame Trainings content and click training link → open/close New Tab and New Window (record actual behavior) | PASSED | [Open](docs/videos/business/08-globalsqa-frames-and-windows.webm) |
| 9 | Mercury Tours | Register → SIGN-ON login → round-trip flight search New York → San Francisco; external site reports no seats available | XFAIL | [Open](docs/videos/business/09-mercury-tours.webm) |
| 10 | OrangeHRM | Admin login → PIM Add Employee → Save → search the employee in Employee List | PASSED | [Open](docs/videos/business/10-orangehrm.webm) |
| 11 | ParaBank | Register → open SAVINGS account → transfer $10 → verify "Transfer Complete!", balances and activity record | PASSED | [Open](docs/videos/business/11-parabank.webm) |
| 12 | SauceDemo | Standard user login → sort price high to low → add first two items → cart check → Checkout/Finish → verify "Thank you for your order!" | PASSED | [Open](docs/videos/business/12-saucedemo.webm) |
| 13 | TestMu Nested Frames | Verify four sibling frames (top/left/right/bottom) plus `frame-inner` inside `frame-right`, content/hierarchy and restore after refresh | PASSED | [Open](docs/videos/business/13-testmu-nested-frames.webm) |
| 14 | TestMu Playground | Simple Form input "Hello Artemis" echo → adjust first Drag & Drop Slider to 95 and verify output | PASSED | [Open](docs/videos/business/14-testmu-playground.webm) |

<details>
<summary>01. Advantage Online Shopping — PASSED</summary>

<video controls preload="metadata" width="720" src="docs/videos/business/01-advantage-online-shopping.webm"></video>

[Open / download video](docs/videos/business/01-advantage-online-shopping.webm)

</details>

<details>
<summary>02. Automation Exercise — PASSED</summary>

<video controls preload="metadata" width="720" src="docs/videos/business/02-automation-exercise.webm"></video>

[Open / download video](docs/videos/business/02-automation-exercise.webm)

</details>

<details>
<summary>03. Conduit — PASSED</summary>

<video controls preload="metadata" width="720" src="docs/videos/business/03-conduit.webm"></video>

[Open / download video](docs/videos/business/03-conduit.webm)

</details>

<details>
<summary>04. DemoQA Practice Form — PASSED</summary>

<video controls preload="metadata" width="720" src="docs/videos/business/04-demoqa-practice-form.webm"></video>

[Open / download video](docs/videos/business/04-demoqa-practice-form.webm)

</details>

<details>
<summary>05. DemoQA Nested Frames — PASSED</summary>

<video controls preload="metadata" width="720" src="docs/videos/business/05-demoqa-nested-frames.webm"></video>

[Open / download video](docs/videos/business/05-demoqa-nested-frames.webm)

</details>

<details>
<summary>06. Expand Testing Notes — PASSED</summary>

<video controls preload="metadata" width="720" src="docs/videos/business/06-expand-testing-notes.webm"></video>

[Open / download video](docs/videos/business/06-expand-testing-notes.webm)

</details>

<details>
<summary>07. GlobalSQA Banking — PASSED</summary>

<video controls preload="metadata" width="720" src="docs/videos/business/07-globalsqa-banking.webm"></video>

[Open / download video](docs/videos/business/07-globalsqa-banking.webm)

</details>

<details>
<summary>08. GlobalSQA Frames And Windows — PASSED</summary>

<video controls preload="metadata" width="720" src="docs/videos/business/08-globalsqa-frames-and-windows.webm"></video>

[Open / download video](docs/videos/business/08-globalsqa-frames-and-windows.webm)

</details>

<details>
<summary>09. Mercury Tours — XFAIL (external site has no available seats)</summary>

<video controls preload="metadata" width="720" src="docs/videos/business/09-mercury-tours.webm"></video>

[Open / download video](docs/videos/business/09-mercury-tours.webm)

</details>

<details>
<summary>10. OrangeHRM — PASSED</summary>

<video controls preload="metadata" width="720" src="docs/videos/business/10-orangehrm.webm"></video>

[Open / download video](docs/videos/business/10-orangehrm.webm)

</details>

<details>
<summary>11. ParaBank — PASSED</summary>

<video controls preload="metadata" width="720" src="docs/videos/business/11-parabank.webm"></video>

[Open / download video](docs/videos/business/11-parabank.webm)

</details>

<details>
<summary>12. SauceDemo — PASSED</summary>

<video controls preload="metadata" width="720" src="docs/videos/business/12-saucedemo.webm"></video>

[Open / download video](docs/videos/business/12-saucedemo.webm)

</details>

<details>
<summary>13. TestMu Nested Frames — PASSED</summary>

<video controls preload="metadata" width="720" src="docs/videos/business/13-testmu-nested-frames.webm"></video>

[Open / download video](docs/videos/business/13-testmu-nested-frames.webm)

</details>

<details>
<summary>14. TestMu Playground — PASSED</summary>

<video controls preload="metadata" width="720" src="docs/videos/business/14-testmu-playground.webm"></video>

[Open / download video](docs/videos/business/14-testmu-playground.webm)

</details>

### Complex Business Workflow Validation (50+ Steps)

In addition to the 14 business validation runs above, these are the successful recordings for 3 complex 50+ step natural-language tasks.

| # | Site | Task Steps | Result | Video |
| --- | --- | --- | --- | --- |
| 15 | Snipe-IT Demo | Sign in → create Location / Supplier / Manufacturer / Category / Asset Model / User / Asset → Checkout to the user and verify user assets → create and check out an accessory, create a license and assign a seat → run Audit → Check in and verify History/Activity | PASSED (172 steps) | [Open](docs/videos/business/15-snipe-it.webm) |
| 16 | SuiteCRM Demo | Sign in → create Account / Contact / Lead / Opportunity / Quote → create Opportunity-linked Task / Call / Meeting → move the Opportunity through stages to Closed Won → verify Account relationships and searches across modules | PASSED (198 steps) | [Open](docs/videos/business/16-suitecrm.webm) |
| 17 | Dolibarr Demo | Select the demo configuration and sign in → create Third party / Contact / Product → create and Validate a proposal → convert to Sales order → convert to Customer invoice (set Payment Terms first if empty, then Validate) → record payment → create Project and Task and verify amounts/links | PASSED* (191 steps) | [Open](docs/videos/business/17-dolibarr.webm) |

\* On the Dolibarr demo site, invoice `Validate` can remain in Draft due to the external `BLOCKEDLOG_HMAC_KEY` server configuration error. The task records the error once, skips payment, completes the remaining Project/Task work, and passes finish verification with an honest summary. See the Dolibarr invoice verification note in `tests/business/README.md`.

<details>
<summary>15. Snipe-IT Demo — PASSED</summary>

<video controls preload="metadata" width="720" src="docs/videos/business/15-snipe-it.webm"></video>

[Open / download video](docs/videos/business/15-snipe-it.webm)

</details>

<details>
<summary>16. SuiteCRM Demo — PASSED</summary>

<video controls preload="metadata" width="720" src="docs/videos/business/16-suitecrm.webm"></video>

[Open / download video](docs/videos/business/16-suitecrm.webm)

</details>

<details>
<summary>17. Dolibarr Demo — PASSED</summary>

<video controls preload="metadata" width="720" src="docs/videos/business/17-dolibarr.webm"></video>

[Open / download video](docs/videos/business/17-dolibarr.webm)

</details>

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
  `.env.example` and `src/artemis_web/config/settings.py`; the CLI force-exits
  after writing the report by default.

## Documentation

Full documentation is available in [`docs/`](docs/README.md):

- [Getting Started](docs/README.md#getting-started)
- [User Guide](docs/README.md#user-guide)
- [Reference](docs/README.md#reference)
- [Development](docs/README.md#development)

Chinese documentation: [`docs/zh-CN/`](docs/zh-CN/README.md).

Project documents: [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) ·
[Code of Conduct](CODE_OF_CONDUCT.md) · [Changelog](CHANGELOG.md).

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
- Update `README.md` / `README.zh-CN.md` when user-facing behavior changes.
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

## License

This project is licensed under the
[MIT + NO CLAUDE License (MITNC-1.0)](LICENSE),
SPDX identifier: `LicenseRef-MITNC-1.0`.
