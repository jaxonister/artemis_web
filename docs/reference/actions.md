# Actions Reference

English | [简体中文](../zh-CN/reference/actions.md)

[Back to documentation index](../README.md)

The model returns one JSON action object per step. All actions accept optional
`reason` (short rationale) and `memory` (1-3 sentences of progress memory).
Unknown fields are rejected.

## Input Actions

| Action | Fields | Description |
|---|---|---|
| `fill` | `ref`, `text`, `submit=false` | Set input value; `submit=true` presses Enter and waits for feedback |
| `type` | `ref`, `text`, `clear_first=true`, `delay_ms=50` | Type characters to trigger keyboard/input events |
| `clear` | `ref` | Clear input or editable area |
| `focus` | `ref` | Focus element |
| `focus_and_clear` | `ref` | Focus and clear |
| `erase` | `ref`, `chars=1` | Delete characters |
| `upload` | `ref`, `files` | Upload file paths |

## Click and Gesture Actions

| Action | Fields | Description |
|---|---|---|
| `click` | `ref`, `force=false`, `dialog_text` | Click element; `dialog_text` answers a native prompt |
| `double_click` | `ref` | Double click |
| `right_click` | `ref` | Right click |
| `long_press` | `ref`, `duration_ms=800` | Long press |
| `click_sequence` | `steps` | Atomic sequence of click/fill/type/press_key |
| `click_xy` | `x`, `y` | Viewport coordinate click fallback |
| `hover` | `ref` | Hover element |
| `drag` | `from_ref`, `to_ref`, `duration_ms=500` | Drag element to element |
| `swipe` | `ref`, `direction=up`, `distance_percent=60`, `duration_ms=500` | Swipe page or container |

## Batch and Overlay Actions

| Action | Fields | Description |
|---|---|---|
| `batch` | `steps` (1-12) | Execute deterministic substeps sequentially: click/fill/type/clear/check/select/press_key/hover/wait |
| `dismiss_overlays` | `max_count=5` (1-10) | Close visible non-form overlays |

`batch` and `click_sequence` reuse refs from the current snapshot and stop on
the first failed substep.

## Form Actions

| Action | Fields | Description |
|---|---|---|
| `select` | `ref`, `by=value|label|index`, `value`, `label`, `index` | Select dropdown option |
| `check` | `ref`, `checked=true` | Check or uncheck; omitting `checked` checks |

## Navigation Actions

| Action | Fields | Description |
|---|---|---|
| `navigate` | `url` | Open URL |
| `history` | `direction=back|forward` | Browser history |
| `reload` | — | Reload page |
| `tabs` | `operation=list|new|switch|close`, `index`, `url` | Manage tabs |

## Scroll Action

| Action | Fields | Description |
|---|---|---|
| `scroll` | `direction=up|down|left|right`, `ref`, `to=top|bottom|element`, `delta_x=0`, `delta_y=0` | Scroll page or container |

`to="top"` / `to="bottom"` scroll the largest visible scrollable container and
also support document scrolling when no element is provided. `direction` with
deltas uses mouse wheel scrolling.

## Wait Action

| Action | Fields | Description |
|---|---|---|
| `wait` | `kind=seconds|element_visible|element_hidden|text|url|network_idle`, `seconds=1`, `ref`, `value`, `timeout_ms=5000` | Wait for time or condition |

## Read Action

| Action | Fields | Description |
|---|---|---|
| `read` | `kind=text|value|attribute|title|url|count|alerts|table`, `ref`, `attribute`, `frame_index` | Read page or element information |

Notes:

- `kind="text"` without `ref` reads the visible dialog if present, otherwise the
  page body, up to 10,000 characters.
- `frame_index` selects an iframe.
- `kind="table"` reads HTML tables, ARIA tables/grids, and OrangeHRM-style tables.

## Assert Action

```json
{"action": "assert", "kind": "url_contains", "value": "/dashboard"}
```

Kinds: `visible`, `hidden`, `text_contains`, `text_equals`, `value_equals`,
`checked`, `enabled`, `url_contains`, `url_equals`, `title_contains`, `count`,
`attribute_equals`, `alert_contains`, `alert_absent`, `no_error_alert`,
`page_text_contains`, `page_text_not_contains`.

Fields: `ref`, `value`, `attribute`, `checked`, `expected`.

## Media, OCR, and Script Actions

| Action | Fields | Description |
|---|---|---|
| `screenshot` | `full_page=false`, `name` | Save screenshot for evidence |
| `ocr` | `ref`, `selector`, `xpath` | Extract text from an image |
| `solve_captcha` | `input_ref`, `image_ref` | Recognize the CAPTCHA image and fill input |
| `eval_js` | `script`, `ref` | Evaluate JavaScript; disabled by default (`ALLOW_EVAL_JS`) |

## Task Control Actions

| Action | Fields | Description |
|---|---|---|
| `finish` | `status=success|failed`, `summary` | End the task; `success` is verified first |
| `request_human` | `message` | Pause for human takeover |

`finish(success)` is checked by an independent model using the goal, trace, and
final page evidence. Insufficient evidence produces a `finish_check` step and
the agent continues.
