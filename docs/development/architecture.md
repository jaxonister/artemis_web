# Architecture

English | [简体中文](../zh-CN/development/architecture.md)

[Back to documentation index](../README.md)

## High-Level Flow

```text
Task goal (natural language + URL)
        │
        ▼
TaskRegistry ──► FlashRunner
                    │
                    ├─► PlaywrightDriver.snapshot()
                    │     ├─ page readiness + DOM stability wait
                    │     ├─ built-in or per-frame custom JS extraction
                    │     ├─ frame metadata (parent/depth/name/src/srcdoc/bbox)
                    │     ├─ ref reuse by element identity
                    │     ├─ alerts + scroll signature
                    │     └─ optional screenshot
                    │
                    ├─► TaskMemory.reconcile(snapshot)
                    ├─► build_step_prompt()  (elements, <task_memory>, history)
                    ├─► LLM complete_json() → parse_actions()
                    │     └─ concise errors, safe normalization, circuit breaker
                    ├─► execute action (driver; batch split fallback)
                    ├─► TaskMemory.record_action_result()
                    ├─► Transcript.add_step()
                    │     └─ incremental trace/status/step/dom/screenshot writes
                    └─► safety guards (step/task timeout / no-progress / repeated)
        │
        ▼
        driver.close() (video finalization/manifest) → TraceRecorder.finalize → Reporting
        │
        ▼
        Codegen / Replay
```

## Core Modules

- **Driver** (`drivers/playwright_driver.py`): Playwright async API, snapshots,
  actions, alerts, frame metadata/reads, dialogs, trace/video recording, and
  shutdown timeouts. Every page records its opener and close listener: when the
  active page (for example a popup that calls `window.close()`) closes, pending
  auto-switch tasks for that page are cancelled and the driver falls back to
  the opener, then to the most recent open context page; inactive tab closure
  only updates the page list. `snapshot()` auto-recovers if the active page is
  already closed and retries once after a `Target closed` race; only when all
  pages are closed is there no active page. Multi-tab `videos.json` still marks
  the current active page.
- **Perception** (`perception/`): DOM extraction, custom JS extraction,
  filtering, semantic locator resolution, DOM stability waits, anti-bot page
  detection, and OCR.
- **LLM** (`llm/`): OpenAI-compatible client, Pydantic action schemas, JSON
  extraction, prompts, and fake client for tests.
- **Memory** (`memory/`): step transcript, history compaction, and task field
  memory.
- **Flash Runner** (`agents/flash/runner.py`): single-model observe-decide-act
  loop, action execution, retries, finish verification, and safety guards.
- **Trace and Reporting** (`trace/`, `reporting/`): persistence, replay data,
  Markdown/HTML/JSON reports.
- **Codegen** (`codegen/`): pytest + sync Playwright test generation from
  successful traces.
- **Runtime** (`runtime/`): task registry, sessions, human handoff.
- **Interfaces** (`cli/`, `mcp/`): Typer CLI and FastMCP server.

## Finish Verification

On `finish(success)`, `FinishChecker` makes a separate model call with the goal,
compacted steps, final page text/table, frame metadata and per-frame
text/table reads, and the model summary. The step trace is rendered as a full
action index (every step in order with action/target/status and a brief summary,
`batch` sub-actions expanded) plus detailed evidence for key steps classified
by action type and status (`read`, `assert`, error, recovery, and trailing
steps, with `read` head/tail preserved). The two sections use separate budgets
(about 20,000 and 30,000 characters, about 50,000 in total); when over budget
summaries are compressed before action-index lines are lost, and omission
markers with the total step count explain omitted detail. The check prompt
receives the total step count/coverage and explains that indexed actions count
as executed, successful actions need supporting reads/final page/frame state,
frame reads are evidence equal to main page text, and the summary alone is
never sufficient. If evidence is missing, it records a `finish_check` step and
returns control to the loop; three consecutive rejections fail the task with
`finish_unverified`.

## Safety Guards

- Per-step total timeout (`ARTEMIS_WEB_STEP_TIMEOUT_SECONDS`) and total task
  timeout with a hard `asyncio.wait_for` guard and cleanup grace in
  `TaskRegistry`
- Incremental persistence per completed step and graceful stop/finalize on
  timeout, cancellation, or CLI `SIGTERM`/`SIGINT` (status, trace, reports).
  Cleanup order is fixed: complete step records → close driver (including
  `context.close`, video finalization, and manifest) → write terminal status →
  generate report; terminal status is never exposed before driver cleanup
- Consecutive action-parse circuit breaker (5 failures or 3 same-category)
- Batch validation split into standalone steps without replaying completed
  prefixes
- No-progress detection using a page-state fingerprint (URL, title, alerts, scroll
  signature, element/value summary) that excludes the action itself, so varied
  actions cannot bypass it; page error/warning text is attached to step feedback
  and failure summaries
- Repeated-action detection using stable target identity and target state
  (`value` / `checked`), so state-advancing actions such as slider key presses
  are not treated as repeats while identical failing actions still stop; the
  same untargeted action failing repeatedly also stops early, and consecutive
  untargeted keyboard inputs hit `input_loop` at the configured threshold
- Anti-bot/security page detection with `anti_bot_blocked` (including after
  snapshot context-destroyed failures)
- Browser shutdown step timeouts plus an overall shutdown fallback timeout to
  avoid hanging processes; missing/empty videos or shutdown timeouts are skipped
  with a warning
- Optional CLI force exit only after the `TaskRegistry` task cleanup and report
  are complete
