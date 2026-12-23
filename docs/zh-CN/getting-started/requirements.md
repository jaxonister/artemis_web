# 环境要求

[English](../../getting-started/requirements.md) | 简体中文

[返回文档首页](../README.md)

## 软件要求

- Python 3.11 或更高版本
- `pip` 与 `venv`
- Git（从源码安装时）
- Playwright 浏览器：
  - 默认 Chromium（`artemis-web install-browser`）
  - 修改 `BROWSER_ENGINE` 时可使用 `firefox` / `webkit`

## 模型服务

ARTEMIS Web 使用 OpenAI 兼容的 Chat Completions 接口：

- `OPENAI_API_KEY`
- `OPENAI_BASE_URL`
- `OPENAI_MODEL`

模型需要能够返回 JSON 动作对象。视觉模式和 OCR 需要支持图片输入的模型，或通过
`OCR_MODEL`、`OCR_BASE_URL`、`OCR_API_KEY` 单独配置 OCR 模型。

## 操作系统与显示环境

- 底层 Playwright 支持 macOS、Linux 和 Windows。
- 无头模式不需要显示服务器。
- 有头模式（`--headed` 或 `BROWSER_HEADLESS=false`）需要桌面环境或虚拟显示。
- 人工接管必须使用有头模式。

## 磁盘与网络

- 为 `ARTEMIS_WEB_TRACES_DIR`（默认 `./traces`）下的截图、DOM 快照、trace 文件和
  可选录屏预留磁盘空间。
- 运行机器需要能访问模型接口和目标 Web 应用。
- 浏览器在本地运行，不依赖远程浏览器服务。

## 可选工具

- 支持图片输入的多模态模型，用于 `ocr` 和 `solve_captcha`
- Linux CI 有头运行所需的显示服务器（例如 Xvfb）
