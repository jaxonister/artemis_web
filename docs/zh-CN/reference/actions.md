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

## 点击与手势动作

| 动作 | 字段 | 说明 |
|---|---|---|
| `click` | `ref`、`force=false`、`dialog_text` | 点击元素；`dialog_text` 用于原生 prompt |
| `double_click` | `ref` | 双击 |
| `right_click` | `ref` | 右键点击 |
| `long_press` | `ref`、`duration_ms=800` | 长按 |
| `click_sequence` | `steps` | click/fill/type/press_key 原子连续动作 |
| `click_xy` | `x`、`y` | 视口坐标点击兜底 |
| `hover` | `ref` | 悬停元素 |
| `drag` | `from_ref`、`to_ref`、`duration_ms=500` | 元素到元素拖拽 |
| `swipe` | `ref`、`direction=up`、`distance_percent=60`、`duration_ms=500` | 页面或容器滑动手势 |

## 批量与弹窗动作

| 动作 | 字段 | 说明 |
|---|---|---|
| `batch` | `steps`（1-12） | 顺序执行确定性子动作：click/fill/type/clear/check/select/press_key/hover/wait |
| `dismiss_overlays` | `max_count=5`（1-10） | 关闭可见的非表单弹窗 |

`batch` 与 `click_sequence` 复用当前快照的 ref，子动作失败立即中止。

## 表单动作

| 动作 | 字段 | 说明 |
|---|---|---|
| `select` | `ref`、`by=value|label|index`、`value`、`label`、`index` | 选择下拉选项 |
| `check` | `ref`、`checked=true` | 勾选/取消勾选；省略 `checked` 默认勾选 |

## 导航动作

| 动作 | 字段 | 说明 |
|---|---|---|
| `navigate` | `url` | 打开 URL |
| `history` | `direction=back|forward` | 浏览器前进/后退 |
| `reload` | — | 刷新页面 |
| `tabs` | `operation=list|new|switch|close`、`index`、`url` | 标签页管理 |

## 滚动动作

| 动作 | 字段 | 说明 |
|---|---|---|
| `scroll` | `direction=up|down|left|right`、`ref`、`to=top|bottom|element`、`delta_x=0`、`delta_y=0` | 滚动页面或容器 |

未传元素时，`to="top"` / `to="bottom"` 会滚动可见且面积最大的内部滚动容器，
同时兼容整页滚动；带 delta 的方向滚动使用鼠标滚轮。

## 等待动作

| 动作 | 字段 | 说明 |
|---|---|---|
| `wait` | `kind=seconds|element_visible|element_hidden|text|url|network_idle`、`seconds=1`、`ref`、`value`、`timeout_ms=5000` | 等待时间或条件 |

## 读取动作

| 动作 | 字段 | 说明 |
|---|---|---|
| `read` | `kind=text|value|attribute|title|url|count|alerts|table`、`ref`、`attribute`、`frame_index` | 读取页面或元素信息 |

说明：

- `kind="text"` 不带 `ref` 时优先读取可见弹窗正文，否则读取页面正文，最多 10000 字。
- `frame_index` 用于指定 iframe。
- `kind="table"` 支持 HTML 表格、ARIA table/grid 与 OrangeHRM 风格表格。

## 断言动作

```json
{"action": "assert", "kind": "url_contains", "value": "/dashboard"}
```

类型：`visible`、`hidden`、`text_contains`、`text_equals`、`value_equals`、
`checked`、`enabled`、`url_contains`、`url_equals`、`title_contains`、`count`、
`attribute_equals`、`alert_contains`、`alert_absent`、`no_error_alert`、
`page_text_contains`、`page_text_not_contains`。

字段：`ref`、`value`、`attribute`、`checked`、`expected`。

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
| `finish` | `status=success|failed`、`summary` | 结束任务；`success` 会先经过完成校验 |
| `request_human` | `message` | 暂停等待人工接管 |

`finish(success)` 由独立模型根据目标、轨迹与最终页面证据校验；证据不足会生成
`finish_check` 步骤并继续执行。
