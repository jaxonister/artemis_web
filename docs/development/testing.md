# Testing

English | [简体中文](../zh-CN/development/testing.md)

[Back to documentation index](../README.md)

## Run the Offline Test Suite

```bash
pip install -e ".[dev]"
pytest tests \
  --ignore=tests/integration/test_ceshiren_live.py \
  --ignore=tests/integration/test_yunxi_live.py
```

The suite uses:

- `pytest` and `pytest-asyncio` with `asyncio_mode = "auto"`
- Playwright fixtures for headless Chromium tests
- `FakeLLMClient` for deterministic model responses

`tests/generated/` is excluded from collection via `norecursedirs` in
`pyproject.toml`.

## Live-Site Tests

Live-site tests require a configured `.env` and may perform real operations:

```bash
pytest tests/integration/test_ceshiren_live.py -v -s
pytest tests/integration/test_yunxi_live.py -v -s
```

Review the target site and credentials before running them.

## Test Categories

- `tests/unit/`: schemas, parser, prompts, compaction, task memory, reporting,
  OCR, settings, task registry, trace store, and helpers.
- `tests/integration/`: Playwright driver actions, extraction priority, memory
  in the Flash runner, scroll/no-progress behavior, reports, finish checks,
  dialogs, frames/tables, codegen, and replay.
- `tests/fixtures/`: local static demo pages used by integration tests.

## Writing Tests

- Add tests for new behavior and regression fixes.
- Keep model calls deterministic with `FakeLLMClient` or scripted LLM classes.
- Do not require real API keys for offline tests.
- Never commit real credentials or captured sensitive data.
