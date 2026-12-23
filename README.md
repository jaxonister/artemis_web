# ARTEMIS Web

English | [简体中文](README.zh-CN.md)

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](LICENSE)

> A Web automation system built on Playwright, inspired by the ARTEMIS approach.

## Features

- Describe Web tasks in natural language; the AI observes pages, clicks, types,
  navigates, and verifies results autonomously.
- No step limit by default: tasks run until `finish`, or stop on total timeout,
  no-progress, or repeated-action protection. A step limit can be set explicitly
  for debugging.
- Performance optimizations: trace defaults to `actions` (action timeline only),
  the custom JS extractor fills element fields in batches per frame, and normal
  clicks wait up to 800 ms with early exit when the DOM changes.
- Comprehensive action set: fill/type/clear/upload, click/double_click/
  right_click/long_press, click_sequence, batch, hover/drag/swipe, select/check,
  dismiss_overlays, navigate/history/reload/tabs, scroll, wait, read, assert,
  screenshot.
- Deterministic flows can execute multiple steps in one `batch`; multiple ad
  popups can be dismissed at once with `dismiss_overlays`; task traces can be
  replayed as fixed scripts via `replay` without calling the model again.
- DOM/accessibility-tree-first element perception with screenshot fallback;
  interactive elements and dialog subtrees are prioritized, and interactive/text
  element quotas are configurable.
- Optional custom JS extractor: when enabled, `filters/custom_extractor.js` runs
  first and returns the final element set; built-in logic only enriches locators
  and fields. Transient empty pages wait and retry; only persistent empty/invalid
  results fail. A single invalid element is dropped without failing the page.
- Multi-level semantic locating (test_id → role/name → label → placeholder →
  text → CSS → XPath). Multiple matches are first filtered by visibility, then
  disambiguated by unique CSS/XPath; name matching supports `aria-label`, visible
  text, and `placeholder`; coordinate fallback is limited to canvas.
- Narrow anti-bot/security verification page detection: Whaleguard, Baidu
  Security Verification, slider challenges, and similar markers immediately
  return `anti_bot_blocked` without calling the model; normal login CAPTCHAs are
  not misclassified.
- When a single click is covered by an overlay, non-form overlays are dismissed
  and the click is retried once; browser shutdown steps have timeout protection
  to prevent the process from hanging after task completion.
- Handles models that output thinking/trial JSON before the final action:
  the last parseable top-level JSON object is used. Task total timeout has a
  hard guard so a stuck step still fails and exits.
- Before `finish(success)`, an independent model verifies the goal, trace, and
  final page evidence; insufficient evidence asks the agent to continue,
  preventing "no action but declared success".
- Native prompts use `click(dialog_text=...)`; iframe text uses
  `read(frame_index=N)`; tables use `read(kind="table")`; hidden dialogs do not
  block page text reads.
- Supports dragging `draggable` elements and direct value setting for
  `input[type=range]`; CLI force-exits after terminal state to avoid shutdown
  coroutine hangs.
- Image OCR: `ocr` extracts image text, and `solve_captcha` recognizes the image
  next to an input and fills it in. The current model is reused by default, or a
  dedicated vision model can be configured via `OCR_MODEL`.
- Page alert extraction + post-submit feedback waiting; automatically excludes
  headers, footers, navigation, and link noise, keeping a limited number of
  alerts per frame by severity; supports `read(alerts)` and page-level assertions
  such as `assert alert_contains` / `no_error_alert`.
- Safe new-tab switching: waits for the new page to load before switching; the
  snapshot locks the same page object throughout to avoid capturing an empty DOM.
- refs are reused across snapshots by element identity: carousel/ad changes do
  not drift the whole numbering scheme; repeated-action and no-progress checks
  use stable target identity and do not break when refs change.
- Task memory: automatically tracks filled fields on the current page (pending/
  verified/sensitive-masked/not-persisted/cleared), failed attempts, and model
  progress notes, injected into the prompt as `<task_memory>`. The element list
  shows `value="..."` (sensitive fields as `***`). Same-value duplicate writes
  to the same field are skipped automatically, and history compaction preserves
  target names, filled values, results, and model `memory`.
- Optional top-level `memory` field records key facts for each step; summaries
  of older steps preserve target, filled value, result, and `memory` with
  sensitive values redacted.
- `scroll(to="top"/"bottom")` scrolls inner scroll containers as well as the
  whole page; scroll parameters and page/container scroll positions are included
  in no-progress detection so legitimate scrolling is not misclassified.
- Custom control recognition: textless checkboxes/radios/switches get names from
  their class names, and inputs fall back to placeholder names; `check` falls
  back to clicking and reading checked state for custom controls.
- Optional vision mode (`off` / `always` / `on_demand`): the model can see the
  current screenshot and use `click_xy` as a coordinate fallback; disabled by
  default.
- Every step records a trace (screenshot, DOM, action, result, locator strategy,
  page alerts) and supports replay; operated elements are outlined with a red
  box in step screenshots.
- Multi-tab tasks select the recording for the active page, avoiding old-page
  videos in reports.
- Reports aligned with ARTEMIS: `notes/output.md`, enhanced `report.md`,
  interactive `report.html` (failure filter, search, collapse, performance
  overview, screenshot lightbox with previous/next, keyboard and swipe,
  completion-check interception reasons, long-content folding, video playback,
  light/dark themes and printing), and machine-readable `report.json`.
- Successful paths can generate pytest + sync Playwright test code: supports
  iframe prefixes, XPath disambiguation, native/custom checks, page-level
  assertions, and `read(alerts)`.
- IDE integration through an MCP Server, plus a CLI.
- For CAPTCHA, SMS, QR-code scanning, or other human-required scenarios, the
  model can request human takeover and continue in place after handling.

## Documentation

- [System Design (中文)](doc/系统设计.md)
- [Configuration and Logging (中文)](doc/配置与日志.md)
- [Browser Driver (中文)](doc/浏览器驱动.md)
- [Page Perception and Filtering (中文)](doc/页面感知与过滤.md)
- [Element Operations (中文)](doc/元素操作.md)
- [Flash Execution Engine (中文)](doc/Flash执行引擎.md)
- [Trace and Reports (中文)](doc/Trace与报告.md)
- [Test Code Generation (中文)](doc/测试代码生成.md)
- [MCP Interface (中文)](doc/MCP接口.md)
- [CLI Usage (中文)](doc/CLI使用.md)
- [Implementation Plan (中文)](docs/superpowers/plans/2026-11-08-artemis-web.md)

## Quick Start

```bash
# Use the project virtual environment
/Users/jaxon/Code/Venv/artemis_web/bin/python -m pip install -e ".[dev]"
/Users/jaxon/Code/Venv/artemis_web/bin/artemis-web install-browser

cp .env.example .env
# Edit .env and set OPENAI_API_KEY / OPENAI_BASE_URL / OPENAI_MODEL

# Run a task from the command line
/Users/jaxon/Code/Venv/artemis_web/bin/artemis-web run "Open https://example.com and click Login" --headed

# Or start the MCP server for IDE integration
/Users/jaxon/Code/Venv/artemis_web/bin/artemis-web mcp

# Environment self-check
/Users/jaxon/Code/Venv/artemis_web/bin/artemis-web diagnose

# Run tests (live-site tests require a configured .env)
/Users/jaxon/Code/Venv/artemis_web/bin/python -m pytest tests -v

# Run the live-site smoke test separately
/Users/jaxon/Code/Venv/artemis_web/bin/python -m pytest \
  tests/integration/test_ceshiren_live.py -v -s
```

`tests/integration/test_ceshiren_live.py` opens https://ceshiren.com and runs a
real task without asserting the result; status, trace, and report remain under
`traces/live/` for manual review.

## Project Structure

```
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
├── reporting/     Markdown/HTML reports
├── codegen/       pytest test code generation
├── runtime/       Task registry and human handoff
├── mcp/           MCP Server
└── cli/           Command line
```

## License

This project is licensed under the
[MIT + NO CLAUDE License (MITNC-1.0)](LICENSE),
SPDX identifier: `LicenseRef-MITNC-1.0`.
