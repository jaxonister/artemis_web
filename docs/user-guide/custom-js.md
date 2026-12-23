# Custom JS Extractor

English | [简体中文](../zh-CN/user-guide/custom-js.md)

[Back to documentation index](../README.md)

## Enable

```dotenv
ARTEMIS_WEB_CUSTOM_JS_ENABLED=true
ARTEMIS_WEB_CUSTOM_JS_DIR=./filters
```

When enabled, every snapshot first executes
`<ARTEMIS_WEB_CUSTOM_JS_DIR>/custom_extractor.js`. The returned element array
is the final set shown to the model; built-in logic only enriches locators and
fields.

The repository includes `filters/custom_extractor.js` and a minimal
`filters/custom_extractor.example.js`. See `filters/README.md` for the bundled
extractor's behavior.

## Contract

The JS file must export a function returning an array of element objects:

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

Rules:

- Returning an empty array waits and retries for page readiness; if it is still
  empty the task fails (except initial `about:` pages).
- Returning a non-array, non-object elements, missing locators, or throwing a JS
  exception fails the task with `custom_js_error`.
- Elements not returned are treated as filtered out.
- Each returned element must include an executable locator: `xpath`, `selector`,
  or `css_path`.
- An element whose locator is not unique or is invisible is dropped and logged;
  other elements continue.
- Optional fields: `tag`, `role`, `name`, `label`, `placeholder`, `text`,
  `test_id`, `href`, `value`, `checked`, `is_enabled`, `bbox`, `container`,
  `class_name`.

## Debugging

Run `artemis-web extract https://example.com` to see the extraction mode,
element count, and formatted elements. Check logs for dropped elements.
