# 动作参考

[English](../../reference/actions.md) | 简体中文

[返回文档首页](../README.md)

模型每次返回一个 JSON 动作对象。所有动作均支持可选 `reason`（简短原因）与
`memory`（1-3 句进度记忆）；未知字段会被拒绝。

## 输入动作

| 动作 | 字段 | 说明 |
|---|---|---|
| `fill` | `ref`、`text`、`submit=false` | 直接设值；`submit=true` 时按 Enter 并等待反馈 |
| `type` | `ref`、`text`、`clear_first=true`、`delay_ms=50` | 逐字输入，触发键盘/输入事件 |
| `clear` | `ref` | 清空输入框或可编辑区域 |
| `focus` | `ref` | 聚焦元素 |
| `focus_and_clear` | `ref` | 聚焦并清空 |
| `erase` | `ref`、`chars=1` | 删除字符 |
| `upload` | `ref`、`files` | 上传文件路径 |

`upload` 先解析目标元素：若目标是原生 `input[type=file]`，直接调用
`set_input_files`；若目标是按钮、label 或其他触发控件，则在
`page.expect_file_chooser()` 中点击该元素并对捕获到的文件选择器调用
`set_files`，支持隐藏 `<input type="file">` + 可见按钮触发的场景。支持多文件
与文件不存在校验；超时未弹出文件选择器会返回清晰的 `timeout` 类型
`ActionError`。

`fill` 写入 `input[type=range]` 时使用原生
`HTMLInputElement.prototype.value` setter，并派发冒泡的 `input` 与 `change`
事件，使 React 受控滑块同时更新 DOM 值与页面显示状态；其它输入类型继续使用
Playwright `fill`。

对于 `contenteditable` 元素与 iframe 富文本编辑器，`fill` 与 `type` 会解析真正
的可编辑目标：元素自身或最近的可编辑祖先（`contenteditable="true"`、空值或
`plaintext-only`）、所属 frame 中可编辑的 `body` 或其祖先，以及
`document.designMode="on"` 时的 frame body；若描述符的 `xpath`/`css_path`
指向编辑器内部子节点，会在同一 frame 内回溯到真正的可编辑容器。写入在元素所属
frame 内完成：优先尝试 Playwright `fill`（支持 contenteditable），失败或内容
不一致时改为在相同 frame 内原生写入文本并派发冒泡的 `input`/`change` 事件，
不依赖全局 `page.keyboard` 焦点写入 iframe 编辑器。写入后会在相同 frame 内读取
内容校验，不一致时返回清晰的校验失败错误而不是静默成功；`clear_first=false`
保留已有内容并追加。普通 input/textarea 与 Select2 的输入逻辑保持不变。

`fill`/`type` 使用可配置动作超时（`ARTEMIS_WEB_ACTION_TIMEOUT_MS`，默认
10000 毫秒）。写入前会先将目标滚动到可见并等待元素稳定；单次超时后若元素仍
attached 会短暂等待并重试一次；元素已脱离 DOM 时返回 `stale_ref` 并提示刷新
快照。若目标是自定义 combobox/Select2 的 span（如 `role=combobox/textbox`），
驱动会自动定位其内部或关联 input（例如 `.select2-search__field` 或子 input）
后操作；无法定位时返回清晰错误，提示改用 `choose` 或先点击展开下拉。

## 下载动作

| 动作 | 字段 | 说明 |
|---|---|---|
| `download` | `ref`、`filename`、`timeout_ms=30000` | 在 `expect_download` 中点击元素并保存下载文件 |

- 文件保存到任务目录下的 `downloads/`；没有任务目录时使用可配置的
  `ARTEMIS_WEB_DOWNLOAD_DIR`。
- `filename` 指定保存文件名，省略时使用 `suggested_filename`；文件名会清洗
  路径分隔符、`..` 与控制字符，重名时自动改名（如 `report (1).txt`），不覆盖
  已有文件。
- 下载元信息记录保存路径、文件名、来源 URL、大小（可获取时）与耗时，保存在
  driver 下载记录列表中，可通过 `read(kind="downloads")` 与步骤结果查看。
- 超时未出现下载事件会返回清晰的 `timeout` 类型 `ActionError`。

## 点击与手势动作

| 动作 | 字段 | 说明 |
|---|---|---|
| `click` | `ref`、`force=false`、`dialog_action=accept\|dismiss`、`dialog_text` | 点击元素；控制本次点击触发的原生对话框 |
| `double_click` | `ref` | 双击 |
| `right_click` | `ref` | 右键点击 |
| `long_press` | `ref`、`duration_ms=800` | 长按 |
| `click_sequence` | `steps` | click/fill/type/press_key 原子连续动作；click 子步骤支持 `dialog_action` 与 `dialog_text` |
| `click_xy` | `x`、`y` | 视口坐标点击兜底 |
| `hover` | `ref` | 悬停元素 |
| `drag` | `from_ref`、`to_ref`、`duration_ms=500` | 元素到元素拖拽 |
| `drag_xy` | `from_x`、`from_y`、`to_x`、`to_y`、`steps=10`（>=1）、`duration_ms=500` | 视口坐标间的鼠标拖拽 |
| `swipe` | `ref`、`direction=up`、`distance_percent=60`、`duration_ms=500` | 页面或容器滑动手势 |

`click` 的原生对话框控制（默认 `dialog_action="accept"`）：

- `accept`：alert/confirm 调用 `dialog.accept()`；prompt 在提供 `dialog_text`
  时调用 `dialog.accept(text)`。
- `dismiss`：调用 `dialog.dismiss()`。
- 对话框事件记录 `type`、`message` 与实际处理方式（`action`/`handled` 为
  `accepted` 或 `dismissed`）。每次点击结束后都会清理 pending 状态，未触发
  对话框的点击不会影响下一次点击。

`drag_xy` 会校验起点与终点都在当前视口内，并按 `steps` 分步、以 `duration_ms`
控制时长执行 move → down → move → up。

点击遮挡兜底：点击中心被其它元素遮挡（或 Playwright 返回 `covered`）时，驱动
会尝试点击最近的 `<label>` 或关联 checkbox/radio/switch 控件，必要时再使用原生
`element.click()` 与 `force=True` 兜底；全部失败才返回 `covered`。同一目标连续
第二次 `covered` 时，错误信息会追加明确替代建议（点击 label/关联控件、
`force=true` 或 `click_xy`）。

瞬时浮层选项点击重试：当目标 role 属于选项类（`option`、`menuitem`、
`menuitemradio`、`menuitemcheckbox`，或位于可见 listbox/自动完成弹层中的
`link`）且首次 click 失败（`not_visible`、`stale_ref`、超时或未找到，例如自动
完成浮层在快照与点击之间刷新/隐藏）时，驱动会重试一次：从当前可见弹出层/选项
列表/自动完成浮层中按文本或名称重新匹配可见元素，使用新句柄短超时点击（必要时
`force=True`）。若重试时浮层已关闭且原输入框当前值已体现选中结果，不会强行判定
失败或重放已产生副作用的动作，而是返回包含当前值的说明供模型判断。仍失败时返回
保留原始失败与重试详情的明确错误。普通元素 click 与遮挡兜底逻辑不变。

表单校验反馈：点击提交/保存类按钮后若页面未导航，驱动会检查 `:invalid` /
`[aria-invalid="true"]` 字段与可见的字段错误/警告文本，并把
`页面校验失败：字段 - 原因` 追加到步骤反馈中；原有 alerts 提取逻辑保持不变。

## 键盘动作

| 动作 | 字段 | 说明 |
|---|---|---|
| `press_key` | `key`、`ref` | 按下按键或组合键（如 `Control+A`） |
| `key_down` | `key`（非空） | 按住按键 |
| `key_up` | `key`（非空） | 抬起按键 |

`key_down` / `key_up` 分别调用 `page.keyboard.down()` / `up()`，用于跨多个动作
的组合按键（例如按住 `Shift` 再按其他键）。常见按键别名会归一化为 Playwright
键名（如 `Page_Down`/`pagedown`/`PGDN` → `PageDown`、`Esc` → `Escape`、
`Spacebar` → `Space`）；未知按键保留原有 Playwright 错误提示。

保护规则：连续无目标键盘输入（未指定 `ref` 的 `press_key`、`key_down`、
`key_up`）达到 15 次会以 `input_loop` 提前失败；同一无目标动作连续失败 3 次会以
`repeated_action` 提前失败。

## 批量与弹窗动作

| 动作 | 字段 | 说明 |
|---|---|---|
| `batch` | `steps`（1-12） | 顺序执行确定性子动作：click/fill/type/clear/check/select/press_key/hover/wait |
| `dismiss_overlays` | `max_count=5`（1-10） | 关闭可见的非表单弹窗 |

`batch` 与 `click_sequence` 复用当前快照的 ref，子动作失败立即中止。click
子步骤支持 `dialog_action` 与 `dialog_text`；wait 子步骤支持 `status` 与
`method`。

`batch` 校验失败拆分与失败处理：

- 当 `batch` 因包含 batch 不支持但本身合法的顶层动作（`scroll`、`read`、
  `focus`、`focus_and_clear`、`cookie`、`navigate` 等）或超过 12 步而被校验
  拒绝时，执行器按原始顺序把子步骤拆成单步动作逐个执行，不额外调用模型。
  每个拆出的子动作单独记录步骤并单独受单步超时约束；首个失败会停止后续子步骤
  并把失败返回模型重新观察；已完成的前缀不会重放。
- 任一子动作本身非法（例如 `click` 缺少 `ref`、字段错误）时，在执行任何子步骤
  前整体报错；错误信息会指出具体第几个子步骤、动作名、错误字段、期望值/允许值
  以及最小正确写法。
- 合法 `batch` 执行中途失败时，已成功的前置子步骤不重放；记录失败子步骤序号、
  错误与页面现场（`screenshots/failure_snapshot.png`、
  `dom/failure_snapshot.html`）并返回模型重新决策。
- 动作解析错误为精简中文提示。仅自动归一化三种语义明确的写法：`scroll` 的
  `direction=bottom|top`（或 `direction="to"` 且 `to=bottom|top`）转换为合法
  `direction` + `to`；`wait(kind="seconds")` 提供数字 `value` 且缺少 `seconds`
  时转为 `seconds` 并移除 `value`；`select` 字段错位会安全纠正（`by="value"`
  缺有效 `value` 但提供了 `label` 时改为 `by="label"`；`by="label"` 缺有效
  `label` 但提供了 `value` 时把 `value` 作为 `label`）。两个字段都提供或都为空
  时不猜测，其它有歧义字段继续交给报错重试。
- 连续解析失败触发熔断（连续 5 次解析失败或同一类错误连续 3 次），提前以
  `action_parse_circuit_open` 失败；解析失败统计与最后原始输出保存在
  `status.json` 的 `parse_failure_stats`、`last_raw_output`。

## 表单动作

| 动作 | 字段 | 说明 |
|---|---|---|
| `select` | `ref`、`by=value\|label\|index`、`value`、`label`、`index` | 选择原生 `<select>` 下拉选项 |
| `choose` | `ref`、`option`、`option_ref`、`index`、`exact=false`、`timeout_ms=5000` | 选择自定义下拉/Combobox 选项 |
| `date` | `ref`、`value`（`YYYY-MM-DD` 或 `YYYY-MM-DDTHH:mm`）、`timeout_ms=5000` | 设置原生、可编辑文本或自定义日期/日期时间组件 |
| `check` | `ref`、`checked=true` | 勾选/取消勾选；省略 `checked` 默认勾选 |

`check` 读取控件实时状态：原生 `input[type=checkbox|radio]` 使用 `el.checked`；
同时解析 `aria-checked`、`label` 或 `role=checkbox|radio|switch` 关联的原生控件
（如 `el.control`、嵌套 input、`label[for]` 对应元素、子 input）以及通用
class/data 的 `checked`/`selected`/`active` 标记。自绘控件切换后会再次读取状态，
与期望不一致时抛出明确错误；完全无法判定状态时，`check` 与
`assert(kind="checked")` 会直接报错，不再回退快照旧值。原生 `input` 仍保持
`set_checked` 行为。

`select` 的安全归一化仅作用于 `select` 动作（包括 `batch` 子步骤）：空白字符串
视为空。`by="value"` 缺少 `value` 但提供 `label` 时改为 `by="label"`；
`by="label"` 缺少 `label` 但提供 `value` 时把 `value` 作为 `label`。两个字段都
提供或都为空时保持原样。运行时错误会指出当前 `by`、缺少的字段以及可用的纠正
方式（例如 `by="value"` 缺 `value` 且存在 `label` 时提示可设置 `by="label"`；
`by="label"` 缺 `label` 且存在 `value` 时提示使用 `label` 字段）。若 `select`
（包括 `batch` 中的 `select` 子步骤）作用于非原生元素，会保留原始错误信息并追加
通用提示 `目标元素不是原生 <select>；自定义下拉请改用 choose，或先 click 展开后按 option 选择`。
`choose` 与其它动作不受影响。

### `choose`（自定义下拉）

```json
{"action": "choose", "ref": "e10", "option": "上海"}
{"action": "choose", "ref": "e10", "option_ref": "e15"}
{"action": "choose", "ref": "e10", "index": 1}
```

- 校验：`ref` 必须非空；`option` / `option_ref` / `index` 必须且只能提供一个。
  `index` 从 0 开始（`>=0`）；`exact=false` 按可见文本子串匹配，`exact=true`
  要求精确匹配；`timeout_ms` 必须 `>=1`。
- 点击前先检查触发器（或最近 combobox）的 `aria-expanded`：已展开时不重复点击，
  避免把已展开的下拉关闭；仅在未展开时点击，并短暂等待触发器自己的下拉作用域
  出现。`option_ref` 使用当前快照中的选项元素 ref（若该选项已可见则直接点击）。
- 点击候选项后（最多尝试 2 个匹配候选）会短暂等待并读取触发器当前显示值
  （`aria-valuetext`、input 的 value / selectedOptions、可见文本、label/title）；
  若显示值明显与目标 `option` 不一致，会尝试下一个匹配候选；全部尝试仍不一致
  时返回明确错误（说明实际选中值与期望目标），不静默返回成功。
- 选项与搜索输入框解析严格限定在触发器自己的下拉作用域内，优先级为：
  1. 触发器 / 最近 combobox / 附近祖先的 `aria-controls`、`aria-owns` 指向元素
     及其所属可见弹出/下拉容器；
  2. Select2 类触发元素所属最近 `.select2-container` 对应的可见下拉（优先匹配
     `data-select2-id`，多个打开时取最近容器）；
  3. 触发器所在容器的可见弹出兄弟节点；
  4. 以上都不存在时，才使用离触发器最近的可见弹出层。
  存在明确 own-popup 时不再加入其他打开的 Select2 结果容器或页面其他可见弹层。
  只收集可见、可点击、非禁用、非装饰的条目，不会把页面无关 `li` 或其他下拉
  内容当作可选选项。
- 搜索输入框同样按触发器作用域解析：只在触发器自己的可见弹层/容器内查找可见
  可用搜索框（触发器本身是可编辑 combobox 输入框时使用触发器自身）；不再优先
  读取全页第一个 `.select2-search__field`，绝不向其他下拉的搜索框输入。通用
  fallback 仍限定在触发器自己的可见弹层/容器内。
- 当自己的下拉包含搜索框且提供 `option` 时，会向该搜索框输入文本（优先 `fill`，
  其次原生 value setter + `input`/`change` 事件，最后逐字输入），等待自己的
  选项列表刷新后在作用域内匹配点击；无搜索框且列表很长时，会逐步滚动自己的
  选项容器收集可见选项，直到找到目标或到达边界。
- `index` 按当前作用域内的可见选项序号收集；可见选项少于 `index + 1` 个时返回
  清晰的序号越界错误。
- 支持 Select2 与常见自定义 combobox：触发元素属于 `.select2-container` /
  `.select2-selection` 或 `role=combobox` 控件时，`choose` 在触发器自己的下拉
  作用域内解析选项和搜索输入框；提供 `option` 时先在该下拉内部搜索再匹配选项。
  文本默认按忽略大小写的包含匹配（`exact=true` 为精确匹配），
  `.select2-results__option` 仅从触发器自己的下拉容器收集。快照不会把 Select2
  装饰 span 当普通输入暴露，combobox 描述会保留名称与当前选中文本。
- 找不到选项时错误信息只展示触发器自己下拉作用域内的真实候选文本（最多 10 个），
  绝不包含其他下拉内容；作用域为空或无候选时提示
  `未检测到可见选项（下拉可能未展开或页面没有可选项）`，避免模型盲试；原生
  `<select>` 回退找不到选项时也会列出真实 option 文本标签。
- 若 `choose` 命中原生 `<select>`，Driver 会安全回退到原生选项选择（按可见
  文本精确/子串匹配或按 `index`）；找不到匹配项时返回明确错误，说明目标是原生
  `<select>` 并提示改用 `select` 动作。标准 `<select>` 元素仍使用 `select` 动作。

### `date`（日期/日期时间组件）

```json
{"action": "date", "ref": "e12", "value": "2026-12-24"}
{"action": "date", "ref": "e13", "value": "2026-12-24T10:30"}
```

- 校验：`value` 必须为 `YYYY-MM-DD` 或 `YYYY-MM-DDTHH:mm` 且是真实存在的
  日期/时间；`ref` 必须非空。
- 原生 `input[type=date]` / `input[type=datetime-local]`：使用 Playwright
  `fill` 写入规范值，并通过 `input_value` 校验。原生 `date` 只接受
  `YYYY-MM-DD`；`datetime-local` 接受 `YYYY-MM-DDTHH:mm`（仅提供日期时补全为
  `T00:00`）。
- 可编辑文本输入（非 `readonly` / `disabled`）：会读取 `placeholder`、`pattern`、
  `maxlength`、`aria-label`、`onchange`/`onblur`/`oninput` 与 `title` 属性字符串，
  用通用正则提取日期格式 token 顺序与分隔符（`yyyy`/`yy`、`mm`/`m`、`dd`/`d`，
  支持 `/`、`-`、`.` 及中文年月日分隔），不匹配函数名或站点特定类名。识别到格式
  时（事件处理属性优先，其次 `pattern`、`placeholder`、`aria-label`），按该格式
  写入目标日期（例如 `MM/dd/yyyy` → `12/19/2026`），使用原生 value setter 并
  派发 `input`、`change` 与 `blur`/`Tab` 失焦事件，确保页面 `onchange` 与隐藏的
  day/month/year 字段同步，等待后重新读取输入值并校验格式。无法识别格式时保持
  原有回退：点击、清空/填充 `YYYY-MM-DD`，必要时逐字输入并按 `Tab`，最后校验
  `input_value`；受控组件未更新时给出期望值与实际值的清晰错误。
- 自定义/只读日期组件或触发按钮：先点击打开日期面板，再按以下顺序查找日期
  单元格：
  1. 优先按完整日期属性/标签匹配 `[data-date]`、`[data-value]`、`[aria-label]`、
     `[title]`（同时支持 `aria-label`/`title` 包含日期串）；
  2. 未匹配时按当前可见日期面板中的“日”文本兜底（如 `24`、`12月24日` 或完整
     日期），跳过月份/年份标题、禁用单元格与触发元素本身。
  点击后尽量校验输入值以及触发器/页面文本，成功返回 `已设置日期：...`。
- 限制：不做自动跨月翻页。目标日期不在当前面板月份时，先用 `click` 点击上一月/
  下一月按钮，再执行 `date`（或直接 `click` 日期单元格）；找不到单元格的错误会
  包含目标日期与翻月提示。
- 原生日期输入仍可使用 `fill`，原有行为不受影响；`date` 增加了格式校验、自定义
  面板支持与结果校验。

## 导航动作

| 动作 | 字段 | 说明 |
|---|---|---|
| `navigate` | `url` | 打开 URL |
| `history` | `direction=back\|forward` | 浏览器前进/后退 |
| `reload` | — | 刷新页面 |
| `tabs` | `operation=list\|new\|switch\|close`、`index`、`url` | 标签页管理 |

## 视口动作

| 动作 | 字段 | 说明 |
|---|---|---|
| `viewport` | `width`（>0）、`height`（>0） | 调整当前页面视口尺寸 |

`viewport` 调用 `page.set_viewport_size`，同步更新 driver 记录的视口尺寸
（供 `click_xy`、`drag_xy` 与快照元数据使用），后续快照与报告使用最新值。
启动视口由 `BROWSER_VIEWPORT_WIDTH` / `BROWSER_VIEWPORT_HEIGHT` 配置
（默认 `1280x800`）。

## 滚动动作

| 动作 | 字段 | 说明 |
|---|---|---|
| `scroll` | `direction=up\|down\|left\|right`、`ref`、`to=top\|bottom\|element`、`delta_x=0`、`delta_y=0` | 滚动页面或容器 |

未传元素时，`to="top"` / `to="bottom"` 优先滚动最顶层弹层内的可滚动容器，
其次滚动视口内主要可滚动容器，最后回退到 document；带 delta 的方向滚动
同样优先弹层内可滚动容器，其次按与视口交集面积选择页面主要滚动容器，只有在
没有可滚动容器时才把鼠标移到视口中心使用滚轮。语义明确的
`direction="bottom"`/`"top"` 与 `direction="to"` + `to="bottom"`/`"top"` 会被
归一化为 `direction=down|up` 与 `to=bottom|top`。标准语义弹层内部确实没有
可滚动容器时返回“弹层内没有可滚动容器”的明确提示且不滚动背景页；仅由几何
兜底命中的候选内部无可滚动容器时，继续执行视口容器、document 与视口中心滚轮
的既有回退链路。

传入 `ref` 时，会先检查目标自身是否可滚动，否则向上查找最近可滚动祖先
（直到所属 frame/document）；都没有时返回明确失败提示。每次滚动都会校验
`scrollTop/scrollLeft` 是否实际变化：变化时反馈新位置，未变化时返回“滚动未
生效：目标容器已到边界或不可滚动”等明确提示并进入后续观察上下文。同一目标/
页面级连续无效滚动达到 2 次会在下一步反馈追加轻提示，达到 3 次升级为强提示，
之后同方向无效滚动会计入重复动作保护（调整 delta 也无法绕过）；滚动生效或
页面变化后计数清零，`read` 不重置计数。快照中可滚动容器会以 `|SCROLL|`
标记并附带滚动位置摘要，提示词据此引导模型直接对该元素 ref 执行 `scroll`。
弹层识别统一使用标准语义（`dialog[open]`、`role=dialog`、
`role=alertdialog`、`aria-modal=true`）与通用几何规则，不依赖站点或主题
特定 class 名。几何兜底会排除 `header`、`nav`、`footer`、`[role="banner"]`、
`[role="navigation"]`、`[role="contentinfo"]` 内的元素以及贴顶/贴底的窄导航条
或工具栏，且候选需覆盖视口中心区域，或包含表单输入类控件且不是整页容器。

## 等待动作

| 动作 | 字段 | 说明 |
|---|---|---|
| `wait` | `kind=seconds\|element_visible\|element_hidden\|text\|url\|network_idle\|response`、`seconds=1`、`ref`、`value`、`timeout_ms=5000`、`status`、`method` | 等待时间或条件 |

`wait(kind="response")` 的 URL 匹配支持子串或简单 `*` 通配符；`value` 必填，
表示 URL 匹配模式；可选 `status` 与 `method` 必须同时匹配。它先检查最近已完成
的响应环形缓冲区（200 条），未命中时轮询等待新响应直到 `timeout_ms`。超时
报错会包含已观察到的匹配 URL 的方法与状态码，便于调试。`wait(kind="seconds")`
提供数字 `value` 且缺少 `seconds` 时会归一化为 `seconds`。

## 读取动作

| 动作 | 字段 | 说明 |
|---|---|---|
| `read` | `kind=text\|value\|attribute\|title\|url\|count\|alerts\|table\|downloads\|native_dialogs\|responses\|frame`、`ref`、`attribute`、`frame_index` | 读取页面或元素信息 |

说明：

- `kind="text"` 不带 `ref` 时优先读取可见弹窗正文，否则读取页面正文，最多 10000 字。
  未指定 `frame_index` 时还会追加可见子 frame 的文本摘要，格式为
  `[frame=N] <text>`（单个 frame 截断为 2000 字，总附加文本上限 4000 字）；
  隐藏、跨域或读取失败的 frame 会静默跳过，不影响主页面文本。显式指定
  `frame_index=N` 时只返回该 frame 文本，不追加其他 frame。
- `frame_index` 用于指定 iframe，语义与 Playwright `page.frames` 下标一致。
  越界时抛出 `not_found` 错误并说明当前 frame 总数、可用索引范围以及刷新快照/
  等待 iframe 加载后重试的提示，不再静默回退主页面；元素操作中快照的
  `frame_index` 已不存在时同样明确报错并提示刷新快照。
- `kind="frame"` 返回 JSON 格式的 frame 元数据（`frame_index`、
  `parent_frame_index`、`depth`、`name`、`id`、`src`、`srcdoc`、`url`、`bbox`）；
  指定 `frame_index` 只返回该 frame，缺省返回全部 frames。快照提示词中的
  `srcdoc` 为截断摘要，`read(kind="frame")` 返回完整内容。
- `kind="attribute"` 同时提供 `frame_index` 且不带 `ref` 时读取 iframe 元素本身
  的属性，例如
  `{"action": "read", "kind": "attribute", "frame_index": 1, "attribute": "name"}`
  （支持 `name`、`id`、`src`、`srcdoc`）。
- 页面存在子 frame 时，提示词在元素列表前展示 iframe 元数据，并把 iframe 内
  元素标注为 `(frame=N)`；没有子 frame 的常规页面提示词长度保持不变。
- `kind="table"` 支持 HTML 表格、ARIA table/grid 与 OrangeHRM 风格表格。
- `kind="downloads"` 返回下载元信息 JSON 数组（文件名、路径、建议文件名、来源
  URL、大小、耗时、时间戳）。
- `kind="native_dialogs"` 返回已处理原生对话框事件 JSON 数组。
- `kind="responses"` 返回环形缓冲区中最近 50 条响应或失败请求记录 JSON 数组。
- 对非 input 元素（如 Select2 或 ARIA `combobox`/`textbox` span）执行
  `kind="value"` 时，回退读取选中文本、`textContent`、内部 input 值或 ARIA 值，
  而不是直接抛出 Playwright `input_value` 错误。
- `kind="attribute"` 必须提供 `attribute`；缺少时返回带示例（如
  `{"action": "read", "kind": "attribute", "ref": "e1", "attribute": "id"}`）的
  清晰错误。

## 断言动作

```json
{"action": "assert", "kind": "url_contains", "value": "/dashboard"}
```

类型：`visible`、`hidden`、`text_contains`、`text_equals`、`text_not_contains`、
`value_equals`、`value_contains`、`checked`、`enabled`、`url_contains`、
`url_equals`、`url_not_contains`、`title_contains`、`title_equals`、`count`、
`attribute_equals`、`attribute_contains`、`alert_contains`、`alert_absent`、
`no_error_alert`、`page_text_contains`、`page_text_not_contains`、
`download_exists`、`response_status`、`dialog_message_contains`。

字段：`ref`、`value`、`attribute`、`checked`、`expected`。

补充说明：

- `download_exists`：`value` 按文件名、完整路径或路径 basename 匹配下载记录；
  `value` 为空时校验至少有一次下载。
- `response_status`：`value` 为 URL 子串/通配模式，`expected` 为期望状态码；
  校验最近匹配响应的状态码，找不到匹配响应时失败。
- `dialog_message_contains`：校验最近一次原生对话框消息包含指定文本；尚无
  对话框记录时失败。

## 会话状态动作

| 动作 | 字段 | 说明 |
|---|---|---|
| `storage` | `scope=local\|session`、`operation=get\|set\|remove\|clear`、`key`、`value` | 通过页面内部 evaluate 操作 Web Storage（不依赖 `ALLOW_EVAL_JS`） |
| `cookie` | `operation=list\|set\|delete\|clear`、`name`、`value`、`url`、`domain`、`path` | 读取或管理上下文 cookie |
| `clipboard` | `operation=read\|write`、`text` | 通过 `navigator.clipboard` 读写系统剪贴板（不依赖 `ALLOW_EVAL_JS`） |

校验与说明：

- `storage`：`get`/`remove` 需要非空 `key`；`set` 需要非空 `key` 与 `value`；
  `clear` 不需要 key。`get` 未命中时返回空字符串。
- `cookie set`：需要 `name` 与 `value`；提供 `url`，或提供 `domain`（`path` 默认
  `/`）；两者都省略时默认使用当前页面 URL。
- `cookie delete`：需要 `name` 与 `url` 或 `domain`。
- `cookie list`/`clear` 作用于浏览器上下文；list 摘要将 cookie 值脱敏为 `***`，
  且不会把 cookie 明文写入日志。
- `clipboard`：`write` 必须提供 `text`；`read` 不允许携带 `text`（由 Schema
  校验拒绝）。当前页面必须具有真实 `http`/`https` 源；`about:blank`、`data:`、
  `file:` 等页面会返回清晰的 `ActionError`。
- Chromium 下会按操作需要为当前 origin 调用
  `context.grant_permissions([...], origin=origin)` 授予 `clipboard-read` /
  `clipboard-write`，且不影响其他权限；`read` 返回剪贴板文本，`write` 返回写入
  结果。权限拒绝、浏览器不支持、页面未打开等情况都会转换为清晰的
  `ActionError`。部分系统/无头环境即使已授予浏览器权限仍可能阻止系统剪贴板访问；
  剪贴板写入内容在较早步骤的历史压缩中会脱敏为 `***`。

## 媒体、OCR 与脚本动作

| 动作 | 字段 | 说明 |
|---|---|---|
| `screenshot` | `full_page=false`、`name` | 保存截图留痕 |
| `ocr` | `ref`、`selector`、`xpath` | 提取图片文字 |
| `solve_captcha` | `input_ref`、`image_ref` | 识别验证码图片并填入 |
| `eval_js` | `script`、`ref` | 执行 JavaScript；默认关闭（`ALLOW_EVAL_JS`） |

## 任务控制动作

| 动作 | 字段 | 说明 |
|---|---|---|
| `finish` | `status=success\|failed`、`summary` | 结束任务；`success` 会先经过完成校验 |
| `request_human` | `message` | 暂停等待人工接管 |

`finish(success)` 由独立模型根据目标、轨迹与最终页面证据校验（包括 frame
元数据摘要与各子 frame 的文本/表格读取结果）。轨迹证据采用两段式输出：第一段
“全步骤动作索引”按执行顺序列出每一步的动作名、目标 ref/文本/值（`batch` 展开
子动作）、状态与简短结果摘要（普通动作约 120 字），保证压缩时中间步骤仍可见；
第二段“关键步骤详细证据”仅按动作类型与状态（`read`/`assert`/失败/恢复/末尾
步骤）保留较完整结果，`read` 超长时保留首尾。动作索引与详细证据分别使用独立
预算（约 20000 与 30000 字，总长约 50000 字）；超出预算时优先压缩摘要而不丢失
动作索引行，并在详细证据中插入带总步数的明确省略标记。校验提示词会说明动作
索引中已执行的动作属于证据，成功动作需结合后续读取/最终页面/frame 状态共同
作为证据，frame 读取结果与主页面文本同等有效，summary 仍不能单独作为完成依据；
证据不足时仍会生成 `finish_check` 步骤并继续执行。完成校验在普通单步超时之外
执行，使用独立超时 `ARTEMIS_WEB_FINISH_CHECK_TIMEOUT_SECONDS`（仍受任务剩余
时间约束）；超时/网络等基础设施错误自动重试一次，仍失败时记录一条基础设施
`finish_check` 错误步骤并允许模型再次 `finish` 重试，连续基础设施失败达到 2 次
以 `finish_check_unavailable` 结束（区别于 `step_timeout`）。
