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
                    │     ├─ built-in or custom JS element extraction
                    │     ├─ ref reuse by element identity
                    │     ├─ alerts + scroll signature
                    │     └─ optional screenshot
                    │
                    ├─► TaskMemory.reconcile(snapshot)
                    ├─► build_step_prompt()  (elements, <task_memory>, history)
                    ├─► LLM complete_json() → parse_action()
                    ├─► execute action (driver)
                    ├─► TaskMemory.record_action_result()
                    ├─► Transcript.add_step()
                    └─► safety guards (timeout / no-progress / repeated action)
        │
        ▼
FinishChecker → TraceRecorder → Reporting → Codegen / Replay
```

## Core Modules

- **Driver** (`drivers/playwright_driver.py`): Playwright async API, snapshots,
  actions, alerts, frames, dialogs, trace/video recording, and shutdown
  timeouts.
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
compacted steps (including per-step element summaries), final page text/table,
and the model summary. If evidence is missing, it records a `finish_check` step
and returns control to the loop; three consecutive rejections fail the task with
`finish_unverified`.

## Safety Guards

- Total task timeout with a hard `asyncio.wait_for` guard in `TaskRegistry`
- No-progress detection using URL, title, alerts, scroll signature, and action key
- Repeated-action detection using stable target identity
- Anti-bot/security page detection with `anti_bot_blocked`
- Browser shutdown timeouts to avoid hanging processes
- Optional CLI force exit after report output
