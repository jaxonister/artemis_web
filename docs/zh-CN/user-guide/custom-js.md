# 自定义 JS 提取器

[English](../../user-guide/custom-js.md) | 简体中文

[返回文档首页](../README.md)

## 开启

```dotenv
ARTEMIS_WEB_CUSTOM_JS_ENABLED=true
ARTEMIS_WEB_CUSTOM_JS_DIR=./filters
```

开启后，每次快照先执行 `<ARTEMIS_WEB_CUSTOM_JS_DIR>/custom_extractor.js`，
返回的元素数组作为最终元素集合展示给模型；内置逻辑只补全定位与字段。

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

- 返回空数组：先等待页面就绪并重试，仍为空则任务失败（初始 `about:` 页面除外）。
- 返回非数组、元素不是对象、缺少定位或 JS 异常：任务以 `custom_js_error` 失败。
- 未返回的元素视为被过滤掉。
- 每个元素必须带可执行定位：`xpath`、`selector` 或 `css_path`。
- 单个元素定位不唯一或不可见时丢弃并记录日志，其余元素继续。
- 可选字段：`tag`、`role`、`name`、`label`、`placeholder`、`text`、`test_id`、
  `href`、`value`、`checked`、`is_enabled`、`bbox`、`container`、`class_name`。

## 调试

运行 `artemis-web extract https://example.com` 查看提取模式、元素数量和格式化
元素列表；被丢弃元素可在日志中查看。
