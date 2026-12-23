# Contributing

English | [简体中文](../zh-CN/development/contributing.md)

[Back to documentation index](../README.md)

See also the root [CONTRIBUTING.md](../../CONTRIBUTING.md).

## Development Setup

```bash
git clone <repository-url>
cd artemis_web
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
artemis-web install-browser
cp .env.example .env
```

## Workflow

1. Open or discuss an issue before large changes.
2. Create a focused branch.
3. Add or update tests for the behavior.
4. Run the offline test suite.
5. Update documentation when user-facing behavior changes.
6. Open a pull request with a clear description and test results.

## Coding Guidelines

- Follow the existing architecture and module boundaries.
- Use absolute imports; avoid relative imports.
- Use type hints for parameters, return values, and attributes.
- Prefer Pydantic models for structured data.
- Centralize constants, enums, and configuration.
- Do not use `print()` for application logging; use the project logger.

## Commit Messages

Use Simplified Chinese in the form:

```text
类型: 描述
```

Common types: `feat`, `fix`, `docs`, `test`, `refactor`, `chore`.

## Documentation

- Update `README.md` and `README.zh-CN.md` for user-facing changes.
- Update the matching files under `docs/` and `docs/zh-CN/`.
- Do not add personal paths, real credentials, or internal process documents.

## Pull Request Checklist

- [ ] Tests added or updated
- [ ] Offline tests pass, or unrun tests are explained
- [ ] Documentation updated
- [ ] No secrets, `.env`, logs, or traces committed
- [ ] Commit message follows the project convention
