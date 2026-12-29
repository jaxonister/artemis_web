# Custom JS Extractor

English | [简体中文](../zh-CN/user-guide/custom-js.md)

[Back to documentation index](../README.md)

## Enable

```dotenv
ARTEMIS_WEB_CUSTOM_JS_ENABLED=true
ARTEMIS_WEB_CUSTOM_JS_DIR=./filters
```

When enabled, every snapshot executes
`<ARTEMIS_WEB_CUSTOM_JS_DIR>/custom_extractor.js` once per frame in
`page.frames` (main page and same-origin/cross-origin iframes), tagging each
element with its `frame_index`. The returned element array is the final set
shown to the model; built-in logic only enriches locators and fields in the
element's own frame. If a child/cross-origin frame fails, its elements are
skipped while the frame metadata is kept; only main-frame failures fail the
snapshot. Frame collection is capped by `ARTEMIS_WEB_MAX_FRAMES` (default 20)
and `ARTEMIS_WEB_MAX_FRAME_DEPTH` (default 3). Do not recursively traverse
iframe `contentDocument` inside the main-page script.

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

- Returning an empty array on non-`about:` pages polls again every 500 ms
  within `ARTEMIS_WEB_CUSTOM_JS_EMPTY_TIMEOUT_SECONDS` (default 12 s); while a
  full-screen loader/mask is visible the poll waits for it to disappear within
  the remaining budget. Once a non-empty array is returned, extraction
  continues immediately; if the timeout expires while still empty, the result
  is `empty_result` (with wait duration, retry count, and current URL in the
  detail). Initial `about:` pages still return an empty array immediately
  without waiting.
- Navigation/refresh races (`Execution context was destroyed`,
  `Cannot find context`, `Inspected target navigated`, `Target closed`, etc.)
  are retried a limited number of times within a bounded time budget, waiting
  for page readiness and DOM stability before each retry; the budget never
  exceeds the single-step timeout.
- By default (`ARTEMIS_WEB_CUSTOM_JS_FALLBACK_TO_BUILTIN=true`), after the
  empty-result timeout the snapshot falls back to the built-in
  `DomExtractor`, logs a warning, and records `extraction_mode=builtin` plus
  `extraction_warning` in snapshot perception metadata. Set the variable to
  `false` to fail the task with `custom_js_error` instead. The built-in
  extractor does not use the custom visibility filter, so it may return
  elements covered by a loading overlay.
- Returning a non-array, non-object elements, missing locators, or throwing a JS
  exception fails the task with `custom_js_error`. If a snapshot fails due to
  a navigation race/context destruction on a verification/reloading page, the
  driver performs a lightweight block-page check and reports
  `anti_bot_blocked` (`block_page`) instead of a plain `execution_failed`.
- Elements not returned are treated as filtered out.
- Each returned element must include an executable locator: `xpath`, `selector`,
  or `css_path`.
- An element whose locator is not unique or is invisible is dropped and logged;
  other elements continue.
- Optional fields: `tag`, `role`, `name`, `label`, `placeholder`, `text`,
  `test_id`, `href`, `value`, `checked`, `is_enabled`, `bbox`, `container`,
  `class_name`.
- Built-in enrichment fills a missing `name` for form controls in order:
  `aria-label` → associated label → `placeholder` → `title` → `name` attribute
  → `id` attribute, without overriding an existing label. It also skips
  decorative Select2/CSS spans inside combobox containers and keeps the
  combobox label name and current selected text.

## Failure Evidence

When a snapshot fails (for example `custom_js_error`), the driver tries to
save the failure scene into the task trace directory before raising the
original error:

- `screenshots/failure_snapshot.png`: current page screenshot (if the page is
  still available)
- `dom/failure_snapshot.html`: current page HTML (truncated at 200,000
  characters)
- `dom/failure_snapshot.json`: current URL, title, relative paths, and any
  capture errors

The paths are written to `status.json` (`failure_scene`), the task summary,
and the Markdown/HTML reports. If the page is already closed or capture fails,
the reason is recorded without masking the original error.

## Debugging

Run `artemis-web extract https://example.com` to see the extraction mode,
element count, and formatted elements. Check logs for dropped elements.
