# Quick Start

English | [简体中文](../zh-CN/getting-started/quickstart.md)

[Back to documentation index](../README.md)

## Run Your First Task

```bash
artemis-web run "Open https://example.com, click Login, and complete the form" --headed
```

The task goal must contain the target URL; there is no separate `--url` option.

## Useful Options

| Option | Description |
|---|---|
| `--headed` | Use a visible browser |
| `--takeover` | Allow human takeover and force headed mode |
| `--max-steps N` | Limit steps for debugging; `0` or omitted means unlimited |

## Inspect the Result

The CLI prints a task ID such as `web_1234567890_abcdef12`.

```bash
artemis-web status web_1234567890_abcdef12
artemis-web inspect web_1234567890_abcdef12
artemis-web report web_1234567890_abcdef12 --open
```

The task directory is `traces/<task_id>/`; open `report.html` in a browser to
review steps, screenshots, alerts, timings, and completion-check interception
reasons.

## More Examples

```bash
# Read data from a page
artemis-web run "Open https://example.com and read the page title"

# Create an item and verify after refresh
artemis-web run "Open https://example.com/items, create an item named Demo, wait 5 seconds, refresh, and confirm it exists"

# Upload a file
artemis-web run "Open https://example.com/upload, upload /path/to/file.pdf, and confirm success"

# Generate a pytest test from a successful run
artemis-web generate web_1234567890_abcdef12 \
  --output tests/generated/test_demo.py --verify

# Replay without calling the model
artemis-web replay web_1234567890_abcdef12 --headed
```

## Next Steps

- [CLI Usage](../user-guide/cli.md)
- [MCP / IDE Integration](../user-guide/mcp.md)
- [Configuration](configuration.md)
- [Task Memory](../user-guide/task-memory.md)
- [Troubleshooting](../user-guide/troubleshooting.md)
