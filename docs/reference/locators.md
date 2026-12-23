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

## Multiple Matches

When a strategy matches more than one element:

1. Filter candidates by visibility; if exactly one is visible, use it.
2. Otherwise disambiguate with the element's unique `css_path` or `xpath`.
3. If still ambiguous, raise `ambiguous`.

Name matching checks `aria-label`, visible text, and `placeholder`.

## iframe Support

Elements extracted from iframes carry `frame_index`. The driver resolves the
matching Playwright `Frame` and executes the locator inside it. For page text
reads inside an iframe, use:

```json
{"action": "read", "kind": "text", "frame_index": 1}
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
  click returns `covered`.
