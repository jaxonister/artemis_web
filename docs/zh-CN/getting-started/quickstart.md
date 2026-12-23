# 快速开始

[English](../../getting-started/quickstart.md) | 简体中文

[返回文档首页](../README.md)

## 执行第一个任务

```bash
artemis-web run "打开 https://example.com，点击登录并完成表单" --headed
```

任务目标必须包含目标 URL；没有单独的 `--url` 参数。

## 常用参数

| 参数 | 说明 |
|---|---|
| `--headed` | 使用有头浏览器 |
| `--takeover` | 允许人工接管，并强制有头模式 |
| `--max-steps N` | 调试用步数上限；`0` 或省略表示不限制 |

## 查看结果

CLI 会输出任务 ID，例如 `web_1234567890_abcdef12`：

```bash
artemis-web status web_1234567890_abcdef12
artemis-web inspect web_1234567890_abcdef12
artemis-web report web_1234567890_abcdef12 --open
```

任务目录位于 `traces/<task_id>/`，在浏览器中打开 `report.html` 可查看步骤、
截图、页面提示、耗时与完成校验拦截原因。

## 更多示例

```bash
# 读取页面数据
artemis-web run "打开 https://example.com 并读取页面标题"

# 创建条目并刷新确认
artemis-web run "打开 https://example.com/items，创建名为 Demo 的条目，等待 5 秒后刷新并确认存在"

# 上传文件
artemis-web run "打开 https://example.com/upload，上传 /path/to/file.pdf 并确认成功"

# 基于成功任务生成 pytest 用例
artemis-web generate web_1234567890_abcdef12 \
  --output tests/generated/test_demo.py --verify

# 不调用模型回放
artemis-web replay web_1234567890_abcdef12 --headed
```

## 下一步

- [CLI 使用](../user-guide/cli.md)
- [MCP / IDE 集成](../user-guide/mcp.md)
- [配置](configuration.md)
- [任务记忆](../user-guide/task-memory.md)
- [常见问题排查](../user-guide/troubleshooting.md)
