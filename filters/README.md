# 自定义 JS 提取器

在 `.env` 中开启：

```ini
ARTEMIS_WEB_CUSTOM_JS_ENABLED=true
ARTEMIS_WEB_CUSTOM_JS_DIR=./filters
```

系统会固定读取本目录下的 `custom_extractor.js`。

本目录已包含一份基于 DOM 树构建逻辑适配好的 `custom_extractor.js`：

- 只返回高亮交互元素
- 过滤 `header/footer/nav` 与广告位
- 弹窗关闭按钮命名“关闭”，并带 `dialog: 标题` 上下文
- 名称推断顺序：`aria-label` → 关闭类名 → 自绘控件类型 → 关联 label → 文本 →
  表单控件 `placeholder` → `title` → `alt` → `name` 属性 → `id` 属性
- `<label>` 内嵌或关联 checkbox/radio/switch 时优先暴露 label（带对应控件角色），
  跳过内部装饰 span；补充扫描无文本的自绘控件（类名含 `checkbox` /
  `icon-select` / `icon-radio` / `switch`，或 `input[type=checkbox|radio]`），
  命名为「复选框 / 单选框 / 开关」，避免模型去点旁边的协议文字
- 识别 Select2 容器：暴露 combobox 容器并使用关联 label/当前选中文本作为名称，
  跳过 `.select2-selection__rendered`/箭头等装饰 span，保留可见的内部搜索输入框
- 返回 `xpath / name / container / bbox`，无名称元素附带 `class_name`

直接开启开关即可使用；需要定制时修改该文件。脚本会由驱动按 `page.frames`
逐个 frame 执行（主页面与同源/跨域 iframe 分别执行），不要在主页面脚本里递归
iframe 的 `contentDocument`，避免重复或无法定位。

## 契约

JS 是一个函数，返回**最终要展示给模型的元素数组**：

- 返回空数组 → 在 `ARTEMIS_WEB_CUSTOM_JS_EMPTY_TIMEOUT_SECONDS`（默认 12 秒）
  预算内每 500 ms 轮询重试（全屏 loading 遮罩存在时会先等待遮罩消失），仍为空
  才判定空结果（`about:` 初始页立即返回空数组）。默认
  `ARTEMIS_WEB_CUSTOM_JS_FALLBACK_TO_BUILTIN=true`，空结果会记录 warning 并降级
  到内置 `DomExtractor` 继续任务（`extraction_mode=builtin`、
  `extraction_warning` 写入快照感知元数据）；设为 `false` 时任务以
  `custom_js_error` 失败。
- 导航/刷新导致 `Execution context was destroyed`、`Cannot find context` 等上下文
  销毁错误时，会在有限时间和次数预算内等待页面 ready / DOM 稳定后重试；持续
  失败的验证页会被识别为 `block_page`（`anti_bot_blocked`）。
- 返回非数组、元素不是对象、缺少定位、JS 异常 → 任务失败
- 快照失败时会尽量保存失败现场：`screenshots/failure_snapshot.png`、
  `dom/failure_snapshot.html`（最多 200,000 字符）与
  `dom/failure_snapshot.json`，并写入 `status.json` 与报告中。
- 没返回的元素 → 视为被过滤掉
- 返回的元素必须带可执行定位：`xpath` / `selector` / `css_path`
- 单个元素定位不唯一或不可见 → 丢弃该元素并记录日志，其余元素继续
- 可选字段：`tag`、`role`、`name`、`label`、`placeholder`、`text`、`test_id`、`href`、`value`、`checked`、`is_enabled`、`bbox`、`container`、`class_name`

驱动按 frame 批量补全这些字段与定位，不会再遍历整个页面。

## 示例

```js
() => {
  return [
    {
      xpath: "/html/body/div[2]/div/div/button",
      tag: "button",
      role: "button",
      name: "关闭",
      container: "dialog: 请选择您感兴趣的考试",
    },
  ];
};
```

`custom_extractor.example.js` 是一个可直接复制的最小示例。
