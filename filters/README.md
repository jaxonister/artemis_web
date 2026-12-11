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
- 名称推断顺序：`aria-label` → 关闭类名 → 自绘控件类型 → 文本 →
  `placeholder` → `title` → `alt`
- 补充扫描无文本的自绘控件（类名含 `checkbox` / `icon-select` /
  `icon-radio` / `switch`，或 `input[type=checkbox|radio]`），
  命名为「复选框 / 单选框 / 开关」，避免模型去点旁边的协议文字
- 返回 `xpath / name / container / bbox`，无名称元素附带 `class_name`

直接开启开关即可使用；需要定制时修改该文件。

## 契约

JS 是一个函数，返回**最终要展示给模型的元素数组**：

- 返回空数组 → 先等待页面就绪并重试，仍为空才任务失败（`about:` 初始页除外）
- 返回非数组、元素不是对象、缺少定位、JS 异常 → 任务失败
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
