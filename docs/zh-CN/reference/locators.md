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

## 多命中处理

某个策略命中多个元素时：

1. 先按可见性过滤，若只有一个可见则使用它；
2. 否则用元素唯一的 `css_path` 或 `xpath` 消歧；
3. 仍无法唯一确定则返回 `ambiguous`。

名称校验同时检查 `aria-label`、可见文本与 `placeholder`。

## iframe 支持

来自 iframe 的元素带 `frame_index`，驱动解析对应 Playwright `Frame` 并在其中
执行定位。读取 iframe 正文：

```json
{"action": "read", "kind": "text", "frame_index": 1}
```

## 坐标兜底

坐标兜底默认关闭，仅允许 `allows_coordinate_fallback=true` 的元素（当前为
canvas），点击前用 `document.elementFromPoint` 校验命中目标。`fill` 永不使用
坐标兜底。

## ref 生命周期

- `ref` 是快照内编号。
- ref 按元素身份（定位、角色、名称等）跨快照复用，轮播/广告变化不会导致整页重新编号。
- 当前快照中不存在该 ref 时返回 `stale_ref`。
- 元素不可见返回 `not_visible`；点击被遮挡返回 `covered`。
