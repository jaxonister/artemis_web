# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- `download` action with safe filename sanitization, duplicate handling, download metadata, `read(kind="downloads")`, and `assert(kind="download_exists")`
- Native dialog control on `click` (`dialog_action=accept|dismiss`), including prompt text, `read(kind="native_dialogs")`, and `assert(kind="dialog_message_contains")`
- `upload` support for system file chooser triggers (hidden file input + button/label)
- Network response ring buffer, `wait(kind="response")` with status/method filters, `read(kind="responses")`, and `assert(kind="response_status")`
- `viewport` action and `BROWSER_VIEWPORT_WIDTH` / `BROWSER_VIEWPORT_HEIGHT` settings
- `storage_state` load/save via settings, CLI options, and MCP `web_run_task` parameters
- `storage` and `cookie` actions
- `drag_xy`, `key_down`, and `key_up` actions
- `clipboard` action (`operation=read|write`) with per-origin Chromium clipboard permission grants and no `ALLOW_EVAL_JS` dependency
- `choose` action for custom dropdowns/comboboxes by visible option text (`option`), snapshot option ref (`option_ref`), or visible index, with `exact` matching
- `date` action for native `date`/`datetime-local`, editable text inputs, and custom/read-only date pickers (attribute and day-text matching)
- Additional assertions (`url_not_contains`, `title_equals`, `value_contains`, `attribute_contains`, `text_not_contains`) and reads (`downloads`, `native_dialogs`, `responses`)
- Documentation for standalone `press_key` and all new actions/settings
- `LLM_CHANNEL` channel selection with `openai` (default, unchanged) and `opencode_go` channels; both channels share `OPENAI_*` settings, and `opencode_go` sends a per-task UUID v4 `x-opencode-session` header shared across main loop, finish checker, vision fallback, and OCR, with channel/model/session metadata recorded in `status.json`
- Custom JS empty-result timeout polling (`ARTEMIS_WEB_CUSTOM_JS_EMPTY_TIMEOUT_SECONDS`, default 12s) for slow SPAs, optional built-in extractor fallback (`ARTEMIS_WEB_CUSTOM_JS_FALLBACK_TO_BUILTIN`, default `false`), and failure scene evidence (`screenshots/failure_snapshot.png`, `dom/failure_snapshot.html` and `.json`) recorded in `status.json` and Markdown/HTML reports

## [0.1.0] - 2026-12-23

### Added

- Playwright-based AI Web automation engine with a Flash observe-decide-act loop
- Natural-language task execution via CLI and MCP Server
- Multi-level semantic locators, iframe support, and custom JS element extractor
- Task memory, duplicate-fill protection, optional per-step `memory` field
- Completion verification with independent model evidence checks
- Anti-bot/security page detection and human takeover support
- OCR and CAPTCHA recognition actions
- Trace, screenshots, Markdown/HTML/JSON reports, replay, and pytest codegen
- Bilingual English/Chinese README and documentation
- MIT + NO CLAUDE License (MITNC-1.0)
- GitHub Actions release workflow triggered by tags

[Unreleased]: https://github.com/jaxonister/artemis_web/compare/0.1.0...HEAD
[0.1.0]: https://github.com/jaxonister/artemis_web/releases/tag/0.1.0
