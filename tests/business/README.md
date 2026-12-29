# 外部站点业务测试（Business Tests）

本目录包含 **18 条自然语言业务任务**（每个站点 1 条）：15 个真实公开业务站点与
3 个嵌套 iframe 专项站点。测试采用**方案 1：CLI 子进程执行**，
统一通过 `artemis-web run "<自然语言目标>"` 驱动 ARTEMIS Web 完成任务，
再读取任务状态与生成的报告做结果断言。

测试文件只描述自然语言目标与结果断言，**禁止编写任何页面定位或浏览器操作代码**
（如定位器、选择器、frame 定位、`page.*` 操作等）。关于旧版定位器测试的历史报告见
[REPORT.md](REPORT.md)，该报告仅作历史记录保留，不代表当前实现。

## 运行前提

- 使用项目虚拟环境 `/Users/jaxon/Code/Venv/artemis_web`。
- 需要项目根目录存在真实可用的 `.env` 模型配置（真实 LLM 调用会产生费用）。
- 需要可访问外部互联网站点；无需额外下载浏览器，沿用本机已有浏览器缓存。
- 每条任务默认任务预算为 840 秒、子进程硬超时 900 秒（至少比任务预算多 60 秒
  收尾余量）；helper 会为子进程设置 `TASK_TIMEOUT_SECONDS=840`（若环境变量已有
  更大值则沿用，且硬超时自动提升为 `TASK_TIMEOUT_SECONDS + 60`）与
  `PYTHONUNBUFFERED=1`，并关闭标准输入（`stdin=DEVNULL`），避免人工接管时卡住。
  硬超时先发送 `SIGTERM` 让 CLI 优雅保存状态、步骤与报告，短暂等待后再强杀。
  50+ 步长流程用例可通过 `run_natural_task(..., task_timeout_seconds=1800)` 单独
  提升任务预算，硬超时自动保持为任务预算加 60 秒余量（1860 秒）。
- 测试只使用一次性随机假数据（注册类站点通过 `unique_suffix` 生成唯一后缀），
  不填写真实个人信息，不提交真实支付。

## 运行方式

业务测试全部标记为 `business`，**默认跳过**，不影响离线测试套件：

```bash
# 默认 collection：应收集 18 条
/Users/jaxon/Code/Venv/artemis_web/bin/pytest tests/business --collect-only -q

# 默认运行：应全部 skipped
/Users/jaxon/Code/Venv/artemis_web/bin/pytest tests/business -q

# 开启并运行全部业务任务（耗时长、会产生模型费用，建议先单站点运行）
/Users/jaxon/Code/Venv/artemis_web/bin/pytest tests/business --run-business -q

# 通过环境变量开启（与 --run-business 等效）
RUN_BUSINESS_TESTS=1 /Users/jaxon/Code/Venv/artemis_web/bin/pytest tests/business -q

# 单站点运行
/Users/jaxon/Code/Venv/artemis_web/bin/pytest tests/business/test_saucedemo.py --run-business -q -s
```

默认跳过时，`tests/business/conftest.py` 统一为业务用例添加 `skip` 标记，原因说明
需要真实模型与外部网络，并提示使用 `--run-business` 或 `RUN_BUSINESS_TESTS=1`。

## 公共实现与产物

- `tests/business/helpers.py`
  - `TaskOutcome`：任务 ID、状态、总结、步数、错误、trace 目录、报告路径、
    退出码以及 CLI 原始输出。
  - `run_natural_task(goal, *, timeout_seconds=900, task_timeout_seconds=None)`：
    1. 定位项目根目录与 `artemis-web` 可执行文件（优先当前 Python 解释器同目录，
       其次 `PATH`）；找不到时测试失败并给出清晰错误；
    2. 以子进程执行 `[artemis-web, "run", goal]`，工作目录为项目根目录；
    3. 去除 ANSI 转义后从 stdout 解析 `任务已启动：web_...` 中的任务 ID；
       解析失败时回退查找 `traces/` 下本次新生成的最新任务目录；
    4. 读取 `traces/<task_id>/status.json`，定位同目录下
       `report.html`、`report.md`、`report.json`。
- `tests/business/conftest.py`
  - 保留 `--run-business` 选项与 `RUN_BUSINESS_TESTS=1` 环境变量开关；
  - 未开启时对 `tests/business/` 下全部用例统一 `skip`；
  - 提供 `unique_suffix` fixture（8 位随机十六进制后缀）；
  - 不再配置任何 Playwright 页面 fixture。
- 结果断言：
  - 普通成功用例断言 `outcome.exit_code == 0`、`outcome.status == "success"`、
    `outcome.report_html.exists()`；
  - 失败信息仅输出 task_id、status、summary、exit_code、报告路径与截断后的
    stderr，不把完整任务输出全部塞入失败信息。
- 报告产物位于 `traces/<task_id>/`：`report.html`、`report.md`、`report.json`，
  以及 trace 与截图等过程文件。`traces/` 属于运行产物，不提交到仓库。

## 18 条自然语言站点任务

| 文件 | 站点 | 任务目标 | 预期结果与报告 |
| --- | --- | --- | --- |
| `test_saucedemo.py` | [SauceDemo](https://www.saucedemo.com/) | 标准用户登录 → 价格从高到低排序 → 加购前两件商品 → 购物车确认 → Checkout/Finish 下单 | 出现 `Thank you for your order!`；生成 `traces/<task_id>/report.html` |
| `test_orangehrm.py` | [OrangeHRM Demo](https://opensource-demo.orangehrmlive.com/web/index.php/auth/login) | Admin 登录 → PIM Add Employee（`Auto` / `Biz<suffix>`）→ 保存 → Employee List 搜索 | 员工列表中检索到该员工；生成报告 |
| `test_parabank.py` | [ParaBank](https://parabank.parasoft.com/parabank/index.htm) | 注册 `parabank_<suffix>` → 开立储蓄账户 → Transfer Funds 转账 $10 → 校验余额与流水 | 出现 `Transfer Complete!`，余额与流水匹配；生成报告 |
| `test_conduit.py` | [Conduit](https://conduit.bondaracademy.com/) | 注册 `auto_biz_<suffix>` → New Article（标题含 suffix、正文、标签 `automaton`）→ 详情页与 My Posts 校验 | 详情页与 My Posts 列表出现新文章；生成报告 |
| `test_automation_exercise.py` | [Automation Exercise](https://automationexercise.com/) | 注册 `AutoBiz<suffix>` → 搜索 `Blue Top` → 数量 2 加购 → 购物车校验 | 购物车为 Blue Top、数量 2、总价 Rs. 1000；生成报告 |
| `test_globalsqa_banking.py` | [GlobalSQA Banking](https://www.globalsqa.com/angularJs-protractor/BankingProject/) | Bank Manager Login → Add Customer（`Auto` / `Biz<suffix>`）→ Open Account → Customer Login → Deposit 100 → Transactions 校验 | 存款成功且交易记录可见；生成报告 |
| `test_advantage_shopping.py` | [Advantage Online Shopping](https://www.advantageonlineshopping.com/) | 打开首页等待 SPA → LAPTOPS → HP Chromebook → 数量 2 加购 → 购物车名称/数量/价格校验 | 购物车名称、数量 2 与价格 `$599.98` 正确，不支付；生成报告 |
| `test_expand_notes.py` | [Expand Testing Notes](https://practice.expandtesting.com/notes/app) | 注册 `auto+<suffix>@example.com` → 新建 Work 笔记（标题含 suffix）→ 编辑标题 → 列表校验 | 列表显示更新后的标题与描述；生成报告 |
| `test_mercury_tours.py` | [Mercury Tours](https://demo.guru99.com/test/newtours/) | 注册 `auto_biz_<suffix>` → SIGN-ON 登录 → Flights New York→San Francisco 往返查询 | 有可用航班则按成功断言；无座位时如实记录并 xfail（见下文） |
| `test_demoqa.py` | [DemoQA](https://demoqa.com/automation-practice-form) | Practice Form 填写 Auto/Test/邮箱/性别/手机/日期/科目/爱好/地址/NCR Delhi → Submit | 确认弹窗字段与填写内容一致；生成报告 |
| `test_testmu_playground.py` | [TestMu AI Selenium Playground](https://www.testmuai.com/selenium-playground/) | Simple Form 输入 `Hello Artemis` 回显 → Drag & Drop Sliders 第一个滑块调到 95 | 表单回显正确且滑块值为 95；生成报告 |
| `test_demoqa_nested_frames.py` | [DemoQA Nested Frames](https://demoqa.com/nestedframes) | 确认 main → `#frame1` → 子 frame 三层嵌套、读取各层文本、刷新后再确认 | 三层嵌套结构、`Parent frame` / `Child Iframe` 文本与刷新恢复均正确；生成报告 |
| `test_testmu_nested_frames.py` | [TestMu AI Nested Frames](https://www.testmuai.com/selenium-playground/nested-frames/) | 确认 4 个同级 frame（top/left/right/bottom）且 `frame-right` 内嵌 `frame-inner`，校验内容与层级并刷新恢复 | 4+1 frame 内容、层级与刷新恢复均正确；生成报告 |
| `test_globalsqa_frames_windows.py` | [GlobalSQA Frames And Windows](https://www.globalsqa.com/demo-site/frames-and-windows/) | 安全处理 Google vignette 广告遮罩（不点击广告）→ iFrame 标签等待懒加载并确认 Trainings 内容、尝试点击培训链接 → New Tab/New Window 点击 `Click Here` 验证新页面打开/关闭 | iframe 内容加载与链接导航正确，新页面按实际能力打开/关闭；生成报告 |
| `test_moodle.py` | [Moodle Demo](https://school.moodledemo.net/login/index.php) | manager 创建课程并在 Faculty of Education 分类下选课加入 Jeffrey Sanders（Teacher）与 Barbara Gardner（Student）→ teacher 添加 Page、Assignment（100 分）与 3 题 Quiz → student 阅读内容、提交作业并完成测验 → teacher 批改 90 分并核对 Gradebook | 三角色流程、作业成绩 90 与测验 3 题正确结果均可见；生成报告 |
| `test_suitecrm.py` | [SuiteCRM Demo](https://demo.suiteondemand.com/index.php?action=Login&module=Users) | 创建 Account / Contact / Lead / Opportunity / Quote → 创建关联商机的 Task / Call / Meeting → 商机阶段依次推进至 Closed Won → 检查客户关联记录与各模块按后缀搜索 | 各模块记录创建与关联正确，商机阶段为 Closed Won、金额 25000；生成报告 |
| `test_dolibarr.py` | [Dolibarr Demo](https://demo.dolibarr.org/public/demo/index.php) | 选择 manufacturing 演示配置 → 创建 Third party / Contact / Product → 报价单 Validate → 转 Sales order → 转 Customer invoice（Payment Terms 为空时先 Set Payment Terms 再 Validate）→ 登记收款 → 创建 Project 与 Task 并复核关联金额状态 | 报价、订单、发票、收款闭环与项目任务关联一致；生成报告 |
| `test_snipeit.py` | [Snipe-IT Demo](https://demo.snipeitapp.com/login) | 创建 Location / Supplier / Manufacturer / Category / Model / User / Asset → Checkout 并验证用户资产 → 配件领用与许可 Seat 分配 → Audit → Check in 并核对 History/Activity | 资产生命周期状态、配件与许可剩余数量及审计归还记录正确（DEMO MODE 限制如实记录）；生成报告 |

## Mercury Tours 外部无座位处理

Mercury Tours 演示站当前可能对所有航班查询返回 `No Seats Avaialble`（无可用座位），
无法进入选座、乘客信息或订票确认流程。任务目标要求模型在遇到该情况时如实以
`failed` 结束，并在总结中写明页面显示的无座位信息，不得伪造订票成功。

`test_mercury_tours.py` 的处理逻辑：

- 若 `outcome.status == "failed"` 且 `summary` 包含 `No Seats`（兼容原站拼写
  `No Seats Avaialble`）或中文无座位说明：先确认 `report.html` 存在，再调用
  `pytest.xfail(...)` 并说明外部原因；
- 若任务成功：按普通成功用例断言；
- 其他失败原因（模型调用失败、网络错误、任务超时等）：按普通失败处理，不放行。

## Dolibarr 发票验证说明

Dolibarr 演示站在发票 `Validate` 后可能仍保持 `Draft` 状态，并在页面出现
`BLOCKEDLOG_HMAC_KEY` 一类警告。任务目标已补充在验证前检查 Payment Terms：
若为空则先点击 `Set Payment Terms`，选择页面实际可用的默认/立即付款条件并保存，
再执行 `Validate`；若验证仍因演示站外部 HMAC 配置失败，任务要求如实记录页面
提示并以实际状态结束，不重复重试相同操作、不修改站点全局设置、不伪造成功。
该站点发票验证结果等待后续获得可用演示站环境后再执行核验。

## 编写约定

1. 每个测试文件只包含一条业务任务：简体中文自然语言 goal 字符串、
   `outcome = run_natural_task(goal)` 与结果断言（Mercury 另含 xfail 判断）。
2. goal 以正常用户步骤描述「打开 xx → 输入 xx → 点击 xx → 验证 xx → 完成后以
   success 结束并总结结果」；注册类站点使用 `unique_suffix` 生成唯一数据。
3. **禁止**在测试中编写页面定位器、选择器、frame 定位、`page.*` 操作或任何
   浏览器自动化代码；测试不直接依赖 pytest-playwright，也不需要 `page` fixture。
4. 测试函数 docstring 使用简体中文说明业务场景；所有测试使用
   `pytestmark = pytest.mark.business`。
5. 不得通过修改业务目标或放宽断言来伪造通过；外部站点限制应如实记录并在
   README/报告中说明。

## 超时与失败排查

1. 先单站点运行并加上 `-s`，查看 helper 打印的 task_id、status 与报告路径。
2. 打开 `traces/<task_id>/report.html`、`report.md` 或 `report.json` 查看任务
   执行过程与失败原因；也可使用 `artemis-web status <task_id>` 查看状态。
3. 失败信息已包含 task_id、status、summary、exit_code 与报告路径，可据此定位是
   模型调用、外部站点改版、网络问题还是任务目标描述不清。
4. 外部演示站可能维护、限流或改版；确认页面实际行为后再调整自然语言目标，
   不要在测试中引入定位器代码绕过模型执行。
5. 若需单独增加 timeout，可通过环境变量 `TASK_TIMEOUT_SECONDS` 设置更大的值
   （helper 任务预算至少 840 秒，子进程硬超时至少比任务预算多 60 秒），或在
   `run_natural_task` 调用时传入 `timeout_seconds` / `task_timeout_seconds`，
   其中 `task_timeout_seconds` 仅提升任务自身预算，子进程硬超时仍自动多加 60 秒。
   4 条新增 50+ 步长流程用例均使用 `task_timeout_seconds=1800`（硬超时 1860 秒），
   既有 14 条用例保持默认 840 / 900 秒不变。
