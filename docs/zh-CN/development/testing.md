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

## 业务测试（外部站点）

`tests/business/` 包含 **18 条自然语言业务任务**（每个站点 1 条）：15 个真实公开
演示站点与 3 个嵌套 iframe 专项站点。每条测试以简体中文自然语言目标调用项目 CLI
子进程（`artemis-web run "<goal>"`），再读取任务状态与生成的报告做断言，测试本身
不直接编写页面定位或浏览器操作代码。这类测试需要真实可用的 `.env` 模型配置
（会产生模型费用）并访问外部互联网，默认自动跳过，不影响离线测试套件的确定性与
耗时。可通过 `--run-business` 选项或环境变量 `RUN_BUSINESS_TESTS=1` 显式开启：

```bash
pytest tests/business --collect-only -q
pytest tests/business --run-business -q
pytest tests/business/test_saucedemo.py --run-business -q -s
RUN_BUSINESS_TESTS=1 pytest tests/business -q
```

- 所有业务用例使用已在 `pyproject.toml` 注册的 `business` marker。
- `tests/business/conftest.py` 负责 opt-in 开关、未开启时统一添加跳过原因，以及
  生成唯一测试数据的 `unique_suffix` fixture；不再为业务测试配置任何 Playwright
  页面 fixture。
- `tests/business/helpers.py` 提供 `run_natural_task()`：任务预算至少 840 秒
  （`TASK_TIMEOUT_SECONDS`），子进程硬超时 900 秒（始终至少比任务预算多 60 秒），
  支持可选的单任务 `task_timeout_seconds` 预算覆盖（硬超时仍保持多 60 秒余量），
  硬超时先发送 `SIGTERM` 优雅收尾再强杀；从 stdout 解析 `task_id`（失败时回退
  查找 `traces/` 下本次新生成的最新任务目录），读取
  `traces/<task_id>/status.json`，并在 `TaskOutcome` 中给出 `report.html`、
  `report.md`、`report.json` 路径。
- 成功用例断言 `exit_code == 0`、`status == "success"` 且 `report.html` 存在。
  Mercury Tours 在外部站点显示无可用座位（`No Seats` / `No Seats Avaialble`）时
  允许任务如实失败并以 `pytest.xfail` 标记外部原因，不伪造订票成功。
- 测试文件只包含自然语言目标与结果断言，禁止编写页面定位器、选择器、frame 定位
  或浏览器自动化代码。
- 仅使用随机假数据；不进行真实支付、不填写真实个人信息。
- 18 条站点任务清单、预期结果、报告产物与失败排查详见
  [`tests/business/README.md`](../../tests/business/README.md)。

## 测试分类

- `tests/unit/`：Schema、解析器、精简报错/归一化/batch 拆单/解析熔断、提示词、
  压缩、任务记忆、报告、OCR、配置、任务注册表（增量落盘、超时、优雅中止）、
  trace 存储、iframe 元数据与辅助工具。
- `tests/integration/`：Playwright 驱动动作、提取优先级、Runner 任务记忆、
  滚动/无进展、报告、完成校验、对话框、嵌套 iframe 支持、frame/表格、batch
  拆单、超时处理、自定义 JS 健壮性、代码生成与回放。
- `tests/business/`：默认跳过的自然语言 CLI 业务任务，覆盖 18 个站点——15 个公开
  演示站点（SauceDemo、OrangeHRM、ParaBank、Conduit、Automation Exercise、
  GlobalSQA Banking、Advantage Online Shopping、Expand Testing Notes、Mercury
  Tours、DemoQA、TestMu AI Playground、Moodle、SuiteCRM、Dolibarr 与 Snipe-IT）
  与 3 个嵌套 iframe 站点（DemoQA Nested Frames、TestMu AI Nested Frames、
  GlobalSQA Frames And Windows）。
- `tests/fixtures/`：集成测试使用的本地静态演示页面。

## 编写测试

- 新功能和缺陷修复必须补充测试。
- 使用 `FakeLLMClient` 或脚本化 LLM 保持确定性，不依赖真实 API Key。
- 不要提交真实凭据或敏感采集数据。
