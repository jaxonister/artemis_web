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

### Principle Diagram

```mermaid
flowchart TB
    subgraph ENTRY["Entry Points & Task Management"]
        direction LR
        CLI["CLI<br/>artemis-web run / inspect / replay"]
        MCP["MCP Server<br/>IDE / Agent tool calls"]
        API["Python API"]
        CFG["Configuration<br/>.env / LLM_CHANNEL / timeouts / viewport / OCR<br/>custom JS / storage_state / anti-bot detection"]
        REG["TaskRegistry<br/>task lifecycle / status persistence / signals & shutdown"]
    end

    subgraph CORE["FlashRunner Execution Loop"]
        direction TB
        OBS["Page Observation PageSnapshot<br/>URL / title / elements / alerts / tables / frames / screenshot"]
        CTX["Build Context<br/>system prompt + goal + current snapshot + frame metadata<br/>+ component memory + execution memory + last result + optional vision"]
        LLM["LLM Decision<br/>OpenAI-compatible Chat Completions<br/>openai / opencode_go channel / session header"]
        PARSE["Action Parse & Validate<br/>Pydantic Schema / field normalization / batch actions<br/>parse error feedback / circuit breaker"]
        DISPATCH["Dispatch & Execution Control<br/>single action / sequential batch / split failed batch<br/>duplicate action guard / failure scene snapshot"]
        NEXT["Result Handling<br/>format success / failure / page alerts<br/>continue or trigger guards"]
        LOOP["Main Loop Control<br/>max_steps / step timeout / task timeout<br/>no_progress / input_loop / anti-bot detection"]
        OBS --> CTX --> LLM --> PARSE --> DISPATCH --> NEXT
        NEXT --> LOOP
        LOOP -->|continue| OBS
    end

    subgraph DRIVER["PlaywrightDriver Action Layer"]
        direction TB
        LOC["LocatorResolver<br/>test_id → role → label → placeholder → text → css → xpath<br/>disambiguation + snapshot identity check + coordinate fallback"]
        ACT["Action Executor<br/>click / fill / type / choose / select / check / date / upload<br/>press_key / scroll / drag_xy / clipboard / storage / cookie / wait / read / assert etc."]
        WAIT["Page Interaction & Wait<br/>scroll into view / input timeout retry / transient option retry<br/>overlay & cover handling / page-close fallback / feedback wait / dialogs / downloads / iframe"]
        FEED["Live Feedback Collection<br/>page alerts / form validation / native dialogs<br/>page text / screenshot / failure scene screenshot & dom"]
        PW["Playwright + Local Chromium<br/>pages / frames / contexts / storage_state / event listeners / video recording"]
        WEB["Real Web Sites"]
        LOC --> ACT --> WAIT --> PW --> WEB
        PW --> FEED
    end

    subgraph PERCEPTION["Page Perception & Extraction"]
        direction TB
        JS["Injected Extraction<br/>extractor_js / custom_extractor.js<br/>custom JS first / builtin fallback / empty-result timeout retry"]
        DOM["Elements & Semantics<br/>role / name / label / placeholder / value / checked / bbox<br/>scrollable container marker / overlay detection"]
        FRAME["iframe / Tables / Alerts<br/>per-frame metadata & content / dialog / alerts / table text"]
        OCR["Optional OCR / Screenshot Vision Fallback"]
        JS --> DOM --> FRAME --> OCR
    end

    subgraph MEMORY["Memory System"]
        direction TB
        CMEM["Component Memory · TaskMemory<br/>field & control states: pending / verified / masked / not_persisted / cleared<br/>failed attempts / progress notes / duplicate-fill skip / secret masking"]
        EMEM["Execution Memory · Transcript + Compaction<br/>StepRecord: action / result / target / screenshot / elements / assertions / alerts<br/>compaction: early summary + recent steps + key evidence"]
        CMEM --> CTX
        EMEM --> CTX
    end

    subgraph VERIFY["Finish Verification"]
        direction TB
        FC["FinishChecker<br/>independent LLM call: goal + compacted trace + final page / table / frame evidence"]
        VERDICT{"Verdict"}
        OK["Task succeeded: finish"]
        REJECT["Reject with missing items<br/>finish_unverified after rejection limit"]
        FAILC["Call timeout / exception: one retry<br/>finish_check_unavailable on repeated failure"]
        FC --> VERDICT
        VERDICT -->|pass| OK
        VERDICT -->|insufficient evidence| REJECT
        VERDICT -->|infrastructure failure| FAILC
    end

    subgraph OUTPUT["Persistence, Artifacts & Post-processing"]
        direction TB
        TRACE["Trace Persistence<br/>traces/task_id/: status / trace / steps / dom / screenshots / video / failure scene"]
        REPORT["Reports<br/>HTML / Markdown / JSON"]
        REPLAY["Trace Replay"]
        CODEGEN["pytest Code Generation"]
        HUMAN["Human Takeover<br/>CAPTCHA / SMS / QR scan"]
    end

    CLI --> REG
    MCP --> REG
    API --> REG
    REG --> CORE
    CFG --> CORE
    CFG --> FC
    OBS -->|request extraction| JS
    FRAME -->|PageSnapshot| OBS
    DISPATCH --> LOC
    FEED -->|action result & page feedback| NEXT
    NEXT -->|request_human| HUMAN
    HUMAN -->|resume after manual step| OBS
    PARSE -.->|finish success| FC
    LOOP -->|task terminal state| REG
    CMEM --> TRACE
    EMEM --> TRACE
    VERDICT --> REPORT
    TRACE --> REPORT
    TRACE --> REPLAY
    TRACE --> CODEGEN
```

### Flowchart

```mermaid
flowchart TD
    A["Receive natural-language task<br/>CLI / MCP / Python API"] --> B["TaskRegistry starts task<br/>load config, LLM channel, browser context, TaskMemory, Trace"]
    B --> C["Observe page<br/>request PageSnapshot: DOM / accessibility / custom JS extraction<br/>elements + text + tables + alerts + iframes + scroll markers + screenshot"]
    C --> D["Build prompt context<br/>goal + current snapshot + component memory TaskMemory + execution memory (compacted history) + last result + optional vision"]
    D --> E["Call LLM for action JSON"]
    E --> F{"Parse, Schema validation, field normalization passed?"}
    F -->|No| F1["Return Chinese parse error<br/>record parse failure"]
    F1 --> F2{"Parse failure circuit breaker reached?"}
    F2 -->|Yes| FAIL1["Terminate: parse circuit open"]
    F2 -->|No| C
    F -->|Yes| G{"Action type"}

    G -->|finish success| H["FinishChecker verification<br/>independent LLM reads goal + compacted trace + final page / table / frame evidence"]
    H --> H1{"Verification call result"}
    H1 -->|timeout or exception| H2["Retry once with dedicated timeout"]
    H2 --> H3{"Retry succeeded?"}
    H3 -->|Yes| H4{"Evidence sufficient?"}
    H3 -->|No| HFAIL["Terminate: finish_check_unavailable<br/>record error step"]
    H1 -->|normal response| H4
    H4 -->|Yes| SUCCESS["Task succeeded: finish"]
    H4 -->|No| H5["Return missing items & reason<br/>finish rejection count +1"]
    H5 --> H6{"Rejection limit reached?"}
    H6 -->|Yes| HFAIL2["Terminate: finish_unverified"]
    H6 -->|No| C

    G -->|finish failed| FAIL2["Task failed: record model summary and failure reason"]
    G -->|request_human| HUMAN["Pause headed browser<br/>wait for manual CAPTCHA / SMS / QR step"]
    HUMAN --> C

    G -->|other action single / batch / click_sequence| ACT["Enter action execution"]
    ACT --> ACT1["LocatorResolver locates target<br/>test_id / role / label / placeholder / text / css / xpath<br/>disambiguation + snapshot identity check + coordinate fallback"]
    ACT1 --> ACT2["PlaywrightDriver executes action<br/>click / fill / type / choose / select / check / date / upload<br/>press_key / scroll / drag_xy / clipboard / storage / cookie / wait / read / assert etc.<br/>enter owning iframe / handle overlays / detect scrollable container before scroll"]
    ACT2 --> ACT3{"Need feedback wait?"}
    ACT3 -->|Yes| ACT4["Wait for navigation / network response / feedback<br/>collect alerts / form validation / native dialogs / downloads"]
    ACT3 -->|No| ACT5["Collect action result<br/>screenshot / failure scene"]
    ACT4 --> ACT5
    ACT5 --> ACT6{"Execution result"}
    ACT6 -->|a batch step failed| ACT7["Split into single steps and continue<br/>do not replay completed steps"]
    ACT7 --> ACT6
    ACT6 -->|single action failed| ACTFAIL["Record error result & failure scene<br/>return feedback to next step and increment failure count"]
    ACTFAIL --> GUARD
    ACT6 -->|success or recovered| REC["Update memory & Trace<br/>TaskMemory field states / failed attempts / progress<br/>Transcript StepRecord + history compaction"]
    REC --> GUARD{"Safety guard check<br/>max_steps / step timeout / task timeout<br/>no_progress / repeated action / input_loop / anti-bot"}
    GUARD -->|Normal| C
    GUARD -->|Guard triggered| FAIL3["Terminate: step count / timeout / no progress / repeated action / anti-bot"]

    FAIL1 --> DONE
    HFAIL --> DONE
    HFAIL2 --> DONE
    FAIL2 --> DONE
    FAIL3 --> DONE
    SUCCESS --> DONE
    DONE["Task terminal finalization<br/>write status / close browser and finalize video<br/>generate Trace, HTML/Markdown/JSON reports<br/>support replay / pytest code generation"]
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

Full recordings are available on the [GitHub Pages player](https://jaxonister.github.io/artemis_web/videos/) (anchored per video).

These recordings are the main browser videos from the latest full business
validation run of `artemis-web` against real public websites: 14 natural-language
tasks, **13 PASSED + 1 XFAIL** (Mercury Tours: the external site currently has
no available seats, so the task fails honestly and is marked XFAIL). The MP4
files are stored in `docs/videos/business/` and can be played on the GitHub
Pages player linked above.

| # | Site | Task scope | Result | Video |
| --- | --- | --- | --- | --- |
| 1 | Advantage Online Shopping | Wait for SPA home → LAPTOPS → HP Chromebook quantity 2 → verify cart name, quantity and $599.98 (no payment) | PASSED | [Play](https://jaxonister.github.io/artemis_web/videos/#video-01) |
| 2 | Automation Exercise | Register new user → search Blue Top → add quantity 2 to cart → verify name, quantity and Rs. 1000 total | PASSED | [Play](https://jaxonister.github.io/artemis_web/videos/#video-02) |
| 3 | Conduit | Register user → publish article with title, body and tag `automaton` → verify article detail and My Posts list | PASSED | [Play](https://jaxonister.github.io/artemis_web/videos/#video-03) |
| 4 | DemoQA Practice Form | Fill all Practice Form fields (name, email, gender, mobile, date, subjects, hobbies, address, state/city) → submit → verify confirmation modal | PASSED | [Play](https://jaxonister.github.io/artemis_web/videos/#video-04) |
| 5 | DemoQA Nested Frames | Verify main → `frame1` → child frame three-level nesting, parent/child text and isolation → verify again after refresh | PASSED | [Play](https://jaxonister.github.io/artemis_web/videos/#video-05) |
| 6 | Expand Testing Notes | Register and sign in → create Work note → edit title → verify updated title and description in list | PASSED | [Play](https://jaxonister.github.io/artemis_web/videos/#video-06) |
| 7 | GlobalSQA Banking | Bank Manager adds customer and opens account → customer logs in → deposit 100 → verify balance and transaction record | PASSED | [Play](https://jaxonister.github.io/artemis_web/videos/#video-07) |
| 8 | GlobalSQA Frames And Windows | Safely dismiss Google vignette overlay → wait for lazy-loaded iFrame Trainings content and click training link → open/close New Tab and New Window (record actual behavior) | PASSED | [Play](https://jaxonister.github.io/artemis_web/videos/#video-08) |
| 9 | Mercury Tours | Register → SIGN-ON login → round-trip flight search New York → San Francisco; external site reports no seats available | XFAIL | [Play](https://jaxonister.github.io/artemis_web/videos/#video-09) |
| 10 | OrangeHRM | Admin login → PIM Add Employee → Save → search the employee in Employee List | PASSED | [Play](https://jaxonister.github.io/artemis_web/videos/#video-10) |
| 11 | ParaBank | Register → open SAVINGS account → transfer $10 → verify "Transfer Complete!", balances and activity record | PASSED | [Play](https://jaxonister.github.io/artemis_web/videos/#video-11) |
| 12 | SauceDemo | Standard user login → sort price high to low → add first two items → cart check → Checkout/Finish → verify "Thank you for your order!" | PASSED | [Play](https://jaxonister.github.io/artemis_web/videos/#video-12) |
| 13 | TestMu Nested Frames | Verify four sibling frames (top/left/right/bottom) plus `frame-inner` inside `frame-right`, content/hierarchy and restore after refresh | PASSED | [Play](https://jaxonister.github.io/artemis_web/videos/#video-13) |
| 14 | TestMu Playground | Simple Form input "Hello Artemis" echo → adjust first Drag & Drop Slider to 95 and verify output | PASSED | [Play](https://jaxonister.github.io/artemis_web/videos/#video-14) |

### Complex Business Workflow Validation (50+ Steps)

Full recordings are available on the [GitHub Pages player](https://jaxonister.github.io/artemis_web/videos/) (anchored per video).

In addition to the 14 business validation runs above, these are the successful
recordings for 3 complex 50+ step natural-language tasks, stored as MP4 files in
`docs/videos/business/` and playable on the GitHub Pages player.

| # | Site | Task Steps | Result | Video |
| --- | --- | --- | --- | --- |
| 15 | Snipe-IT Demo | Sign in → create Location / Supplier / Manufacturer / Category / Asset Model / User / Asset → Checkout to the user and verify user assets → create and check out an accessory, create a license and assign a seat → run Audit → Check in and verify History/Activity | PASSED (172 steps) | [Play](https://jaxonister.github.io/artemis_web/videos/#video-15) |
| 16 | SuiteCRM Demo | Sign in → create Account / Contact / Lead / Opportunity / Quote → create Opportunity-linked Task / Call / Meeting → move the Opportunity through stages to Closed Won → verify Account relationships and searches across modules | PASSED (198 steps) | [Play](https://jaxonister.github.io/artemis_web/videos/#video-16) |
| 17 | Dolibarr Demo | Select the demo configuration and sign in → create Third party / Contact / Product → create and Validate a proposal → convert to Sales order → convert to Customer invoice (set Payment Terms first if empty, then Validate) → record payment → create Project and Task and verify amounts/links | PASSED* (191 steps) | [Play](https://jaxonister.github.io/artemis_web/videos/#video-17) |

\* On the Dolibarr demo site, invoice `Validate` can remain in Draft due to the external `BLOCKEDLOG_HMAC_KEY` server configuration error. The task records the error once, skips payment, completes the remaining Project/Task work, and passes finish verification with an honest summary. See the Dolibarr invoice verification note in `tests/business/README.md`.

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
