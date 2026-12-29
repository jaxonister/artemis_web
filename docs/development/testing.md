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

## Business Tests (External Sites)

`tests/business/` contains **18 natural-language business tasks** (one per site):
15 real public demo websites plus 3 nested-iframe sites. Each test runs the
project CLI as a subprocess with a Simplified Chinese goal
(`artemis-web run "<goal>"`), then inspects the task status and generated
report instead of driving the browser directly. Tests require a real `.env`
model configuration (model calls incur cost) and Internet access, and are
skipped by default so the offline suite stays deterministic and fast. Enable
them explicitly with either the `--run-business` option or
`RUN_BUSINESS_TESTS=1`:

```bash
pytest tests/business --collect-only -q
pytest tests/business --run-business -q
pytest tests/business/test_saucedemo.py --run-business -q -s
RUN_BUSINESS_TESTS=1 pytest tests/business -q
```

- Tests are marked with the `business` marker registered in `pyproject.toml`.
- `tests/business/conftest.py` handles the opt-in switch, automatic skipping
  with a clear reason when disabled, and the `unique_suffix` fixture for unique
  test data. No Playwright page fixture is configured for business tests.
- `tests/business/helpers.py` provides `run_natural_task()`: it sets a task
  budget of at least 840 seconds (`TASK_TIMEOUT_SECONDS`) and a subprocess hard
  timeout of 900 seconds (always at least 60 seconds above the task budget),
  supports an optional per-task `task_timeout_seconds` budget override (the hard
  timeout still keeps the 60-second margin), sends `SIGTERM` before force-killing on hard timeout, parses the `task_id`
  from stdout (falling back to the newest new directory under `traces/`), reads
  `traces/<task_id>/status.json`, and exposes `report.html`, `report.md`, and
  `report.json` paths in `TaskOutcome`.
- Success assertions check `exit_code == 0`, `status == "success"`, and that
  `report.html` exists. Mercury Tours may xfail when the external demo site
  reports no available seats (`No Seats` / `No Seats Avaialble`); the task is
  expected to fail honestly instead of fabricating a booking.
- Test files contain only a natural-language goal and result assertions. They
  must not contain page locators, selectors, frame locating, or browser
  automation code.
- External data is fake/random; no real payments or personal data are used.
- See [`tests/business/README.md`](../../tests/business/README.md) for the full
  list of 18 tasks, expected results, report artifacts, and troubleshooting.

## Test Categories

- `tests/unit/`: schemas, parser, concise parse errors/normalization/batch
  split/circuit breaker, prompts, compaction, task memory, reporting, OCR,
  settings, task registry (incremental persistence, timeout, graceful stop),
  trace store, iframe metadata, and helpers.
- `tests/integration/`: Playwright driver actions, extraction priority, memory
  in the Flash runner, scroll/no-progress behavior, reports, finish checks,
  dialogs, nested iframe support, frames/tables, batch split, timeout handling,
  custom JS resilience, codegen, and replay.
- `tests/business/`: opt-in natural-language CLI tasks against 18 sites — 15
  public demo websites (SauceDemo, OrangeHRM, ParaBank, Conduit, Automation
  Exercise, GlobalSQA Banking, Advantage Online Shopping, Expand Testing Notes,
  Mercury Tours, DemoQA, TestMu AI Playground, Moodle, SuiteCRM, Dolibarr, and
  Snipe-IT) plus 3 nested-iframe sites (DemoQA Nested Frames, TestMu AI Nested
  Frames, and GlobalSQA Frames And Windows).
- `tests/fixtures/`: local static demo pages used by integration tests.

## Writing Tests

- Add tests for new behavior and regression fixes.
- Keep model calls deterministic with `FakeLLMClient` or scripted LLM classes.
- Do not require real API keys for offline tests.
- Never commit real credentials or captured sensitive data.
