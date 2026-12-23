# Replay and Test Code Generation

English | [简体中文](../zh-CN/user-guide/replay-and-codegen.md)

[Back to documentation index](../README.md)

## Replay a Trace

```bash
artemis-web replay <task_id> [--headed]
```

Replay executes recorded actions from `trace.json` without calling the model.
It stops at the first failed step and returns that step number.

Typical uses:

- Re-run a deterministic path after environment changes
- Verify a trace after browser or code upgrades
- Reproduce an issue without model cost

## Generate pytest Code

```bash
artemis-web generate <task_id> \
  --output tests/generated/test_login.py --verify
```

Options:

- `--output PATH`: required output file; existing files are rejected
- `--test-name NAME`: optional pytest function name
- `--verify`: run the generated test with pytest

Generated tests use **synchronous** Playwright APIs and include:

- Element locators derived from recorded actions
- iframe prefixes when needed
- XPath disambiguation for duplicate semantic matches
- Native and custom checkbox handling
- Page-level assertions and `read(alerts)` checks

`tests/generated/` is excluded from the default pytest collection through
`norecursedirs` in `pyproject.toml`.

## Limits

Code generation is intended for successful deterministic paths. Paths that rely
on dynamic human decisions, CAPTCHA, or unrecorded state may need manual
adjustments after generation.
