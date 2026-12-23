# 安装

[English](../../getting-started/installation.md) | 简体中文

[返回文档首页](../README.md)

## 1. 克隆仓库

```bash
git clone <repository-url>
cd artemis_web
```

## 2. 创建虚拟环境

```bash
python3.11 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
```

## 3. 安装项目

开发环境：

```bash
pip install -e ".[dev]"
```

普通使用：

```bash
pip install -e .
```

## 4. 安装浏览器

```bash
artemis-web install-browser
```

等价于安装 `BROWSER_ENGINE` 配置的 Playwright 浏览器（默认 Chromium）。

## 5. 配置 `.env`

```bash
cp .env.example .env
```

编辑 `.env`，至少设置：

```dotenv
OPENAI_API_KEY=your-api-key
OPENAI_BASE_URL=https://your-openai-compatible-endpoint/v1
OPENAI_MODEL=your-model
```

可选 OCR 模型：

```dotenv
OCR_MODEL=your-vision-model
# OCR_BASE_URL、OCR_API_KEY 为空时复用 OPENAI_*。
```

禁止提交 `.env` 或 API Key。

## 6. 验证环境

```bash
artemis-web diagnose
```

该命令检查 Python 版本、浏览器可执行文件、API Key、自定义 JS 配置以及 trace
目录可写性。

## 更新

拉取新代码后：

```bash
pip install -e ".[dev]"
artemis-web install-browser
artemis-web diagnose
```
