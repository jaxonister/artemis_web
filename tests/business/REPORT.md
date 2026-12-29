# artemis_web 外部站点业务测试报告

> **历史报告说明**：本文件记录的是旧版基于 pytest-playwright 定位器的业务测试
> 全量运行结果（2026-12-26，24 条用例）及 2026-12-27 的三站点补充记录，**仅作历史
> 存档保留**。当前 `tests/business/` 已全部替换为 14 条自然语言 CLI 子进程任务，
> 旧版定位器测试不再存在，本报告内容不代表当前测试实现或当前运行结果。当前实现与
> 运行方式见 [README.md](README.md)；本任务未伪造新的 14 条全量运行结果。

- 报告日期：2026-12-26
- 执行时间：2026-12-26 22:36:20 – 22:49:21（CST）
- 测试对象：`/Users/jaxon/Code/test_code/artemis_web`（`dev` 分支工作区）
- 测试框架：pytest + pytest-playwright（Playwright 同步 API）
- 运行环境：macOS，Python 3.11.11，虚拟环境 `/Users/jaxon/Code/Venv/artemis_web`
- 版本信息：pytest 9.2.0、pytest-playwright 0.10.0、playwright 1.64.1
- 浏览器：本机已有 Playwright Chromium 缓存（`chromium-1248` / `chromium_headless_shell-1248`，未下载新浏览器）
- 测试范围：11 个公开演示站点，共 24 条业务测试用例
- 原始日志：`/tmp/business_run_latest.log`

## 一、执行摘要

| 项目 | 结果 |
|---|---|
| 业务测试总数 | 24 |
| 通过 | 23 |
| 失败 | 0 |
| 预期失败（xfail） | 1 |
| 业务测试总耗时 | 780.80s（约 13 分 0 秒） |
| 本次执行命令退出码 | 0 |

唯一 xfail 仍为 Mercury Tours 订票主流程：外部演示站当前航班查询持续返回 `No Seats Avaialble`，无法进入选座、乘客/支付和订票确认页。该用例按实际外部状态标记为 xfail，未伪造通过。

本次任务仅执行业务测试套件，未重跑默认离线测试，也未重跑业务测试开关验证；相关历史记录见本文 6.3 节。

## 二、执行命令

```bash
# 本次全量业务测试（工作区 /Users/jaxon/Code/test_code/artemis_web）
/Users/jaxon/Code/Venv/artemis_web/bin/pytest tests/business --run-business -q -rx --durations=0
```

## 三、总体结果

- 全量执行结果：`23 passed, 1 xfailed, 1 warning in 780.80s (0:13:00)`
- 退出码：`0`
- 通过率：23/24 通过，1/24 按外部真实原因 xfail，0 失败
- xfail：
  - `tests/business/test_mercury_tours.py::test_mercury_tours_register_sign_on_and_flight_booking[chromium]`
  - 原因：Mercury Tours 演示站当前航班库存异常，查询返回 `No Seats Avaialble`（站点原文拼写），无法进入选座/乘客信息/支付/订票确认流程
- warning：
  - pytest-playwright 在 pytest 9 下的 `base_url` session fixture 弃用提示（`PytestRemovedIn10Warning`），不影响测试结果

## 四、逐站点结果

> 站点耗时取自本次 `--durations=0` 输出的用例 `call` 阶段耗时合计；各站点合计之和为 779.01s，与整体墙钟耗时 780.80s 的差异来自 fixture setup/teardown 及日志输出。

| # | 站点 | 测试文件 | 用例数 | 通过 | 失败 | xfail | 耗时（合计） | 覆盖场景 |
|---|---|---|---:|---:|---:|---:|---:|---|
| 1 | [SauceDemo](https://www.saucedemo.com/) | `test_saucedemo.py` | 3 | 3 | 0 | 0 | 10.01s | 标准用户排序→加购→购物车→结算→下单确认；锁定用户登录错误；问题用户商品图片 404 与排序异常显示 |
| 2 | [OrangeHRM Demo](https://opensource-demo.orangehrmlive.com/web/index.php/auth/login) | `test_orangehrm.py` | 2 | 2 | 0 | 0 | 173.44s | 管理员新增员工→编辑职位/状态→刷新持久化→搜索→删除；创建 ESS 用户→新用户登录菜单/权限差异→清理 |
| 3 | [ParaBank](https://parabank.parasoft.com/parabank/index.htm) | `test_parabank.py` | 2 | 2 | 0 | 0 | 35.20s | 注册→开户→转账双方余额校验→Bill Pay 扣款→流水查询；未登录访问、非法金额转账、刷新持久化、错误密码 |
| 4 | [Conduit](https://conduit.bondaracademy.com/) | `test_conduit.py` | 3 | 3 | 0 | 0 | 89.31s | 注册→发布文章→编辑→删除→持久化校验；评论/删除、收藏、关注及 Your Feed 验证；错误登录、重复注册、受限路由与 Settings 修改 |
| 5 | [Automation Exercise](https://automationexercise.com/) | `test_automation_exercise.py` | 2 | 2 | 0 | 0 | 150.97s | 注册→搜索→详情加购→购物车刷新持久化→结算下单→Order Placed→删除账号；Contact Us 上传附件/确认框；错误登录与重复注册 |
| 6 | [GlobalSQA Banking](https://www.globalsqa.com/angularJs-protractor/BankingProject/) | `test_globalsqa_banking.py` | 2 | 2 | 0 | 0 | 21.11s | 经理 Add Customer/Open Account/Customers 列表；客户 Deposit/Withdraw/超余额取款失败/Transactions/Logout 与角色视图 |
| 7 | [Advantage Online Shopping](https://www.advantageonlineshopping.com/) | `test_advantage_shopping.py` | 2 | 2 | 0 | 0 | 81.47s | 注册登录→分类商品→数量 2 加购→购物车修改数量/合计→Order Payment/支付方式页（不提交支付）→移除商品；错误登录、游客路由守卫、空购物车 |
| 8 | [Expand Testing Notes](https://practice.expandtesting.com/notes/app) | `test_expand_notes.py` | 2 | 2 | 0 | 0 | 56.85s | 注册登录→新建/分类筛选/编辑/搜索/持久化/删除；未登录访问重定向、错误登录、空字段校验、取消弹窗、重复注册 |
| 9 | [Mercury Tours](https://demo.guru99.com/test/newtours/) | `test_mercury_tours.py` | 2 | 1 | 0 | 1 | 45.66s | 注册→登录→航班查询/往返分支；错误凭证、未登录访问、单程/往返切换、返回重选；订票主流程因航班无库存 xfail |
| 10 | [DemoQA](https://demoqa.com/) | `test_demoqa.py` | 2 | 2 | 0 | 0 | 28.22s | Practice Form 全量填写/日期切月/Subjects 自动补全/上传/State-City/确认弹窗；空表单、非法邮箱手机、Alerts、Frames 等 |
| 11 | [TestMu AI Selenium Playground](https://www.testmuai.com/selenium-playground/) | `test_testmu_playground.py` | 2 | 2 | 0 | 0 | 86.77s | Simple Form、Slider、Checkbox、Dropdown、Alerts、iFrame、日期选择、Upload/Download、Table 排序/搜索/分页；滑块边界、取消弹窗、非法上传/日期、空态 |
|  | **合计** |  | **24** | **23** | **0** | **1** | **779.01s** |  |

## 五、逐用例耗时明细（按耗时降序）

> 数据来自本次 `--durations=0` 的 `call` 阶段耗时；`setup` 除 Advantage Shopping 下单用例 0.65s 外均为 0.03–0.05s，`teardown` 可见项均 ≤0.03s（其余 <0.005s 被 pytest 隐藏）。

| 排名 | 测试用例 | 站点 | 结果 | 耗时 |
|---:|---|---|---|---:|
| 1 | `tests/business/test_automation_exercise.py::test_automation_exercise_register_order_checkout_flow` | Automation Exercise | passed | 106.19s |
| 2 | `tests/business/test_orangehrm.py::test_orangehrm_ess_user_creation_and_menu_permissions` | OrangeHRM | passed | 102.99s |
| 3 | `tests/business/test_orangehrm.py::test_orangehrm_admin_employee_lifecycle` | OrangeHRM | passed | 70.45s |
| 4 | `tests/business/test_advantage_shopping.py::test_advantage_shopping_cart_checkout_flow` | Advantage Shopping | passed | 63.39s |
| 5 | `tests/business/test_testmu_playground.py::test_testmu_playground_controls_regression` | TestMu Playground | passed | 59.86s |
| 6 | `tests/business/test_automation_exercise.py::test_automation_exercise_contact_and_auth_validation` | Automation Exercise | passed | 44.78s |
| 7 | `tests/business/test_conduit.py::test_conduit_social_interactions` | Conduit | passed | 44.72s |
| 8 | `tests/business/test_expand_notes.py::test_expand_notes_note_lifecycle_search_and_persistence` | Expand Notes | passed | 37.31s |
| 9 | `tests/business/test_mercury_tours.py::test_mercury_tours_register_sign_on_and_flight_booking` | Mercury Tours | xfailed | 27.03s |
| 10 | `tests/business/test_testmu_playground.py::test_testmu_playground_boundaries_and_failure_paths` | TestMu Playground | passed | 26.91s |
| 11 | `tests/business/test_conduit.py::test_conduit_article_lifecycle` | Conduit | passed | 22.87s |
| 12 | `tests/business/test_conduit.py::test_conduit_auth_errors_and_settings` | Conduit | passed | 21.72s |
| 13 | `tests/business/test_expand_notes.py::test_expand_notes_auth_guards_form_validation_and_duplicate_register` | Expand Notes | passed | 19.54s |
| 14 | `tests/business/test_parabank.py::test_parabank_register_open_account_transfer_billpay_flow` | ParaBank | passed | 18.72s |
| 15 | `tests/business/test_mercury_tours.py::test_mercury_tours_auth_validation_and_flight_search_branches` | Mercury Tours | passed | 18.63s |
| 16 | `tests/business/test_advantage_shopping.py::test_advantage_shopping_login_error_and_guest_guards` | Advantage Shopping | passed | 18.08s |
| 17 | `tests/business/test_demoqa.py::test_demoqa_validation_alerts_and_frames` | DemoQA | passed | 18.01s |
| 18 | `tests/business/test_parabank.py::test_parabank_auth_and_invalid_transfer_validation` | ParaBank | passed | 16.48s |
| 19 | `tests/business/test_globalsqa_banking.py::test_globalsqa_customer_deposit_withdraw_transactions_and_role_view` | GlobalSQA Banking | passed | 11.46s |
| 20 | `tests/business/test_demoqa.py::test_demoqa_practice_form_full_submission` | DemoQA | passed | 10.21s |
| 21 | `tests/business/test_globalsqa_banking.py::test_globalsqa_manager_add_customer_open_account_and_list` | GlobalSQA Banking | passed | 9.65s |
| 22 | `tests/business/test_saucedemo.py::test_saucedemo_locked_out_user_cannot_enter_inventory` | SauceDemo | passed | 4.11s |
| 23 | `tests/business/test_saucedemo.py::test_saucedemo_standard_user_checkout_flow` | SauceDemo | passed | 3.43s |
| 24 | `tests/business/test_saucedemo.py::test_saucedemo_problem_user_shows_broken_images_and_sorting` | SauceDemo | passed | 2.47s |

### 耗时分析

- 最慢用例为 Automation Exercise 下单主流程（106.19s）与 OrangeHRM ESS 用户创建/权限校验（102.99s），两者合计 209.18s，占总耗时约 26.8%；主要耗时为公共演示站页面加载与流程步骤等待。
- 站点维度上，OrangeHRM（173.44s）、Automation Exercise（150.97s）、Conduit（89.31s）、TestMu Playground（86.77s）、Advantage Shopping（81.47s）合计 581.96s，占总耗时约 74.6%，均属已知慢站点。
- SauceDemo、GlobalSQA Banking、DemoQA 响应稳定，单站点合计均在 30s 以内。
- 本次未修改测试代码与核心代码，耗时差异主要反映外部站点实时负载与网络状况。

## 六、失败 / xfail 详情与上次对比

### 6.1 失败

- 本次无失败用例（0 failed）。

### 6.2 xfail

- `tests/business/test_mercury_tours.py::test_mercury_tours_register_sign_on_and_flight_booking[chromium]`
- 摘要：Mercury Tours 演示站当前航班库存异常，查询返回 `No Seats Avaialble`，无法进入选座/乘客信息/支付/订票确认流程。
- 性质：外部站点原因，非本仓库代码故障；用例按实际行为 xfail，未伪造通过。

### 6.3 与上次报告相比的变化

上次报告（同为 2026-12-26，较早一次执行）：

| 对比项 | 上次 | 本次 | 变化 |
|---|---:|---:|---|
| 用例总数 | 24 | 24 | 无变化 |
| 通过 | 23 | 23 | 无变化 |
| 失败 | 0 | 0 | 无变化 |
| xfail | 1 | 1 | 无变化（同一 Mercury Tours 用例） |
| 业务测试总耗时 | 552.83s | 780.80s | +227.97s（+41.2%） |
| 退出码 | 0 | 0 | 无变化 |

- 结果集合保持一致：23 passed、1 xfailed（Mercury Tours 订票主流程）、0 failed。
- 总耗时明显增加，主要来自公共演示站响应波动（OrangeHRM、Automation Exercise、Advantage Shopping 等慢站点本次耗时偏高）；未修改测试逻辑。
- 上次报告中记录的离线测试（`344 passed, 24 skipped in 165.95s`）及业务测试开关验证为历史结果，本次任务未重跑。

## 七、已知站点限制与环境说明

1. **Mercury Tours**：演示站所有航班路线当前均返回 `No Seats Avaialble`，订票主流程无法继续；服务端缺少必填校验（空凭证也可登录），搜索页可直接访问且模板固定显示 SIGN-OFF，相关行为已在测试 docstring 中说明。
2. **Conduit**：演示后端 `/api/articles?author=`、`?favorited=` 过滤返回空数组，Global Feed 仅返回 10 条种子文章；测试通过文章详情页、刷新持久化及 Your Feed 验证，Settings 表单不回填既有资料。
3. **ParaBank**：受保护页面未登录时不进行 302 跳转，而是在原 URL 渲染登录表单；非法金额由 XHR 返回 400 后显示通用内部错误；错误密码可能返回凭据错误或内部错误，测试均按登录失败校验；偶发 Cloudflare 安全验证页。
4. **GlobalSQA Banking**：数据保存在当前浏览器上下文 localStorage；Transactions 页 `datetime-local` 存在同秒 `ng-invalid-max` 过滤问题，测试在存取款之间显式等待跨秒；注意不要点击 Reset。
5. **Advantage Online Shopping**：SPA 路由渲染偶发需要约 7 秒，用例内设置了 45 秒超时；注册成功后站点会自动登录并跳到 `about:blank`，测试捕获注册接口后重新登录。
6. **Automation Exercise**：站点响应较慢，用例使用 45s 操作/90s 导航超时；偶发 heavy load 限流页，删除账号步骤带重试；Contact Us 提交会触发 confirm 弹窗。
7. **OrangeHRM**：公共演示站较慢（本次两条用例合计约 173 秒），使用 30s 超时；共享演示库可能受其他测试影响，唯一数据并在末尾清理。
8. **TestMu Playground**：Next.js 页面 `load` 后事件水合延迟，测试通过稳定等待与重试点击处理；当前无头环境 Bootstrap Date Picker 未弹出日历，日期设置使用可用的 JQuery Date Picker；多选下拉的 First/Last Selected 按钮当前无输出。
9. **DemoQA**：无登录；邮箱 HTML pattern 不支持 `+`，测试使用普通唯一邮箱格式；日期面板使用 CSS 定位日格。
10. **Expand Testing Notes**：账号无删除入口，笔记在用例内删除；重复注册保持注册页并提示邮箱已存在。
11. **SauceDemo**：公开演示账号；`visual_user` 价格每次加载随机变化，未作为稳定断言对象。

## 八、测试数据与清理

- 各站点使用 `unique_suffix` 生成 8 位随机后缀，用户名、邮箱、员工姓名、笔记/文章标题均带唯一后缀；
- 仅使用随机假数据，不填写真实个人信息，不进行真实支付；
- 支持删除的测试数据在用例末尾清理：员工、ESS 用户、文章、笔记、账号（部分站点）、购物车、客户等；
- 无法删除测试账号的站点（ParaBank、Advantage Shopping、Conduit、Expand Notes、Mercury Tours 等）每次运行生成新的一次性假数据，不影响后续运行；
- 公共演示站只操作本次创建的数据，不删除或修改他人数据。

## 九、交付文件

```text
tests/business/
  README.md                  # 运行方式、站点列表、限制与排查说明
  REPORT.md                  # 本报告
  conftest.py                # --run-business / RUN_BUSINESS_TESTS=1 开关、公共 fixture
  test_saucedemo.py
  test_orangehrm.py
  test_parabank.py
  test_conduit.py
  test_automation_exercise.py
  test_globalsqa_banking.py
  test_advantage_shopping.py
  test_expand_notes.py
  test_mercury_tours.py
  test_demoqa.py
  test_testmu_playground.py
```

相关说明：

- `pyproject.toml`：注册 `business` marker
- 本次仅执行外部站点业务测试并更新 `tests/business/REPORT.md` 与 `tests/business/README.md`
- 未修改 `src/artemis_web/`、`tests/business/test_*.py`、`tests/business/conftest.py`
- 未修改/删除 `tests/generated/`
- 未 commit / push

## 十、结论与后续建议

1. 本次真实浏览器执行 11 个站点、24 条业务用例：23 通过、1 xfail、0 失败，退出码 0，核心业务链路、角色差异、表单校验、状态持久化均通过验证。
2. 唯一 xfail 仍为 Mercury Tours 航班无库存造成的外部阻塞；待站点恢复库存后可直接复跑订票用例，如长期不可用可替换为其他可订票演示站。
3. 总耗时较上次增加约 41%，为公共演示站响应波动所致；建议将 `pytest tests/business --run-business -q -rx --durations=0` 作为定期/发布前业务回归命令，并保留完整日志用于耗时与稳定性对比。
4. 公共演示站存在改版、限流或数据波动风险，失败时先单站点 `--headed` 复现并使用 trace/截图排查；本次未修改任何测试或核心代码，不伪造通过结果。

## 十一、新增三站点专项测试（2026-12-27）

> 本节仅记录新增的三个真实公开嵌套 iframe 站点测试结果；原有 11 站结论（2026-12-26）未重跑、保持不变。

- 测试范围：`tests/business/` 新增 3 个文件、6 条业务用例。
- 执行环境：虚拟环境 `/Users/jaxon/Code/Venv/artemis_web`，本机已有 Playwright Chromium，无新增依赖。
- 运行命令：

```bash
/Users/jaxon/Code/Venv/artemis_web/bin/pytest \
  tests/business/test_demoqa_nested_frames.py \
  tests/business/test_testmu_nested_frames.py \
  tests/business/test_globalsqa_frames_windows.py \
  --run-business -q -rx --durations=0
```

- 实测结果：`6 passed, 0 failed`，退出码 0，耗时 74.69s（含 1 条既有 `base_url` fixture 弃用警告）。
- 默认开关验证：`/Users/jaxon/Code/Venv/artemis_web/bin/pytest tests/business -q -rx` → `30 skipped`（原 24 条 + 新增 6 条）。

| 站点 | 测试文件 | 用例数 | 结果 | 耗时（各用例合计） | 真实结构与测试场景 |
|---|---|---:|---|---:|---|
| [DemoQA Nested Frames](https://demoqa.com/nestedframes) | `test_demoqa_nested_frames.py` | 2 | 2 passed | 16.91s | 3 层文档：主页面 → `iframe#frame1`（`/sampleiframe.html`，`Parent frame`）→ `srcdoc` 子 frame（`Child Iframe`）；校验父子 Frame 对象关系、页面/父/子帧文本隔离、不存在元素与 iframe 负向断言、侧边栏 Frames 往返、刷新后嵌套持久化。frame 内为纯静态文本，无交互控件（断言控件数为 0）。 |
| [TestMu AI Nested Frames](https://www.testmuai.com/selenium-playground/nested-frames/) | `test_testmu_nested_frames.py` | 2 | 2 passed | 9.29s | 3 层文档：4 个同级 `srcdoc` frame（`frame-top`/`frame-left`/`frame-right`/`frame-bottom`），仅 `frame-right` 内嵌 `frame-inner`；校验标题/id 文案、真实父子关系、同级 frame 内容互斥与消歧、主页面/父 frame 无法直接命中子 frame 元素、负向断言、刷新恢复。frame 随 DOMContentLoaded 渲染且无交互控件（断言控件数为 0）。 |
| [GlobalSQA Frames And Windows](https://www.globalsqa.com/demo-site/frames-and-windows/) | `test_globalsqa_frames_windows.py` | 2 | 2 passed | 47.93s | 2 层文档：`iFrame` 标签懒加载 `iframe[name="globalSqa"]`（`/trainings/`），点击 frame 内 `Selenium 3.0 Training` 链接导航到详情页且顶层页面不变，刷新后恢复 iFrame 标签与 trainings 列表；`Open New Window`/`Open New Tab` 标签切换、`Click Here`（`target="_blank"`）打开新页面并关闭返回原页；不存在标签页/iframe 负向断言；`#google_vignette` 遮罩安全移除（不点击广告内容）并以最小 DOM 模拟验证。 |

已知限制与说明：

1. DemoQA 与 TestMu 的嵌套 frame 内均为静态文本，没有输入框/按钮/链接等可交互元素，因此无法执行 frame 内点击、输入或状态切换；用例按真实结构验证嵌套层级、内容、帧隔离、负向断言与刷新状态，并显式断言交互控件数量为 0，未伪造交互。
2. GlobalSQA 页面带 Google AdSense 广告 iframe 与可能出现的 `#google_vignette` 全屏遮罩；测试访问基础 URL（不带 `#google_vignette`），使用 `iframe[name="globalSqa"]` 与广告 iframe 消歧，遮罩处理仅按 Escape 或直接移除遮罩节点并恢复滚动，不点击任何广告内容。本次无头环境未实际触发真实 vignette，遮罩逻辑通过测试内最小 DOM 模拟覆盖。
3. GlobalSQA 广告加载较慢使单条用例耗时偏高；外部站点改版、广告策略或网络波动均可能影响定位与加载稳定性。
4. 本次未修改 `src/artemis_web/`、`tests/business/conftest.py`、`tests/generated/`；未 commit / push。
