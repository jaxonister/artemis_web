# 自定义 JS 提取器

在 `.env` 中开启：

```ini
ARTEMIS_WEB_CUSTOM_JS_ENABLED=true
ARTEMIS_WEB_CUSTOM_JS_DIR=./filters
```

系统会固定读取本目录下的 `custom_extractor.js`。

## 契约

JS 是一个函数，返回**最终要展示给模型的元素数组**：

- 返回空数组 → 任务失败
- 没返回的元素 → 视为被过滤掉
- 返回的元素必须带可执行定位：`xpath` / `selector` / `css_path`
- 定位必须唯一且可见
- 可选字段：`tag`、`role`、`name`、`label`、`placeholder`、`text`、`test_id`、`href`、`value`、`checked`、`is_enabled`、`bbox`、`container`

内置提取只负责补全这些字段与定位，不会再遍历整个页面。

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
