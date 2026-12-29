# 自定义 JS 提取器

[English](../../user-guide/custom-js.md) | 简体中文

[返回文档首页](../README.md)

## 开启

```dotenv
ARTEMIS_WEB_CUSTOM_JS_ENABLED=true
ARTEMIS_WEB_CUSTOM_JS_DIR=./filters
```

开启后，每次快照会按 `page.frames` 逐个 frame 执行
`<ARTEMIS_WEB_CUSTOM_JS_DIR>/custom_extractor.js`（主页面与同源/跨域 iframe
分别执行），为元素标记正确的 `frame_index`；返回的元素数组作为最终元素集合
展示给模型，内置逻辑只在元素所属 frame 内补全定位与字段。子 frame/跨域 frame
执行失败只跳过其内部元素并保留 frame 元数据，仅主 frame 失败会使快照失败。
frame 收集受 `ARTEMIS_WEB_MAX_FRAMES`（默认 20）与
`ARTEMIS_WEB_MAX_FRAME_DEPTH`（默认 3）限制。主页面脚本中不要递归遍历 iframe 的
`contentDocument`。

仓库自带 `filters/custom_extractor.js` 和最小示例
`filters/custom_extractor.example.js`，内置提取器行为见 `filters/README.md`。

## 契约

JS 文件必须导出一个函数并返回元素对象数组：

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

规则：

- 非 `about:` 页面返回空数组时，在 `ARTEMIS_WEB_CUSTOM_JS_EMPTY_TIMEOUT_SECONDS`
  （默认 12 秒）预算内每 500 ms 轮询重新执行；存在全屏 loading 遮罩时会在剩余
  预算内先等待遮罩消失。一旦返回非空数组立即继续提取；超时仍为空才判定为
  `empty_result`（详情包含等待时长、重试次数与当前 URL）。初始 `about:` 页面仍
  立即返回空数组，不等待。
- 导航/刷新竞争（`Execution context was destroyed`、`Cannot find context`、
  `Inspected target navigated`、`Target closed` 等）会在有限时间/次数预算内
  重试，重试前等待页面 ready 与 DOM 稳定；重试预算不超过单步超时。
- 默认 `ARTEMIS_WEB_CUSTOM_JS_FALLBACK_TO_BUILTIN=true`：空结果超时后记录
  warning 并降级到内置 `DomExtractor`，继续任务且 `extraction_mode=builtin`，
  同时在快照感知元数据中记录 `extraction_warning`。设为 `false` 时以
  `custom_js_error` 失败。内置提取器不应用自定义可见性过滤，可能返回被 loading
  遮罩覆盖的元素。
- 返回非数组、元素不是对象、缺少定位或 JS 异常：任务以 `custom_js_error` 失败。
  若快照因导航竞争/上下文销毁失败且当前页面是持续 reload 的验证/拦截页，驱动会
  先做轻量拦截页检测并进入 `block_page`（`anti_bot_blocked`），不会误报为普通
  `execution_failed`。
- 未返回的元素视为被过滤掉。
- 每个元素必须带可执行定位：`xpath`、`selector` 或 `css_path`。
- 单个元素定位不唯一或不可见时丢弃并记录日志，其余元素继续。
- 可选字段：`tag`、`role`、`name`、`label`、`placeholder`、`text`、`test_id`、
  `href`、`value`、`checked`、`is_enabled`、`bbox`、`container`、`class_name`。
- 内置补全为缺少 `name` 的表单控件按 `aria-label` → 关联 label →
  `placeholder` → `title` → `name` 属性 → `id` 属性顺序兜底命名，不覆盖已有
  label；同时会跳过多选框容器内的 Select2 装饰 span，并保留 combobox 的名称
  与当前选中文本。

## 失败现场

快照失败（例如 `custom_js_error`）时，驱动会在抛出原始错误前尽量把失败现场
保存到任务 trace 目录：

- `screenshots/failure_snapshot.png`：当前页面截图（页面仍可用时）
- `dom/failure_snapshot.html`：当前页面 HTML（最多 200,000 字符）
- `dom/failure_snapshot.json`：当前 URL、标题、相对路径与采集错误

路径会写入 `status.json`（`failure_scene`）、任务摘要以及 Markdown/HTML 报告。
若页面已关闭或采集失败，会记录原因，不会覆盖原始错误。

## 调试

运行 `artemis-web extract https://example.com` 查看提取模式、元素数量和格式化
元素列表；被丢弃元素可在日志中查看。
