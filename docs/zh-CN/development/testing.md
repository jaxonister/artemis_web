# 测试

[English](../../development/testing.md) | 简体中文

[返回文档首页](../README.md)

## 运行离线测试

```bash
pip install -e ".[dev]"
pytest tests \
  --ignore=tests/integration/test_ceshiren_live.py \
  --ignore=tests/integration/test_yunxi_live.py
```

测试使用：

- `pytest` 与 `pytest-asyncio`（`asyncio_mode = "auto"`）
- Playwright fixture 启动无头 Chromium
- `FakeLLMClient` 提供确定性模型响应

`tests/generated/` 通过 `pyproject.toml` 的 `norecursedirs` 排除在全量收集外。

## 真实站点测试

真实站点测试需要配置 `.env`，并可能执行真实操作：

```bash
pytest tests/integration/test_ceshiren_live.py -v -s
pytest tests/integration/test_yunxi_live.py -v -s
```

运行前请确认目标站点与凭据允许测试。

## 测试分类

- `tests/unit/`：Schema、解析器、提示词、压缩、任务记忆、报告、OCR、配置、
  任务注册表、trace 存储与辅助工具。
- `tests/integration/`：Playwright 驱动动作、提取优先级、Runner 任务记忆、
  滚动/无进展、报告、完成校验、对话框、frame/表格、代码生成与回放。
- `tests/fixtures/`：集成测试使用的本地静态演示页面。

## 编写测试

- 新功能和缺陷修复必须补充测试。
- 使用 `FakeLLMClient` 或脚本化 LLM 保持确定性，不依赖真实 API Key。
- 不要提交真实凭据或敏感采集数据。
