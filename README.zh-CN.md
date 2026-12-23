# ARTEMIS Web

[English](README.md) | 简体中文

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](LICENSE)
![Python](https://img.shields.io/badge/Python-3.11%2B-blue)
![Playwright](https://img.shields.io/badge/Playwright-Chromium-2EAD33)

ARTEMIS Web 是一套基于 Playwright 的 AI Web 自动化引擎。用自然语言描述任务，
智能体会观察页面、执行操作、校验结果，并留下完整的 trace 和报告；成功路径
还可以回放，或生成可运行的 pytest + Playwright 测试代码。

## 目录

- [项目概览](#项目概览)
- [工作原理](#工作原理)
- [环境要求](#环境要求)
- [安装](#安装)
- [快速开始](#快速开始)
- [CLI 使用](#cli-使用)
- [MCP / IDE 集成](#mcp--ide-集成)
- [配置](#配置)
- [任务记忆与表单处理](#任务记忆与表单处理)
- [产物与报告](#产物与报告)
- [测试代码生成与回放](#测试代码生成与回放)
- [常见问题](#常见问题)
- [文档](#文档)
- [项目结构](#项目结构)
- [开发与测试](#开发与测试)
- [贡献与安全](#贡献与安全)
- [发布打包](#发布打包)
- [许可证](#许可证)

## 项目概览

ARTEMIS Web 面向“操作路径需要用自然语言描述”的浏览器自动化任务：

- **自然语言任务**：打开网站、登录、填表、搜索、创建记录并确认结果。
- **Flash 执行循环**：单模型观察当前页面、选择动作、执行并持续循环，直到
  `finish` 或触发保护机制。
- **可靠页面感知**：DOM/可访问性优先提取、语义定位、iframe 支持、视口感知
  快照与截图兜底。
- **任务记忆**：跨步骤记录已填字段和失败尝试，避免重复填写，并在历史压缩后
  仍保留关键状态。
- **基于证据的完成校验**：`finish(success)` 前由独立模型核对目标、轨迹与
  最终页面证据。
- **Trace、报告、回放与代码生成**：每次运行生成截图、trace、Markdown/HTML/JSON
  报告，并可生成 pytest 测试代码。
- **CLI 与 MCP**：既可命令行执行，也可通过 MCP Server 接入 IDE。
- **人工接管**：遇到验证码、短信、扫码等人工步骤时暂停，处理完成后原地继续。

## 工作原理

```text
自然语言任务
        │
        ▼
Playwright 页面快照（DOM / 可访问性 / 页面提示）
        │
        ▼
Flash 循环：观察 → 决策 → 执行 → 校验
        │
        ├── 任务记忆（已填字段、失败尝试、进度笔记）
        ├── Trace（步骤、截图、元素快照、动作）
        └── 安全保护（超时、无进展、重复动作、反爬识别）
        │
        ▼
报告 / 回放 / pytest 代码生成
```

核心概念：

- **Flash 循环**：模型接收当前 URL、标题、页面提示、元素列表、任务记忆和近期
  历史，每次返回一个动作 JSON。
- **任务记忆**：记录字段状态（`pending`、`verified`、`masked`、
  `not_persisted`、`cleared`），并以 `<task_memory>` 注入提示词。
- **完成校验**：轨迹和最终页面证据不足时拒绝 `finish(success)`。
- **Trace 与报告**：每一步持久化到 `traces/<task_id>/`。
- **人工接管**：`request_human` 暂停有头浏览器，直到人工处理完成。

## 环境要求

- Python 3.11 或更高版本
- Playwright Chromium（通过 `artemis-web install-browser` 安装）
- OpenAI 兼容的 Chat Completions 接口地址与 API Key
- 可选：用于 OCR 的独立多模态模型（`OCR_MODEL`）
- 支持的操作系统：macOS、Linux、Windows；有头模式需要桌面环境或虚拟显示

## 安装

克隆仓库并创建虚拟环境：

```bash
git clone <repository-url>
cd artemis_web

python3.11 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
```

安装项目和浏览器：

```bash
pip install -e ".[dev]"
artemis-web install-browser
```

创建本地配置：

```bash
cp .env.example .env
```

在 `.env` 中设置模型必填项：

```dotenv
OPENAI_API_KEY=your-api-key
OPENAI_BASE_URL=https://your-openai-compatible-endpoint/v1
OPENAI_MODEL=your-model
```

可选 OCR 配置：

```dotenv
OCR_MODEL=your-vision-model
# OCR_BASE_URL、OCR_API_KEY 可选；未配置时复用 OPENAI_*。
```

执行环境自检：

```bash
artemis-web diagnose
```

## 快速开始

第一个任务（有头模式）：

```bash
artemis-web run "打开 https://example.com，点击登录并完成表单操作" --headed
```

说明：

- 目标 URL 必须写在任务目标中，没有独立的 `--url` 参数。
- `--headed` 使用有头浏览器；不传时由 `BROWSER_HEADLESS` 决定。
- `--takeover` 允许验证码/人工确认接管，并强制有头模式。
- `--max-steps N` 用于调试限制步数；`0` 或省略表示不限制。
- 遇到人工接管时，CLI 会提示处理完成后按回车继续。

任务结束后查看轨迹并打开报告：

```bash
artemis-web inspect <task_id>
artemis-web report <task_id> --open
```

更多任务示例：

```bash
# 搜索并读取结果
artemis-web run "打开 https://example.com，搜索 Playwright 并读取第一个结果"

# 创建记录并刷新确认
artemis-web run "打开 https://example.com/items，创建名为 Demo 的条目，等待 5 秒后刷新并确认存在"

# 带文件上传的表单
artemis-web run "打开 https://example.com/upload，上传 /path/to/file.pdf 并确认上传成功"
```

## CLI 使用

| 命令 | 说明 |
|---|---|
| `run "<goal>"` | 执行自然语言 Web 任务 |
| `status <task_id>` | 查看任务状态 |
| `inspect <task_id> [--step N]` | 查看轨迹步骤或单步详情 |
| `report <task_id> [--open]` | 生成/打开报告（md、json、html） |
| `generate <task_id> --output <path>` | 生成 pytest + Playwright 测试代码 |
| `replay <task_id>` | 按 trace 回放动作，不调用模型 |
| `extract <url>` | 查看页面元素提取结果 |
| `diagnose` | 检查 Python、浏览器、API Key 与目录 |
| `mcp` | 以 stdio 启动 MCP Server |
| `install-browser` | 安装配置的 Playwright 浏览器 |

示例：

```bash
artemis-web run "打开 https://example.com 并读取页面标题" --headed
artemis-web status web_123
artemis-web inspect web_123 --step 3
artemis-web report web_123 --open
artemis-web report web_123 --format json
artemis-web replay web_123 --headed
```

## MCP / IDE 集成

启动 MCP Server：

```bash
artemis-web mcp
```

IDE 配置示例（将 `<path-to-artemis-web>` 替换为环境中的 `artemis-web`
可执行文件路径）：

```json
{
  "mcpServers": {
    "artemis_web": {
      "command": "<path-to-artemis-web>",
      "args": ["mcp"],
      "env": {
        "OPENAI_API_KEY": "your-api-key",
        "OPENAI_BASE_URL": "https://your-openai-compatible-endpoint/v1",
        "OPENAI_MODEL": "your-model"
      }
    }
  }
}
```

主要 MCP 工具：

- `web_run_task` / `web_get_task_status` / `web_stop_task`
- `web_get_page_state` / `web_inspect_trace`
- `web_get_report` / `web_generate_test` / `web_replay_task`
- `web_list_tasks` / `web_diagnose`
- `web_resume_task`（人工接管恢复）

修改 `.env` 或 MCP 配置后需要重启 MCP Server。

## 配置

主要配置位于 `.env`（参考 `.env.example`）：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `OPENAI_API_KEY` | 空 | OpenAI 兼容接口密钥 |
| `OPENAI_BASE_URL` | 空 | 接口地址 |
| `OPENAI_MODEL` | `gpt-4o-mini` | 模型名称 |
| `OCR_MODEL` | 空 | 可选 OCR 模型；留空复用任务模型 |
| `BROWSER_HEADLESS` | `true` | 默认无头模式 |
| `BROWSER_ENGINE` | `chromium` | `chromium` / `firefox` / `webkit` |
| `TASK_TIMEOUT_SECONDS` | `600` | 任务总超时 |
| `ARTEMIS_WEB_STAGNATION_STEPS` | `3` | 无进展停止阈值；`0` 关闭 |
| `ARTEMIS_WEB_TASK_MEMORY` | `true` | 任务记忆与重复填写跳过 |
| `ARTEMIS_WEB_FINISH_CHECK` | `true` | 独立完成校验 |
| `ARTEMIS_WEB_BLOCK_PAGE_DETECTION` | `true` | 反爬页面快速失败 |
| `ARTEMIS_WEB_VISION_MODE` | `off` | `off` / `always` / `on_demand` |
| `ARTEMIS_WEB_CUSTOM_JS_ENABLED` | `false` | 启用自定义 JS 提取器 |
| `ARTEMIS_WEB_CUSTOM_JS_DIR` | `./filters` | 存放 `custom_extractor.js` 的目录 |
| `ARTEMIS_WEB_TRACE_MODE` | `actions` | `full` / `actions` / `off` |
| `ARTEMIS_WEB_VIDEO_ENABLED` | `true` | 是否录制浏览器视频 |

完整配置说明见 `.env.example` 与 `src/artemis_web/config/settings.py`。

自定义 JS 提取器：

```bash
mkdir -p filters
cp filters/custom_extractor.example.js filters/custom_extractor.js
```

然后在 `.env` 中设置 `ARTEMIS_WEB_CUSTOM_JS_ENABLED=true`。文件必须返回固定
元素契约，详见 `filters/README.md`。

## 任务记忆与表单处理

任务记忆用于防止智能体忘记已经完成的操作：

- 输入框已有值时，元素行显示 `value="..."`。
- 已填字段状态从 `pending` 转为 `verified`；页面重置为空时记为
  `not_persisted`。
- 同一字段重复写入相同值会被自动跳过。
- 密码等敏感字段显示为 `***`，不保存明文。
- 记录未生效尝试，避免重复使用无效交互方式（例如日期控件忽略 `fill`）。
- 模型可在任意动作顶层附加可选 `memory` 字段；最近进度笔记在历史压缩后仍保留。

## 产物与报告

每个任务写入 `traces/<task_id>/`：

```text
traces/<task_id>/
├── status.json
├── trace.json
├── report.html
├── report.md
├── report.json
├── notes/output.md
├── screenshots/
├── dom/
├── steps/
└── playwright/
```

打开 `report.html` 可查看：

- 步骤时间线：动作、目标、结果、耗时与页面提示
- 截图灯箱：上一张/下一张、键盘与滑动切换
- 失败筛选与搜索
- 完成校验拦截原因与缺少的证据
- 录屏播放与深浅色主题

## 测试代码生成与回放

基于成功任务生成可运行的 pytest 测试代码：

```bash
artemis-web generate <task_id> --output tests/generated/test_login.py --verify
```

`--verify` 会用 pytest 运行生成用例。生成代码使用同步 Playwright API，支持
iframe 前缀、XPath 消歧、页面断言与 `read(alerts)`。

不调用模型回放已有 trace：

```bash
artemis-web replay <task_id> --headed
```

回放遇到第一个失败步骤即停止，并返回失败步骤序号。

## 常见问题

- **环境自检失败**：运行 `artemis-web diagnose` 按提示处理；浏览器缺失时运行
  `artemis-web install-browser`。
- **模型鉴权或额度错误**：检查 `.env` 中的 `OPENAI_API_KEY`、
  `OPENAI_BASE_URL`、`OPENAI_MODEL`；修改后重启 MCP Server。
- **任务因 `no_progress` 停止**：用 `artemis-web inspect <task_id>` 查看最后
  几步；滚动和页面变化已纳入进度判断，但重复的无效动作仍会触发保护。
- **验证码或人工确认**：使用 `--headed --takeover`，或让模型调用
  `request_human`；CLI 会在人工处理完成后等待回车继续。
- **自定义 JS 未生效**：确认 `ARTEMIS_WEB_CUSTOM_JS_ENABLED=true`，且
  `<ARTEMIS_WEB_CUSTOM_JS_DIR>/custom_extractor.js` 存在。
- **进程退出或浏览器关闭异常**：参考 `.env.example` 与
  `src/artemis_web/config/settings.py` 中的超时配置；CLI 默认在写完报告后强制退出。

## 文档

完整文档位于 [`docs/zh-CN/`](docs/zh-CN/README.md)：

- [入门](docs/zh-CN/README.md#入门)
- [使用指南](docs/zh-CN/README.md#使用指南)
- [参考](docs/zh-CN/README.md#参考)
- [开发](docs/zh-CN/README.md#开发)

英文文档：[`docs/`](docs/README.md)。

项目文档：[贡献指南](CONTRIBUTING.md) · [安全策略](SECURITY.md) ·
[行为准则](CODE_OF_CONDUCT.md) · [变更日志](CHANGELOG.md)。

## 项目结构

```text
src/artemis_web/
├── config/        配置与路径
├── utils/         日志
├── drivers/       Playwright 驱动
├── perception/    DOM 提取、过滤、定位、稳定等待
├── tools/         动作工具
├── llm/           OpenAI 兼容客户端与动作 Schema
├── memory/        步骤记录、任务记忆与历史压缩
├── agents/flash/  Flash 执行循环
├── trace/         trace 存储、记录、回放
├── reporting/     Markdown/HTML/JSON 报告
├── codegen/       pytest 测试代码生成
├── runtime/       任务注册表与人机协同
├── mcp/           MCP Server
└── cli/           命令行
```

## 开发与测试

安装开发依赖并运行离线测试：

```bash
pip install -e ".[dev]"
pytest tests \
  --ignore=tests/integration/test_ceshiren_live.py \
  --ignore=tests/integration/test_yunxi_live.py
```

真实站点测试需要配置 `.env`，并可能执行真实操作：

```bash
pytest tests/integration/test_ceshiren_live.py -v -s
```

约定：

- 不要提交 `.env` 或 API Key。
- `traces/`、`logs/` 与 `tests/generated/` 是运行产物，不参与离线测试收集。
- 行为变更时同步更新 `README.md` / `README.zh-CN.md`。
- Commit 信息使用简体中文，格式为 `类型: 描述`。

## 贡献与安全

欢迎提交 Issue 和 Pull Request。提交 PR 前请：

1. 保持改动聚焦，遵循现有架构和代码风格。
2. 为新功能补充或更新测试。
3. 运行离线测试，并说明未执行的测试。
4. 不要在 Issue、trace、截图或日志中包含密钥、Token 或敏感业务数据。

安全相关问题请避免在公开 Issue 中粘贴密钥或可利用细节。

## 发布打包

推送版本标签（例如 `v0.1.0`）会触发 GitHub Actions 工作流
`.github/workflows/release.yml`：

1. 使用 `python -m build` 构建源码包与 wheel；
2. 将构建产物上传为 workflow artifact；
3. 创建 GitHub Release 并附加构建文件。

本地创建发布标签：

```bash
git tag v0.1.0
git push origin v0.1.0
```

## 许可证

本项目采用 [MIT + NO CLAUDE License (MITNC-1.0)](LICENSE)，
SPDX 标识：`LicenseRef-MITNC-1.0`。
