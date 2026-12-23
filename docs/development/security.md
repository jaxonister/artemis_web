# Security

English | [简体中文](../zh-CN/development/security.md)

[Back to documentation index](../README.md)

See also the root [SECURITY.md](../../SECURITY.md).

## Secrets and Configuration

- Store API keys only in `.env` or the MCP server `env` block.
- `.env` is gitignored; never commit it or paste keys into issues.
- `.env.example` contains placeholders only.
- Rotate keys immediately if they are exposed.

## Sensitive Data in Artifacts

Task traces, screenshots, DOM snapshots, reports, and videos can contain page
content and form values. Treat `traces/` and `logs/` as private local data.

The engine masks password and sensitive field values in prompts and task memory
where supported, but screenshots and raw traces may still show page content.
Review artifacts before sharing them.

## Reporting Vulnerabilities

Do not open a public issue containing exploit details, credentials, or private
data. Contact the maintainers privately through the repository's security
contact or GitHub security advisory feature.

## Supported Versions

Security fixes are applied to the latest released version on the default
development branch.
