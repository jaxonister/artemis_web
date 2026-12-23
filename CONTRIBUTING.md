# Contributing to ARTEMIS Web

Thank you for considering contributing to ARTEMIS Web.

中文文档见 [docs/zh-CN/development/contributing.md](docs/zh-CN/development/contributing.md)。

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

1. Open an issue to discuss significant changes.
2. Create a focused branch from the development branch.
3. Add or update tests for your change.
4. Run the offline test suite.
5. Update documentation when user-facing behavior changes.
6. Open a pull request describing the change and test results.

## Testing

```bash
pytest tests \
  --ignore=tests/integration/test_ceshiren_live.py \
  --ignore=tests/integration/test_yunxi_live.py
```

Live-site tests require a configured `.env` and may perform real operations.

## Coding Guidelines

- Follow the existing architecture and module boundaries.
- Use absolute imports.
- Add type annotations to parameters, return values, and attributes.
- Prefer Pydantic models for structured data.
- Keep constants, enums, and configuration centralized.
- Use the project logger instead of `print()`.

## Commit Messages

Use Simplified Chinese with the format `type: description`:

```text
feat: add a new feature
fix: fix a bug
docs: update documentation
test: add or update tests
```

## Pull Request Checklist

- [ ] Tests added or updated
- [ ] Offline tests pass, or unrun tests are explained
- [ ] Documentation updated (`README.md`, `README.zh-CN.md`, `docs/`)
- [ ] No `.env`, API keys, logs, or traces committed
- [ ] Commit messages follow the convention

## Security

Do not report vulnerabilities in public issues. See [SECURITY.md](SECURITY.md).
