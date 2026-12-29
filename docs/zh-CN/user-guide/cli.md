# CLI 使用

[English](../../user-guide/cli.md) | 简体中文

[返回文档首页](../README.md)

## 命令列表

```text
artemis-web [OPTIONS] COMMAND [ARGS]...
```

| 命令 | 说明 |
|---|---|
| `run` | 执行自然语言 Web 任务 |
| `mcp` | 以 stdio 启动 MCP Server |
| `status` | 查看任务状态 |
| `resume` | 恢复等待人工的任务 |
| `stop` | 中止当前进程内运行的任务 |
| `inspect` | 查看任务 trace 或单步详情 |
| `report` | 生成并查看报告 |
| `generate` | 根据 trace 生成 pytest 测试代码 |
| `replay` | 不调用模型回放 trace |
| `extract` | 提取并打印页面元素 |
| `diagnose` | 检查运行环境 |
| `install-browser` | 安装配置的 Playwright 浏览器 |

## run

```bash
artemis-web run "打开 https://example.com 并点击登录" --headed
```

参数：

- `--headed`：使用有头浏览器
- `--max-steps N`：最大步数；`0` 或省略表示不限制
- `--takeover`：允许人工接管，并强制有头模式

任务目标必须包含目标 URL。运行中 CLI 会打印进度；若任务进入
`waiting_for_human`，请在浏览器中完成人工步骤后按回车继续。收到
`SIGTERM`/`SIGINT` 时任务会优雅中止：退出前保存当前状态、已执行步骤与
`report.html`/`report.md`/`report.json`。

## status / resume / stop

```bash
artemis-web status <task_id>
artemis-web resume <task_id>
artemis-web stop <task_id>
```

- `resume` 通过任务目录下的 `resume.flag` 跨进程生效。
- `stop` 仅影响当前进程内运行的任务。

## inspect

```bash
artemis-web inspect <task_id>
artemis-web inspect <task_id> --step 3
```

打印任务状态与全部步骤，或单步的动作、目标、结果、页面提示、感知信息和耗时。

## report

```bash
artemis-web report <task_id>
artemis-web report <task_id> --open
artemis-web report <task_id> --format md
artemis-web report <task_id> --format json
```

生成 `notes/output.md`、`report.md`、`report.html`、`report.json`。
`--format` 支持 `paths`（默认）、`md`、`json`。`--open` 用系统浏览器打开 HTML 报告。

## generate

```bash
artemis-web generate <task_id> \
  --output tests/generated/test_login.py --verify
```

参数：

- `--output PATH`：必填输出路径；不会覆盖已存在文件
- `--test-name NAME`：可选 pytest 函数名
- `--verify`：用 pytest 运行生成的测试

生成用例使用同步 Playwright API，支持 iframe 前缀、XPath 消歧、断言和
`read(alerts)`。

## replay

```bash
artemis-web replay <task_id> [--headed]
```

不调用模型，按记录的 trace 顺序回放动作；遇到第一个失败步骤即停止并返回步骤号。

## extract

```bash
artemis-web extract https://example.com
```

打开 URL、提取元素并打印提取模式、元素数量与格式化元素列表。是否使用自定义 JS
由 `ARTEMIS_WEB_CUSTOM_JS_ENABLED` 控制。

## diagnose

```bash
artemis-web diagnose
```

检查 Python 版本、浏览器可执行文件、API Key、自定义 JS 配置和 trace 目录可写性，
并给出修复建议。

## install-browser

```bash
artemis-web install-browser
```

等价于 `python -m playwright install <配置的浏览器引擎>`。

## 退出码

- `0`：任务成功
- `1`：任务失败/中止，或任务不存在、输出文件已存在等可预期错误
- `generate --verify`：验证失败时返回 pytest 退出码

## 任务目录

任务文件位于 `ARTEMIS_WEB_TRACES_DIR/<task_id>/`，默认 `traces/<task_id>/`。
详见 [产物说明](../reference/artifacts.md)。
