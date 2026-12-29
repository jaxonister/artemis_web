# Locators

English | [简体中文](../zh-CN/reference/locators.md)

[Back to documentation index](../README.md)

## Resolution Order

Each element descriptor carries a `ref` and semantic fields. Locators are tried
in this order:

1. `test_id`
2. `role` + exact `name`
3. `role` + partial `name`
4. `label`
5. `placeholder`
6. `text` (or `name`)
7. `css_path`
8. `xpath`

Resolution happens inside the element's frame (`frame_index`).

When a descriptor carries `css_path` or `xpath`, the driver first tries that
snapshot path: if it resolves to exactly one visible, enabled node whose
tag/type, name and snapshot identity match the descriptor, it is used directly.
If the path is missing, changed, or not unique, resolution falls back to the
normal order above and keeps the original error behavior.

## Multiple Matches

When a strategy matches more than one element:

1. Filter candidates by visibility; if exactly one is visible, use it.
2. Otherwise disambiguate with the element's unique `css_path` or `xpath`. The
   selector must resolve to one visible element whose tag/type matches the
   descriptor and whose name matches.
3. If disambiguation fails, record the ambiguity and continue with the remaining
   strategies (`label`, `placeholder`, `text`, `css`, `xpath`, and so on).
4. Only when every strategy fails to produce a unique visible match does
   resolution raise `ambiguous`; the error message lists each ambiguous
   strategy and its hit count.

When the descriptor carries `css_path` or `xpath`, every strategy's matched
candidate must point to the same DOM node as the snapshot selector, even when
the strategy yields `count == 1` and the element is visible. The comparison is
performed inside the element's own frame (the candidate is compared with the
node resolved by `document.evaluate(xpath, ...)` or the CSS selector there);
a mismatched candidate is discarded and resolution continues with the
remaining strategies. Descriptors without `css_path`/`xpath` keep the previous
behavior. The identity check only runs once a single candidate is determined,
so it adds no per-candidate overhead for multi-match strategies.

Name matching checks associated labels (`el.labels` / `label[for]`),
`aria-label`, `aria-labelledby`, visible text (non-form controls), `placeholder`,
and `title`; when the page exposes no readable name, `element.label` is used as
a fallback, and a selector is accepted only if tag/type also match. `css` and
`xpath` fallbacks that resolve to a different tag/type than the descriptor are
ignored so stale selectors cannot target another kind of element.

## Element Naming and Control Representation

- For `input`/`textarea`/`select` without an accessible name, the extractor
  falls back in order: `aria-label` → associated label / `aria-labelledby` →
  `placeholder` → `title` → `name` attribute → `id` attribute. Existing labels
  are never overwritten; for example an unlabeled SuiteCRM input with
  `name="total_amt"` appears as `total_amt`.
- For a `<label>` wrapping or associated with a checkbox/radio/switch, the
  extractor exposes the label as a single actionable control when the native
  control is hidden and skips decorative inner spans; visible native
  checkboxes/radios remain exposed directly.
- Select2 containers expose the actionable `.select2-selection` combobox with
  its associated label name and current selected text in `value`; decorative
  `.select2-selection__rendered` / arrow spans are skipped, while a visible
  `.select2-search__field` remains available for typing.

## iframe Support

Elements extracted from iframes carry `frame_index` (matching the
`page.frames` index). The driver resolves the matching Playwright `Frame` and
executes the locator inside it; if the snapshot `frame_index` no longer exists
(for example an iframe was removed or reloaded), element actions fail with a
clear error asking to refresh the snapshot rather than falling back to the main
frame. Internal tolerant helpers such as coordinate frame offsets keep their
fallback behavior. Snapshot `frames` metadata records parent/child
relationships, nesting depth, `name`, `id`, `src`, truncated `srcdoc`, `url`,
and `bbox`. For page text reads inside an iframe, use:

```json
{"action": "read", "kind": "text", "frame_index": 1}
```

Frame metadata and iframe attributes can be read with:

```json
{"action": "read", "kind": "frame", "frame_index": 1}
{"action": "read", "kind": "attribute", "frame_index": 1, "attribute": "src"}
```

## Coordinate Fallback

Coordinate fallback is disabled by default. It is allowed only for elements with
`allows_coordinate_fallback=true` (currently canvas elements), and the click
checks `document.elementFromPoint` before clicking. `fill` never uses coordinate
fallback.

## ref Lifecycle

- `ref` is a snapshot-scoped identifier.
- Refs are reused across snapshots by element identity, including locators,
  role, and name, so carousel/ad changes do not renumber the whole page.
- If a ref is missing from the current snapshot, the action returns `stale_ref`.
- If a snapshot element is not visible, actions return `not_visible`; a covered
  click tries the nearest label/associated control and native/force fallbacks
  before returning `covered`. Repeated `covered` on the same target adds
  explicit alternatives (label/control, `force=true`, `click_xy`).
