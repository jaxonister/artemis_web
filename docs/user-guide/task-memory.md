# Task Memory

English | [简体中文](../zh-CN/user-guide/task-memory.md)

[Back to documentation index](../README.md)

Task memory prevents the agent from forgetting filled fields and repeating
ineffective actions during long tasks.

## What Is Tracked

`TaskMemory` records per-page field state keyed by page URL, frame index, and a
semantic field identifier (test id, label, placeholder, or XPath):

| Status | Meaning |
|---|---|
| `pending` | A write was submitted and waits for confirmation |
| `verified` | The next snapshot or `read(kind="value")` confirmed a value |
| `masked` | A sensitive field is filled; the value is hidden as `***` |
| `not_persisted` | A write returned success but the field remained empty |
| `cleared` | A previously filled field became empty on the page |

## Prompt Injection

The prompt includes a `<task_memory>` block containing:

- Filled fields on the current page with their confirmed values and steps
- Pending writes waiting for confirmation
- Failed attempts that did not persist
- Recent model progress notes (marked unverified)

The memory is a hint. If it conflicts with the current element list or a
`read` result, the current page wins.

## Element Values

Input, textarea, and select elements with a non-empty value display
`value="..."` in the element list. Password fields and fields whose names
contain password, token, secret, CAPTCHA, or verification-code markers display
`value="***"`.

## Duplicate Fill Protection

A top-level `fill`, `type`, `select`, or `check` targeting a `verified` field
with the same target value is skipped automatically and returns a message such
as:

```text
已跳过重复填写：字段“需求名称”当前已是目标值，无需再次 fill（第 2 步已确认）
```

`fill(submit=true)` is never skipped. Writing a different value is allowed and
treated as an edit. Sensitive fields do not store plaintext and are not
compared for duplicate skipping.

## Failed Attempts

If a field remains empty in the next snapshot after a write, the attempt is
recorded with the attempted value, actual value, and reason. The prompt warns
the agent not to repeat the same ineffective method and suggests trying a
different interaction and confirming with `read(kind="value")`.

## Optional `memory` Field

Any action may include an optional top-level `memory` string:

```json
{
  "action": "fill",
  "ref": "e1",
  "text": "admin",
  "memory": "已填写用户名 admin，尚未提交"
}
```

The note is stored in `StepRecord.memory` and injected as an unverified progress
note. Do not put credentials or speculative claims in `memory`.

## History Compaction

Older step summaries keep the action, target role/name, key parameters (such as
filled values), result message, and `memory`. Password values are masked.

## Configuration

```dotenv
ARTEMIS_WEB_TASK_MEMORY=true
```

Set to `false` to disable prompt injection, field tracking, and duplicate-fill
skipping.
