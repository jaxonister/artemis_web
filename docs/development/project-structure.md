# Project Structure

English | [简体中文](../zh-CN/development/project-structure.md)

[Back to documentation index](../README.md)

```text
artemis_web/
├── .github/workflows/release.yml   # Tag-triggered package build and release
├── .env.example                    # Configuration template
├── LICENSE                         # MITNC-1.0 license
├── README.md                       # English README
├── README.zh-CN.md                 # Chinese README
├── pyproject.toml                  # Packaging, dependencies, pytest config
├── docs/                           # English documentation
├── filters/                        # Custom JS extractor and examples
├── src/artemis_web/
│   ├── __init__.py
│   ├── constants.py                # Error types and task statuses
│   ├── config/                     # Settings, constants, paths
│   ├── utils/                      # Logging
│   ├── drivers/                    # Base driver and Playwright implementation
│   ├── perception/                 # Extraction, locators, blocking, OCR
│   ├── tools/                      # Action tool wrappers
│   ├── llm/                        # Client, schemas, parser, prompts, fake LLM
│   ├── memory/                     # Transcript, task memory, compaction
│   ├── agents/flash/               # Flash loop, context, finish checker
│   ├── trace/                      # Trace store, recorder, replay
│   ├── reporting/                  # Report builder, labels, templates
│   ├── codegen/                    # pytest code generator
│   ├── runtime/                    # Task registry, sessions, human handoff
│   ├── mcp/                        # MCP server and tools
│   └── cli/                        # Typer CLI
└── tests/
    ├── fixtures/                   # Local demo site fixtures
    ├── unit/                       # Unit tests
    └── integration/                # Integration and live-site tests
```

## Runtime Directories

These are created at runtime and excluded by `.gitignore`:

- `traces/` — task traces, reports, screenshots, videos
- `logs/` — rotating log files
- `build/`, `dist/`, `*.egg-info/` — build outputs
