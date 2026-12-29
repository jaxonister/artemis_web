# 架构

[English](../../development/architecture.md) | 简体中文

[返回文档首页](../README.md)

## 整体流程

```text
任务目标（自然语言 + URL）
        │
        ▼
TaskRegistry ──► FlashRunner
                    │
                    ├─► PlaywrightDriver.snapshot()
                    │     ├─ 页面就绪与 DOM 稳定等待
                    │     ├─ 内置或按 frame 自定义 JS 元素提取
                    │     ├─ frame 元数据（父子/深度/name/src/srcdoc/bbox）
                    │     ├─ 按元素身份复用 ref
                    │     ├─ 页面提示与滚动位置签名
                    │     └─ 可选截图
                    │
                    ├─► TaskMemory.reconcile(snapshot)
                    ├─► build_step_prompt()（元素、<task_memory>、历史）
                    ├─► LLM complete_json() → parse_actions()
                    │     └─ 精简报错、安全归一化、解析熔断
                    ├─► 执行动作（driver；batch 校验失败拆单）
                    ├─► TaskMemory.record_action_result()
                    ├─► Transcript.add_step()
                    │     └─ 步骤 trace/status/steps/dom/截图增量落盘
                    └─► 安全保护（单步/任务超时、无进展、重复动作）
        │
        ▼
        driver.close()（含录屏封装/清单）→ TraceRecorder.finalize → Reporting
        │
        ▼
        Codegen / Replay
```

## 核心模块

- **驱动**（`drivers/playwright_driver.py`）：Playwright 异步 API、快照、动作、
  页面提示、frame 元数据/读取、对话框、trace/录屏与关闭超时。每个页面记录 opener
  与关闭监听：当前活动页（如自行 `window.close()` 的弹窗）关闭时，作废/取消该页
  待执行的自动切换任务，并优先回退到 opener，其次回退到最近一个未关闭的 context
  页面；关闭非活动标签页只更新页面列表。`snapshot()` 发现活动页已关闭时自动回退，
  遇到 `Target closed` 竞态自动切回后重试一次；全部页面关闭才视为无可用页面。多
  标签页 `videos.json` 仍正确标记当前活动页。
- **页面感知**（`perception/`）：DOM 提取、自定义 JS、过滤、多级定位、DOM 稳定等待、
  反爬页面识别与 OCR。
- **模型层**（`llm/`）：OpenAI 兼容客户端、Pydantic 动作 Schema、JSON 解析、提示词
  与测试假客户端。
- **记忆**（`memory/`）：步骤记录、历史压缩与任务字段记忆。
- **Flash 执行器**（`agents/flash/runner.py`）：单模型观察-决策-执行循环、动作执行、
  重试、完成校验与安全保护。
- **Trace 与报告**（`trace/`、`reporting/`）：持久化、回放数据、Markdown/HTML/JSON 报告。
- **代码生成**（`codegen/`）：从成功 trace 生成 pytest + 同步 Playwright 测试。
- **运行时**（`runtime/`）：任务注册表、浏览器会话、人机协同。
- **接口层**（`cli/`、`mcp/`）：Typer CLI 与 FastMCP Server。

## 完成校验

`finish(success)` 时，`FinishChecker` 使用独立模型调用核对目标、两段式压缩后的
步骤轨迹、最终页面正文/表格、frame 元数据与各子 frame 文本/表格读取结果以及
模型 summary。轨迹第一段为全步骤动作索引（按顺序列出每一步的动作/目标/状态与
简短摘要，`batch` 展开子动作），第二段为仅按动作类型与状态（`read`/`assert`/
失败/恢复/末尾步骤）筛选的关键步骤详细证据，`read` 超长保留首尾。两段分别使用
独立预算（约 20000 与 30000 字，总长约 50000 字）；超出预算时优先压缩摘要而不
丢失动作索引行，并在详细证据中插入带总步数的省略标记。校验提示词会传入总步数/
覆盖范围并说明动作索引中已执行的动作属于证据、成功动作需结合后续读取/最终
页面/frame 状态共同作为证据、frame 读取结果与主页面文本同等有效、summary 不能
单独作为完成依据。证据不足时记录 `finish_check` 步骤并继续循环；连续 3 次不通过
返回 `finish_unverified`。

## 安全保护

- 单步整体超时（`ARTEMIS_WEB_STEP_TIMEOUT_SECONDS`）与 `TaskRegistry` 中带清理
  余量的硬超时
- 每完成一步增量落盘；超时、取消或 CLI 收到 `SIGTERM`/`SIGINT` 时优雅收尾
  （状态、trace 与报告）。收尾严格按“补齐步骤记录 → 关闭驱动（含 context.close、
  录屏封装与清单）→ 写入终态 → 生成报告”执行，终态写入前不会暴露终态
- 连续动作解析失败熔断（连续 5 次或同类错误 3 次）
- `batch` 校验失败拆成单步执行且不重放已完成前缀
- 无进展检测：基于页面状态指纹（URL、标题、提示、滚动位置签名、元素/值摘要），
  不包含动作本身；连续 N 步无变化时失败并附带页面错误/警告文本
- 重复动作检测：基于稳定目标身份与目标状态（`value` / `checked`），滑块连续按键
  等状态推进的动作不会被误判重复，真正重复失败的动作仍会停止；同一无目标动作
  连续失败也会提前失败，连续无目标键盘输入达到阈值返回 `input_loop`
- 反爬/安全验证页检测：`anti_bot_blocked`（含快照上下文销毁失败后的拦截页）
- 浏览器关闭步骤超时与总关闭兜底超时，避免进程挂起；录屏缺失/空文件或关闭超时
  会被跳过并记录 warning
- CLI 等待 `TaskRegistry` 任务收尾与报告完成后再可选强制退出
