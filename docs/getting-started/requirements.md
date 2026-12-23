# Requirements

English | [简体中文](../zh-CN/getting-started/requirements.md)

[Back to documentation index](../README.md)

## Software

- Python 3.11 or newer
- `pip` and `venv`
- Git (when installing from source)
- Playwright browser binaries:
  - Chromium by default (`artemis-web install-browser`)
  - `firefox` / `webkit` when `BROWSER_ENGINE` is changed

## Model Service

ARTEMIS Web uses an OpenAI-compatible Chat Completions API:

- `OPENAI_API_KEY`
- `OPENAI_BASE_URL`
- `OPENAI_MODEL`

The model must be able to return JSON action objects. A multimodal model is
required only for vision mode and OCR unless a separate OCR model is configured
with `OCR_MODEL`, `OCR_BASE_URL`, and `OCR_API_KEY`.

## Operating System and Display

- macOS, Linux, and Windows are supported by the underlying Playwright stack.
- Headless mode works without a display server.
- Headed mode (`--headed` or `BROWSER_HEADLESS=false`) requires a desktop session
  or a virtual display.
- Human takeover requires headed mode.

## Disk and Network

- Disk space for screenshots, DOM snapshots, trace files, and optional video
  recordings under `ARTEMIS_WEB_TRACES_DIR` (default `./traces`).
- Network access from the machine running ARTEMIS Web to the model endpoint and
  to the target Web application.
- The browser runs locally; no remote browser service is required.

## Optional Tools

- An OCR-capable multimodal model for `ocr` and `solve_captcha`
- A display server for headed runs on Linux CI (for example Xvfb)
