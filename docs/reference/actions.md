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

`upload` resolves the target element first. For a native `input[type=file]` it
calls `set_input_files` directly. For buttons, labels, or other trigger
controls it clicks the element inside `page.expect_file_chooser()` and sets
the files on the captured chooser; hidden file inputs behind a visible button
are supported. Multiple files and missing-file validation are supported. A
timeout without a file chooser returns a clear `timeout` `ActionError`.

`fill` on `input[type=range]` uses the native
`HTMLInputElement.prototype.value` setter and dispatches bubbling `input` and
`change` events, so React-controlled sliders update both the DOM value and
visible state. Other input types keep using Playwright `fill`.

For `contenteditable` elements and iframe rich-text editors, both `fill` and
`type` detect the real editable target: the element itself or its nearest
editable ancestor (`contenteditable="true"`, empty, or `plaintext-only`), an
editable frame `body` or its ancestor, or the frame body when
`document.designMode="on"`. If the descriptor's `xpath`/`css_path` points to a
child node inside the editor, the driver walks back to the editable container
in that same frame. Writes are performed inside the element's frame: Playwright
`fill` is tried first (supported for contenteditable), then native text write
plus bubbling `input`/`change` events as a fallback; they do not rely on global
`page.keyboard` focus for iframe editors. After writing, the content is read in
the same frame and verified, and a mismatch returns a clear validation error
instead of silently succeeding. `clear_first=false` appends while keeping the
existing content. Normal input/textarea and Select2 behavior is unchanged.

`fill` and `type` use the configurable action timeout
(`ARTEMIS_WEB_ACTION_TIMEOUT_MS`, default 10000 ms). Before writing, the target
is scrolled into view and waited until stable; a single timeout retries once
after a short delay if the element is still attached. A detached element
returns `stale_ref` with a refresh-snapshot hint. If the target is a
non-native combobox/Select2 span (for example `role=combobox/textbox`), the
driver locates the inner or associated input (such as `.select2-search__field`
or a child input) and operates on it; when no input can be found it returns a
clear error suggesting `choose` or clicking to expand the dropdown first.

## Download Action

| Action | Fields | Description |
|---|---|---|
| `download` | `ref`, `filename`, `timeout_ms=30000` | Click element inside `expect_download` and save the file |

- Files are saved under the task directory `downloads/`; without a task
  directory the configured `ARTEMIS_WEB_DOWNLOAD_DIR` is used.
- `filename` overrides `suggested_filename`; filenames are sanitized (path
  separators, `..`, and control characters removed) and duplicate names are
  renamed (for example `report (1).txt`) instead of overwriting.
- Download metadata records saved path, filename, source URL, size (when
  available), and duration in a driver list visible to `read(kind="downloads")`
  and step results.
- A timeout without a download event returns a clear `timeout` `ActionError`.

## Click and Gesture Actions

| Action | Fields | Description |
|---|---|---|
| `click` | `ref`, `force=false`, `dialog_action=accept\|dismiss`, `dialog_text` | Click element; control native dialogs triggered by the click |
| `double_click` | `ref` | Double click |
| `right_click` | `ref` | Right click |
| `long_press` | `ref`, `duration_ms=800` | Long press |
| `click_sequence` | `steps` | Atomic sequence of click/fill/type/press_key; click steps accept `dialog_action` and `dialog_text` |
| `click_xy` | `x`, `y` | Viewport coordinate click fallback |
| `hover` | `ref` | Hover element |
| `drag` | `from_ref`, `to_ref`, `duration_ms=500` | Drag element to element |
| `drag_xy` | `from_x`, `from_y`, `to_x`, `to_y`, `steps=10` (>=1), `duration_ms=500` | Mouse drag between viewport coordinates |
| `swipe` | `ref`, `direction=up`, `distance_percent=60`, `duration_ms=500` | Swipe page or container |

Native dialog control on `click` (default `dialog_action="accept"`):

- `accept`: alert/confirm call `dialog.accept()`, prompt calls
  `dialog.accept(dialog_text)` when `dialog_text` is provided.
- `dismiss`: calls `dialog.dismiss()`.
- Events are recorded with `type`, `message`, and the handled outcome
  (`action`/`handled`: `accepted` or `dismissed`). Pending dialog state is
  cleared after every click, so a click that triggers no dialog never affects
  the next click.

`drag_xy` validates that both start and end coordinates are inside the current
viewport and moves the mouse in `steps` increments over `duration_ms`.

Covered click fallback: when the click center is blocked by another element
(or Playwright reports `covered`), the driver looks for the nearest `<label>`
or associated checkbox/radio/switch control and tries clicking it, then falls
back to native `element.click()` and `force=True` for controls. Only when all
fallbacks fail is `covered` returned. A second consecutive `covered` on the
same target adds explicit alternatives to the error message (click the
label/associated control, set `force=true`, or use `click_xy`).

Transient option retry: when a click on an option-like target (`option`,
`menuitem`, `menuitemradio`, `menuitemcheckbox`, or a `link` inside a visible
listbox/autocomplete overlay) first fails with `not_visible`, `stale_ref`,
timeout, or not-found (for example the autocomplete overlay refreshes or
hides between snapshot and click), the driver retries once. It re-finds a
visible enabled element by text/name inside the current visible popup, option
list, or autocomplete overlay, then clicks the new handle with a short timeout
(falling back to `force=True` when needed). If the overlay has closed and an
input's current value already reflects the selected option text, the click is
not forced to fail and a note containing the current value is returned for the
model to judge. If the single retry still fails, a clear error preserves the
original failure and retry details. Normal element clicks and the covered
fallback are unchanged.

Form validation feedback: after a submit/save-like click that does not
navigate, the driver checks `:invalid` / `[aria-invalid="true"]` fields and
visible field error/warning text, appending `页面校验失败：field - message`
alerts to the step feedback. Existing alert extraction is unchanged.

## Keyboard Actions

| Action | Fields | Description |
|---|---|---|
| `press_key` | `key`, `ref` | Press a key or combo such as `Control+A` |
| `key_down` | `key` (non-empty) | Hold a key down |
| `key_up` | `key` (non-empty) | Release a held key |

`key_down` / `key_up` call `page.keyboard.down()` / `up()` for combinations
that span multiple actions, such as holding `Shift` while pressing another key.
Common key aliases are normalized to Playwright names (for example
`Page_Down`/`pagedown`/`PGDN` to `PageDown`, `Esc` to `Escape`, `Spacebar` to
`Space`); unknown keys keep the original Playwright error.

Safety guards: consecutive untargeted keyboard inputs (such as `press_key`
without `ref`, `key_down`, or `key_up`) reaching 15 steps fail early with
`input_loop`; the same untargeted action failing 3 times consecutively fails
with `repeated_action`.

## Batch and Overlay Actions

| Action | Fields | Description |
|---|---|---|
| `batch` | `steps` (1-12) | Execute deterministic substeps sequentially: click/fill/type/clear/check/select/press_key/hover/wait |
| `dismiss_overlays` | `max_count=5` (1-10) | Close visible non-form overlays |

`batch` and `click_sequence` reuse refs from the current snapshot and stop on
the first failed substep. Click substeps accept `dialog_action` and
`dialog_text`; wait substeps accept `status` and `method`.

`batch` validation fallback and failure behavior:

- When a `batch` is rejected because it contains otherwise valid top-level
  actions that `batch` does not support (`scroll`, `read`, `focus`,
  `focus_and_clear`, `cookie`, `navigate`, etc.) or because it exceeds 12
  steps, the runner splits its steps in the original order and executes each
  one as a standalone action without another LLM call. Each split step is
  recorded as its own trace step and is bounded by the per-step timeout; the
  first failure stops the remaining split steps and returns the failure to the
  model for re-observation. Already completed prefix steps are never replayed.
- If any substep itself is invalid (for example `click` missing `ref` or an
  unknown field), the whole batch fails validation before executing any
  substep; the error identifies the substep index, action, field, expected
  value, and a minimal correct example.
- If a valid `batch` fails midway at runtime, completed prefix steps are not
  replayed; the failed substep, its index, and the failure scene
  (`screenshots/failure_snapshot.png`, `dom/failure_snapshot.html`) are
  recorded and returned to the model.
- Parse errors are concise Chinese messages. Only three unambiguous forms are
  auto-normalized: `scroll` with `direction=bottom|top` (or `direction="to"`
  plus `to=bottom|top`) becomes a valid `direction` + `to`,
  `wait(kind="seconds")` with numeric `value` and no `seconds` becomes
  `seconds` with `value` removed, and `select` field swaps are corrected
  (`by="value"` with blank/missing `value` but non-blank `label` switches to
  `by="label"`; `by="label"` with blank/missing `label` but non-blank `value`
  uses that value as `label`). When both fields are provided or both are
  blank, no guess is made. Other ambiguous fields are left to error feedback.
- Consecutive parse failures trip a circuit breaker (5 consecutive failures or
  3 consecutive failures of the same error category), failing early with
  `action_parse_circuit_open`; `parse_failure_stats` and `last_raw_output` are
  saved in `status.json`.

## Form Actions

| Action | Fields | Description |
|---|---|---|
| `select` | `ref`, `by=value\|label\|index`, `value`, `label`, `index` | Select an option in a native `<select>` |
| `choose` | `ref`, `option`, `option_ref`, `index`, `exact=false`, `timeout_ms=5000` | Select an option in a custom dropdown/combobox |
| `date` | `ref`, `value` (`YYYY-MM-DD` or `YYYY-MM-DDTHH:mm`), `timeout_ms=5000` | Set a native, editable, or custom date/date-time component |
| `check` | `ref`, `checked=true` | Check or uncheck; omitting `checked` checks |

`check` reads the live state of the control: native `input[type=checkbox|radio]`
uses `el.checked`; `aria-checked`, associated native controls of a `label` or
`role=checkbox|radio|switch` (for example `el.control`, nested or `label[for]`
inputs), and common class/data `checked`/`selected`/`active` markers are also
resolved. After toggling a custom control the driver re-reads the state and
raises a clear error if the state does not match the requested value; when the
state cannot be determined at all, `check` and `assert(kind="checked")` raise
an explicit error instead of falling back to stale snapshot data. Native
`input` controls keep using `set_checked`.

`select` safe normalization applies only to `select` actions (including
substeps inside `batch`): blank strings count as missing. `by="value"` without
`value` but with `label` becomes `by="label"`; `by="label"` without `label`
but with `value` uses `value` as `label`. Providing both fields or leaving both
blank is left unchanged. Runtime errors report the current `by`, the missing
field, and correction hints (for example, `by="value"` missing `value` with
`label` present suggests `by="label"`; `by="label"` missing `label` with
`value` present suggests putting the option text in `label`). If `select` (or
a `select` substep inside `batch`) targets a non-native element, the original
runtime error is preserved and the generic hint
`目标元素不是原生 <select>；自定义下拉请改用 choose，或先 click 展开后按 option 选择`
is appended. `choose` and other actions are unaffected.

### `choose` (custom dropdowns)

```json
{"action": "choose", "ref": "e10", "option": "Shanghai"}
{"action": "choose", "ref": "e10", "option_ref": "e15"}
{"action": "choose", "ref": "e10", "index": 1}
```

- Validation: `ref` must be non-empty, and exactly one of `option` /
  `option_ref` / `index` must be provided. `index` is zero-based (`>= 0`);
  `exact=false` matches visible text by substring, `exact=true` requires an
  exact match; `timeout_ms` must be `>= 1`.
- The driver checks the trigger's (or nearest combobox's) `aria-expanded`
  state before clicking. An already expanded trigger is not clicked again, so
  the open dropdown is not toggled closed; only a collapsed trigger is clicked,
  followed by a short wait for the trigger's own dropdown scope to appear.
  `option_ref` uses the option element from the current snapshot (if that
  option is already visible it is clicked directly to avoid toggling the
  dropdown closed).
- After clicking a candidate (up to 2 matching candidates), the driver reads
  the trigger's displayed value (`aria-valuetext`, input value / selected
  options, visible text, label/title). If the displayed value clearly differs
  from the target `option`, the next matching candidate is tried; if all
  attempts mismatch, a clear error reports the actual selected value and the
  expected target instead of silently succeeding.
- Option and search-input resolution is scoped to the trigger's own dropdown:
  1. targets referenced by the trigger's / nearest combobox's / nearby
     ancestor's `aria-controls` or `aria-owns`, expanded to their visible
     popup/dropdown container;
  2. for Select2-style triggers, the visible dropdown associated with the
     nearest `.select2-container` (matching `data-select2-id` or nearest open
     container when several are open);
  3. visible popup sibling nodes of the trigger's container;
  4. only when none of the above exists, the visible popup layer nearest to
     the trigger.
  When an explicit own popup exists, other open Select2 result containers or
  other visible popups are not added. Only visible, clickable, non-disabled,
  non-decorative entries are collected; unrelated page-wide list items or
  other dropdowns' options are never reported as options.
- Search input selection is also trigger-scoped: the first visible, enabled
  search input is taken from the trigger's own visible popup/container (or the
  trigger itself when it is an editable combobox input). The page-wide first
  `.select2-search__field` is never used, so text is never sent to another
  dropdown. Generic fallback is still restricted to the trigger's own visible
  popup/container.
- When the own dropdown contains a search input and `option` is given, the
  option text is entered there (Playwright `fill`, native value setter +
  `input`/`change` events, or sequential typing as fallbacks), the driver
  waits for the own option list to refresh, then matches and clicks inside the
  same scope. When there is no search input and the list is long, the driver
  scrolls the own option container step by step, collecting visible options
  until the target appears or the boundary is reached.
- `index` collects visible options in the active scope; if fewer than
  `index + 1` visible options exist, the action fails with a clear
  out-of-range error.
- Select2 and common custom comboboxes are supported: when the trigger belongs
  to `.select2-container` / `.select2-selection` (or is a `role=combobox`
  control), `choose` resolves options and search input inside the trigger's
  own dropdown scope and, when `option` is given, searches there before
  matching options. Text matching is case-insensitive substring matching by
  default (or exact matching when `exact=true`); `.select2-results__option`
  entries are included only from the trigger's own dropdown container. Decorative Select2
  spans are not exposed as separate inputs in snapshots, and the combobox
  descriptor keeps its label name and current selected text.
- When no option matches, the error message lists only real candidates from
  the trigger's own dropdown scope (capped at 10), or reports
  `未检测到可见选项（下拉可能未展开或页面没有可选项）` when the scope is empty
  or no options are found, so the model can correct its choice without blind
  retries. Candidates from other dropdowns are never included. Native
  `<select>` fallback errors also include the real option labels.
- Success returns the selected text (for example `已选择：上海`) in the step
  result. Missing options time out with a clear error. If `choose` targets a
  native `<select>`, the driver safely falls back to native option selection
  (exact/substring visible-text matching or `index`); when no option matches it
  returns a clear error naming the native `<select>` and suggesting the
  `select` action. The native `select` action is unchanged for standard
  `<select>` elements.

### `date` (date and date-time components)

```json
{"action": "date", "ref": "e12", "value": "2026-12-24"}
{"action": "date", "ref": "e13", "value": "2026-12-24T10:30"}
```

- Validation: `value` must be `YYYY-MM-DD` or `YYYY-MM-DDTHH:mm` and a real
  calendar date/time; `ref` must be non-empty.
- Native `input[type=date]` / `input[type=datetime-local]`: filled with
  Playwright `fill` and verified via `input_value`. Native `date` inputs
  accept only `YYYY-MM-DD`; `datetime-local` accepts `YYYY-MM-DDTHH:mm`
  (date-only values are normalized to `T00:00`).
- Editable text inputs (not `readonly` / `disabled`): the driver reads
  `placeholder`, `pattern`, `maxlength`, `aria-label`, `onchange`, `onblur`,
  `oninput`, and `title` attribute strings and extracts generic date format
  tokens (`yyyy`/`yy`, `mm`/`m`, `dd`/`d`) with `/`, `-`, `.`, or Chinese
  separators; no function name or site-specific class is matched. When a
  format is recognized (event-handler attributes first, then `pattern`,
  `placeholder`, `aria-label`), the target date is formatted accordingly (for
  example `MM/dd/yyyy` → `12/19/2026`) and written with the native value setter
  plus `input`, `change`, and `blur`/`Tab` events so page `onchange` handlers
  and synchronized hidden day/month/year fields update; the input value is
  re-read and verified. When no format is recognized, the existing fallback is
  kept: click, clear/fill `YYYY-MM-DD`, optionally fall back to typing and
  `Tab`, and verify `input_value`. If a controlled component resets the value,
  a clear error reports expected vs. actual values.
- Custom or read-only date pickers (or trigger buttons): click the target to
  open the panel, then find the date cell by:
  1. exact/contains attributes `[data-date]`, `[data-value]`, `[aria-label]`,
     `[title]` for the full `YYYY-MM-DD` value;
  2. fallback day-text matching in the visible date panel (visible, enabled
     cells whose text equals the day such as `24`, `12月24日`, or the full
     date), skipping headers, month/year labels, disabled cells, and the
     trigger itself.
  After clicking, the driver verifies the input value and/or visible trigger
  or page text, and returns `已设置日期：...` on success.
- Limitation: month/year navigation is not automatic. If the target date is
  not in the currently visible month, click the previous/next-month button
  first and then run `date` (or `click` the day cell manually). Not-found
  errors include the target date and this hint.
- `fill` on native date inputs keeps its existing behavior; `date` adds
  validation, custom panel support, and verification.

## Navigation Actions

| Action | Fields | Description |
|---|---|---|
| `navigate` | `url` | Open URL |
| `history` | `direction=back\|forward` | Browser history |
| `reload` | — | Reload page |
| `tabs` | `operation=list\|new\|switch\|close`, `index`, `url` | Manage tabs |

## Viewport Action

| Action | Fields | Description |
|---|---|---|
| `viewport` | `width` (>0), `height` (>0) | Resize the current page viewport |

`viewport` calls `page.set_viewport_size`, updates the driver's recorded
viewport (used by `click_xy`, `drag_xy`, and snapshot metadata), and is
reflected in subsequent snapshots and reports. Initial dimensions come from
`BROWSER_VIEWPORT_WIDTH` / `BROWSER_VIEWPORT_HEIGHT` (default `1280x800`).

## Scroll Action

| Action | Fields | Description |
|---|---|---|
| `scroll` | `direction=up\|down\|left\|right`, `ref`, `to=top\|bottom\|element`, `delta_x=0`, `delta_y=0` | Scroll page or container |

`to="top"` / `to="bottom"` scroll the main viewport scrollable container (or the
scrollable container inside the topmost dialog when one is open) and also
support document scrolling when no element is provided. `direction` with deltas
scrolls the topmost dialog's inner scrollable container first, then the main
viewport scrollable container (sorted by viewport intersection area), and only
falls back to mouse wheel at the viewport center when no scrollable container
exists. The unambiguous aliases `direction="bottom"`/`"top"` and
`direction="to"` with `to="bottom"`/`"top"` are normalized to
`direction=down|up` plus `to=bottom|top`. When a standard semantic dialog has
no scrollable container inside, the action returns an explicit "no scrollable
container inside dialog" hint without scrolling the background page; when a
geometric-fallback-only candidate has no scrollable container inside, the
action continues with the existing viewport-container, document, and
viewport-center wheel fallback chain.

When `ref` is provided, the target element itself or its nearest scrollable
ancestor (up to its frame/document) is scrolled; if none is scrollable, the
action returns an explicit failure message. Scroll results report whether the
scroll position actually changed and a clear hint when the container is already
at the boundary; consecutive ineffective scrolls on the same target/page add a
light hint after 2 attempts and a strong hint after 3, and further same-direction
ineffective scrolls are treated as repeated actions. Snapshot elements that are
scrollable containers are rendered with a `|SCROLL|` marker and their scroll
position summary. Dialog detection uses standard semantics (`dialog[open]`,
`role=dialog`, `role=alertdialog`, `aria-modal=true`) plus generic geometry
placement, without site- or class-specific selectors. The geometry fallback
excludes elements inside `header`, `nav`, `footer`, `[role="banner"]`,
`[role="navigation"]`, and `[role="contentinfo"]` as well as narrow top/bottom
navigation or toolbar bars; a candidate must cover the viewport center, or
contain form input controls while not being a full-page container.

## Wait Action

| Action | Fields | Description |
|---|---|---|
| `wait` | `kind=seconds\|element_visible\|element_hidden\|text\|url\|network_idle\|response`, `seconds=1`, `ref`, `value`, `timeout_ms=5000`, `status`, `method` | Wait for time or condition |

`wait(kind="response")` matches URLs by substring or simple `*` wildcard.
`value` is required and specifies the URL pattern; optional `status` and
`method` must both match. It first checks recent completed responses in the
ring buffer (200 entries) and then polls for new responses until `timeout_ms`.
On timeout, the error includes the method/status of observed matching URLs.
For `wait(kind="seconds")`, a numeric `value` without `seconds` is normalized
to `seconds`.

## Read Action

| Action | Fields | Description |
|---|---|---|
| `read` | `kind=text\|value\|attribute\|title\|url\|count\|alerts\|table\|downloads\|native_dialogs\|responses\|frame`, `ref`, `attribute`, `frame_index` | Read page or element information |

Notes:

- `kind="text"` without `ref` reads the visible dialog if present, otherwise the
  page body, up to 10,000 characters. When `frame_index` is omitted, visible
  child frames also contribute a text summary appended as `[frame=N] <text>`
  (each frame truncated to 2,000 characters, total appended text capped at
  4,000 characters); hidden, cross-origin, or failed frames are skipped without
  affecting the main text. Specifying `frame_index=N` returns only that frame.
- `frame_index` selects an iframe and matches the Playwright `page.frames`
  index semantics. Out-of-range `frame_index` values raise `not_found` errors
  stating the total frame count, valid index range, and a refresh/retry hint
  instead of falling back to the main frame. Element operations whose snapshot
  `frame_index` no longer exists likewise raise a clear error asking to refresh
  the snapshot.
- `kind="frame"` returns JSON frame metadata (`frame_index`,
  `parent_frame_index`, `depth`, `name`, `id`, `src`, `srcdoc`, `url`, `bbox`);
  with `frame_index` it returns that single frame, otherwise all frames. Snapshot
  prompts show a truncated `srcdoc` summary, while `read(kind="frame")` returns
  the full value.
- `kind="attribute"` with `frame_index` and no `ref` reads an attribute from the
  iframe element itself, for example
  `{"action": "read", "kind": "attribute", "frame_index": 1, "attribute": "name"}`
  (`name`, `id`, `src`, `srcdoc`).
- When the page has child frames, the prompt lists iframe metadata before the
  element list and marks iframe elements with `(frame=N)`. Normal pages without
  child frames keep the same prompt length.
- `kind="table"` reads HTML tables, ARIA tables/grids, and OrangeHRM-style tables.
- `kind="downloads"` returns a JSON array of download metadata (filename, path,
  suggested filename, source URL, size, duration, timestamp).
- `kind="native_dialogs"` returns a JSON array of handled dialog events.
- `kind="responses"` returns a JSON array of the most recent 50 response or
  failed-request records from the ring buffer.
- `kind="value"` on non-input elements (for example a Select2 or ARIA
  `combobox`/`textbox` span) falls back to the selected text, `textContent`, an
  inner input value, or ARIA values instead of raising a Playwright
  `input_value` error.
- `kind="attribute"` requires `attribute`; omitting it returns a clear error
  with an example (`{"action": "read", "kind": "attribute", "ref": "e1",
  "attribute": "id"}`).

## Assert Action

```json
{"action": "assert", "kind": "url_contains", "value": "/dashboard"}
```

Kinds: `visible`, `hidden`, `text_contains`, `text_equals`, `text_not_contains`,
`value_equals`, `value_contains`, `checked`, `enabled`, `url_contains`,
`url_equals`, `url_not_contains`, `title_contains`, `title_equals`, `count`,
`attribute_equals`, `attribute_contains`, `alert_contains`, `alert_absent`,
`no_error_alert`, `page_text_contains`, `page_text_not_contains`,
`download_exists`, `response_status`, `dialog_message_contains`.

Fields: `ref`, `value`, `attribute`, `checked`, `expected`.

Additional assertion notes:

- `download_exists`: `value` matches a downloaded filename, full path, or path
  basename; empty `value` checks that at least one download happened.
- `response_status`: `value` is the URL substring/wildcard pattern and
  `expected` is the status code; checks the most recent matching response and
  fails when no matching response exists.
- `dialog_message_contains`: checks the most recent native dialog message;
  fails when no dialog has been recorded.

## Session State Actions

| Action | Fields | Description |
|---|---|---|
| `storage` | `scope=local\|session`, `operation=get\|set\|remove\|clear`, `key`, `value` | Read or modify Web Storage via page evaluation (does not require `ALLOW_EVAL_JS`) |
| `cookie` | `operation=list\|set\|delete\|clear`, `name`, `value`, `url`, `domain`, `path` | Read or manage context cookies |
| `clipboard` | `operation=read\|write`, `text` | Read or write the system clipboard via `navigator.clipboard` (does not require `ALLOW_EVAL_JS`) |

Validation and notes:

- `storage`: `get`/`remove` require a non-empty `key`; `set` requires a
  non-empty `key` and `value`; `clear` takes no key. Missing `get` values
  return an empty string.
- `cookie set`: requires `name` and `value`. Provide `url`, or `domain`
  (with `path`, default `/`). If both are omitted, the current page URL is
  used.
- `cookie delete`: requires `name` and either `url` or `domain`.
- `cookie list`/`clear` operate on the browser context. List summaries mask
  cookie values as `***`; cookie values are never written to logs.
- `clipboard`: `write` requires `text`; `read` must not include `text`
  (rejected by schema validation). The current page must have a real
  `http`/`https` origin — `about:blank`, `data:`, and `file:` pages fail with a
  clear `ActionError`.
- In Chromium, clipboard permissions (`clipboard-read` / `clipboard-write`)
  are granted on demand for the current origin via
  `context.grant_permissions([...], origin=origin)` without modifying other
  permissions. Read returns the clipboard text; write returns a success
  message. Permission denial, unsupported `navigator.clipboard`, and missing
  pages are converted into clear `ActionError`s. Some OS/headless
  environments may still block system clipboard access even with browser
  permission; clipboard write content is masked in older-step transcript
  compaction.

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
| `finish` | `status=success\|failed`, `summary` | End the task; `success` is verified first |
| `request_human` | `message` | Pause for human takeover |

`finish(success)` is checked by an independent model using the goal, trace, and
final page evidence (including frame metadata and per-frame text/table reads).
The trace evidence is provided in two sections. First, a full action index lists
every executed step in order with its action name, target ref/text/value
(`batch` sub-actions expanded), status, and a brief result summary (about 120
characters per normal action). Second, detailed evidence keeps fuller results
for key steps classified only by action type and status (`read`, `assert`,
error, recovery, and the trailing steps); `read` results keep head and tail
when truncated. The action index and detailed evidence have separate budgets
(about 20,000 and 30,000 characters, about 50,000 total); when over budget the
summaries are compressed first without dropping action-index lines, and
omission markers with the total step count show what detailed evidence is not
displayed. The check prompt explains that actions present in the index still
count as executed, that successful actions must be supported by subsequent
reads/final page/frame state, that frame reads are evidence equal to main page
text, and that the summary alone is never sufficient. Insufficient evidence
produces a `finish_check` step and the agent continues. The completion check
runs outside the per-step timeout with its own timeout
(`ARTEMIS_WEB_FINISH_CHECK_TIMEOUT_SECONDS`, still bounded by remaining task
time); timeout/network failures retry once, then record an infrastructure
`finish_check` error step, allow another `finish` retry, and end with
`finish_check_unavailable` after 2 consecutive infrastructure failures.
