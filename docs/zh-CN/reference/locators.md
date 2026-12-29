# 定位策略

[English](../../reference/locators.md) | 简体中文

[返回文档首页](../README.md)

## 解析顺序

每个元素描述符都带 `ref` 和语义字段，定位按以下顺序尝试：

1. `test_id`
2. `role` + 精确 `name`
3. `role` + 模糊 `name`
4. `label`
5. `placeholder`
6. `text`（或 `name`）
7. `css_path`
8. `xpath`

解析在元素所属 frame（`frame_index`）内执行。

当描述符带有 `css_path` 或 `xpath` 时，优先尝试该快照路径：唯一命中一个
可见且可用、tag/type、名称与快照身份均一致的节点时直接使用；路径失效、
节点已变化或不唯一时继续按上述原有顺序定位，并保留原有错误行为。

## 多命中处理

某个策略命中多个元素时：

1. 先按可见性过滤，若只有一个可见则使用它；
2. 否则用元素唯一的 `css_path` 或 `xpath` 消歧：该选择器必须唯一命中一个
   可见元素，且 tag/type 与描述符一致、名称匹配；
3. 消歧失败时记录本次歧义，继续尝试后续策略（`label`、`placeholder`、
   `text`、`css`、`xpath` 等）；
4. 仅当所有策略都无法唯一定位时才返回 `ambiguous`，错误信息保留各歧义
   策略及其命中数。

当描述符带 `css_path` 或 `xpath` 时，任何策略命中的候选节点（即使
`count == 1` 且可见）都必须与快照路径指向同一个 DOM 节点。身份对比在元素
所属 frame 内执行（候选节点须与 `document.evaluate(xpath, ...)` 或 CSS
选择器在该 frame 中命中的节点相同）；不一致时丢弃该候选并继续尝试后续策略。
描述符没有 `css_path`/`xpath` 时保持原有行为。身份校验仅在候选已唯一确定时
执行，不会对多命中候选逐个检查带来额外开销。

名称校验会检查关联 label（`el.labels` / `label[for]`）、`aria-label`、
`aria-labelledby`、非表单控件的可见文本、`placeholder` 与 `title`；页面
读不到名称时回退使用 `element.label`，并且只有 tag/type 同时一致时才接受
该选择器。`css`/`xpath` 回退若命中与描述符不同的 tag/type 会被忽略，避免
陈旧选择器误指向其他类型元素。

## 元素命名与控件表示

- 无可用名称的 `input`/`textarea`/`select` 按以下顺序回退：`aria-label` →
  关联 label / `aria-labelledby` → `placeholder` → `title` → `name` 属性 →
  `id` 属性，已有正确 label 不会被覆盖；例如缺少标签的 SuiteCRM 输入框
  `name="total_amt"` 在快照中显示为 `total_amt`。
- `<label>` 内嵌或关联 checkbox/radio/switch 时，若原生控件隐藏，提取器只暴露
  可操作的 label（跳过内部装饰 span）；可见的原生 checkbox/radio 仍直接暴露。
- Select2 容器暴露可操作的 `.select2-selection` combobox，名称取关联 label，
  `value` 保留当前选中文本；装饰用的 `.select2-selection__rendered`/箭头 span
  会被跳过，可见的 `.select2-search__field` 仍可用于输入。

## iframe 支持

来自 iframe 的元素带 `frame_index`（与 `page.frames` 下标一致），驱动解析对应
Playwright `Frame` 并在其中执行定位；若快照 `frame_index` 已不存在（如 iframe
被移除或重载），元素操作会明确报错并提示刷新快照，不再退回主页面。坐标偏移等
内部容错辅助仍保留既有兜底行为。快照 `frames` 元数据记录父子关系、嵌套
深度、`name`、`id`、`src`、截断的 `srcdoc`、`url` 与 `bbox`。读取 iframe 正文：

```json
{"action": "read", "kind": "text", "frame_index": 1}
```

读取 frame 元数据与 iframe 属性：

```json
{"action": "read", "kind": "frame", "frame_index": 1}
{"action": "read", "kind": "attribute", "frame_index": 1, "attribute": "src"}
```

## 坐标兜底

坐标兜底默认关闭，仅允许 `allows_coordinate_fallback=true` 的元素（当前为
canvas），点击前用 `document.elementFromPoint` 校验命中目标。`fill` 永不使用
坐标兜底。

## ref 生命周期

- `ref` 是快照内编号。
- ref 按元素身份（定位、角色、名称等）跨快照复用，轮播/广告变化不会导致整页重新编号。
- 当前快照中不存在该 ref 时返回 `stale_ref`。
- 元素不可见返回 `not_visible`；点击被遮挡时会先尝试最近 label/关联控件与
  原生/force 兜底，仍失败才返回 `covered`。同一目标重复 `covered` 会追加明确
  替代建议（label/控件、`force=true`、`click_xy`）。
