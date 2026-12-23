# Installation

English | [简体中文](../zh-CN/getting-started/installation.md)

[Back to documentation index](../README.md)

## 1. Clone the Repository

```bash
git clone <repository-url>
cd artemis_web
```

## 2. Create a Virtual Environment

```bash
python3.11 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
```

## 3. Install the Package

For development:

```bash
pip install -e ".[dev]"
```

For regular use:

```bash
pip install -e .
```

## 4. Install the Browser

```bash
artemis-web install-browser
```

This is equivalent to installing the Playwright browser configured by
`BROWSER_ENGINE` (Chromium by default).

## 5. Configure `.env`

```bash
cp .env.example .env
```

Edit `.env` and set at least:

```dotenv
OPENAI_API_KEY=your-api-key
OPENAI_BASE_URL=https://your-openai-compatible-endpoint/v1
OPENAI_MODEL=your-model
```

Optional OCR model:

```dotenv
OCR_MODEL=your-vision-model
# OCR_BASE_URL and OCR_API_KEY fall back to OPENAI_* when empty.
```

Never commit `.env` or API keys.

## 6. Verify the Environment

```bash
artemis-web diagnose
```

The command checks the Python runtime, browser executable, API key presence,
custom JS configuration, and writable trace directory.

## Updating

After pulling new changes:

```bash
pip install -e ".[dev]"
artemis-web install-browser
artemis-web diagnose
```
