# ARTEMIS Web

[English](README.md) | 简体中文

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](LICENSE)

> 参考 ARTEMIS 思路、以 Playwright 为底层引擎的 Web 自动化系统。

## 功能介绍

- 用自然语言下达 Web 任务，AI 自主观察页面、执行点击/输入/跳转并自检。
- 默认不限制步数，任务执行到 `finish` 或触发总超时/无进展/重复动作保护；
  需要调试时可显式设置步数上限。
- 性能优化：trace 默认 `actions`（只记动作时间线），自定义 JS 按 frame
  批量补全元素字段，普通点击反馈等待 800ms 并在 DOM 变化时提前结束。
- 常规动作齐全：fill/type/clear/upload、click/double_click/right_click/long_press、
  click_sequence、batch、hover/drag/swipe、select/check、dismiss_overlays、
  navigate/history/reload/tabs、scroll、wait、read、assert、screenshot。
- 确定流程可用 `batch` 一次执行多步；多个广告弹窗可用 `dismiss_overlays`
  一次关闭；任务 trace 可通过 `replay` 固定脚本回放，无需再次调用模型。
- DOM/可访问性树优先的元素感知，截图兜底；交互元素优先、弹窗子树优先，
  交互/文本配额可配置。
- 可选自定义 JS 提取器：开启后先执行 `filters/custom_extractor.js`，
  由 JS 返回最终元素集合，内置逻辑只补全定位与字段；瞬时空页先等待就绪
  并重试，仍为空/结构非法才失败；单个元素失效只丢弃该元素。
- 多级语义定位（test_id → role/name → label → placeholder → text → CSS → XPath），
  多命中先按可见性过滤，再用唯一 CSS/XPath 消歧；名称校验兼容
  `aria-label`、可见文本与 `placeholder`；坐标兜底仅限 canvas。
- 反爬/安全验证页窄范围识别：命中 Whaleguard、百度安全验证、滑块等标记时
  直接返回 `anti_bot_blocked`，不请求模型；普通登录页的验证码不会误判。
- 单次点击被弹窗遮挡时，自动关闭非表单弹窗并重试一次；浏览器关闭步骤
  带超时保护，避免任务结束后进程挂起。
- 兼容模型先输出思考/试错 JSON、再输出正式动作；多个 JSON 候选取最后一个
  可解析对象。任务总超时带硬保护，单步卡住也会失败退出。
- `finish(success)` 前由独立模型校验目标、轨迹与最终页面证据；证据不足会
  要求继续执行，避免“未操作却宣布成功”。
- 原生 prompt 用 `click(dialog_text=...)` 输入；iframe 正文用
  `read(frame_index=N)`；表格用 `read(kind="table")`；隐藏弹窗不会挡住正文读取。
- 支持 `draggable` 元素拖拽与 `input[type=range]` 直接设值；CLI 终态后
  强制退出，避免浏览器关闭协程拖住进程。
- 图片 OCR：`ocr` 提取图片文字，`solve_captcha` 识别输入框旁图片并填入；
  默认复用当前模型，也可通过 `OCR_MODEL` 单独配置视觉模型。
- 页面提示/告警提取 + 提交后反馈等待；自动排除页头/页脚/导航与链接噪音，
  每帧按级别保留有限条数；支持 `read(alerts)`、
  `assert alert_contains` / `no_error_alert` 等页面级断言。
- 新标签页安全切换：等新页加载完成后再切当前页，快照全程锁定同一页面对象，
  避免抽到刚打开的空 DOM。
- ref 按元素身份跨快照复用：轮播/广告变动不会让整批编号漂移；
  重复动作与无进展判定使用稳定目标身份，不会因 ref 变化而失效。
- 任务记忆：自动维护当前页已填字段（待确认/已验证/敏感隐藏/未生效/已清空）、
  未生效尝试与模型进度记忆，注入提示词 `<task_memory>`；元素列表显示
  `value="..."`（敏感字段为 `***`）；同字段同值重复填写自动跳过，
  历史压缩保留目标名称、填写值、结果与模型 `memory`。
- 支持可选顶层 `memory` 字段记录每步关键事实；历史较早步骤摘要保留
  目标、填写值、结果与 `memory`，敏感值脱敏。
- `scroll(to="top"/"bottom")` 可滚动内部滚动容器与整页；滚动参数与页面/
  容器滚动位置纳入无进展判定，合法滚动不会被误判为无进展。
- 自绘控件识别：无文本的复选框/单选框/开关按类名补名，输入框退回
  placeholder 命名；`check` 对自绘控件回退为点击并读取选中状态。
- 可选视觉模式（`off` / `always` / `on_demand`）：模型可看到当前截图，
  支持 `click_xy` 坐标兜底；默认关闭。
- 每一步留下 trace（截图、DOM、动作、结果、定位策略、页面提示），支持回放；
  被操作元素会在步骤截图中用红框标出。
- 多标签页任务按当前活动页面选择录屏，避免报告展示旧页面视频。
- 报告对齐 ARTEMIS：`notes/output.md`、增强版 `report.md`、交互式
  `report.html`（失败筛选、搜索、折叠、性能概览、截图灯箱
  （上一张/下一张、键盘与滑动）、完成校验拦截原因、长内容折叠、
  录屏播放、深浅色/打印）、机器可读 `report.json`。
- 成功路径可生成 pytest + 同步 Playwright 测试代码：支持 iframe 前缀、
  XPath 消歧、原生/自绘勾选、页面级断言与 `read(alerts)`。
- 通过 MCP Server 接入 IDE，同时提供 CLI。
- 遇到验证码/短信/扫码等需要人工处理的场景，模型可请求人工接管，
  处理完成后原地继续。

## 文档

- [系统设计](doc/系统设计.md)
- [配置与日志](doc/配置与日志.md)
- [浏览器驱动](doc/浏览器驱动.md)
- [页面感知与过滤](doc/页面感知与过滤.md)
- [元素操作](doc/元素操作.md)
- [Flash 执行引擎](doc/Flash执行引擎.md)
- [Trace 与报告](doc/Trace与报告.md)
- [测试代码生成](doc/测试代码生成.md)
- [MCP 接口](doc/MCP接口.md)
- [CLI 使用](doc/CLI使用.md)
- [实施计划](docs/superpowers/plans/2026-11-08-artemis-web.md)

## 快速开始

```bash
# 使用项目虚拟环境
/Users/jaxon/Code/Venv/artemis_web/bin/python -m pip install -e ".[dev]"
/Users/jaxon/Code/Venv/artemis_web/bin/artemis-web install-browser

cp .env.example .env
# 编辑 .env，填入 OPENAI_API_KEY / OPENAI_BASE_URL / OPENAI_MODEL

# 命令行执行任务
/Users/jaxon/Code/Venv/artemis_web/bin/artemis-web run "打开 https://example.com 首页并点击登录" --headed

# 或启动 MCP 服务供 IDE 调用
/Users/jaxon/Code/Venv/artemis_web/bin/artemis-web mcp

# 环境自检
/Users/jaxon/Code/Venv/artemis_web/bin/artemis-web diagnose

# 运行测试（真实站点用例需先配置 .env）
/Users/jaxon/Code/Venv/artemis_web/bin/python -m pytest tests -v

# 单独运行真实站点冒烟用例
/Users/jaxon/Code/Venv/artemis_web/bin/python -m pytest \
  tests/integration/test_ceshiren_live.py -v -s
```

`tests/integration/test_ceshiren_live.py` 会打开 https://ceshiren.com 执行一次真实任务，
不做结果断言；状态、trace 与报告保留在 `traces/live/` 下供人工查看。

## 项目结构

```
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
├── reporting/     Markdown/HTML 报告
├── codegen/       pytest 测试代码生成
├── runtime/       任务注册表与人机协同
├── mcp/           MCP Server
└── cli/           命令行
```

## 许可证

本项目采用 [MIT + NO CLAUDE License (MITNC-1.0)](LICENSE)，
SPDX 标识：`LicenseRef-MITNC-1.0`。
