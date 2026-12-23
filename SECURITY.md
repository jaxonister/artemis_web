# Security Policy

## Supported Versions

Security fixes are applied to the latest released version on the default
development branch.

## Reporting a Vulnerability

Please do not open a public issue containing exploit details, credentials, or
private data.

Report vulnerabilities privately through the repository's security contact or
GitHub Security Advisory feature. Include:

- A description of the issue and affected component
- Steps to reproduce, if safe to share
- Potential impact
- Suggested fix, if available

## Secrets and Local Data

- Keep API keys in `.env` or the MCP server `env` block; never commit `.env`.
- `.env.example` contains placeholders only.
- `traces/`, `logs/`, screenshots, and generated tests may contain page content
  or test credentials. Do not share them publicly without review.
- Rotate exposed API keys immediately.

## Sensitive Form Values

The engine masks password and sensitive field values in prompts and task memory
where supported, but screenshots and raw traces may still contain page content.
Review artifacts before sharing.

See also [docs/development/security.md](docs/development/security.md).
