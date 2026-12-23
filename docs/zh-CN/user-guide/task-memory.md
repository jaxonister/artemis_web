# 任务记忆

[English](../../user-guide/task-memory.md) | 简体中文

[返回文档首页](../README.md)

任务记忆用于避免智能体在长任务中忘记已填字段或重复无效操作。

## 记录内容

`TaskMemory` 按页面 URL、frame 序号和语义字段标识（test_id、label、
placeholder 或 XPath）记录字段状态：

| 状态 | 含义 |
|---|---|
| `pending` | 已提交写入，等待确认 |
| `verified` | 下一步快照或 `read(kind="value")` 确认有值 |
| `masked` | 敏感字段已填，值隐藏为 `***` |
| `not_persisted` | 写入返回成功，但字段仍为空 |
| `cleared` | 已填字段在页面上被清空 |

## 提示词注入

提示词中包含 `<task_memory>` 区块：

- 当前页面已填字段、确认值与步骤
- 等待确认的写入
- 未生效尝试
- 最近模型进度笔记（标记为未验证）

任务记忆仅作参考；与当前元素列表或 `read` 结果冲突时，以当前页面为准。

## 元素值展示

input、textarea、select 元素有非空值时，在元素列表中显示 `value="..."`。
密码字段及名称含密码、token、secret、验证码、校验码的字段显示 `value="***"`。

## 重复填写防护

顶层 `fill`、`type`、`select`、`check` 命中 `verified` 字段且目标值相同时，
自动跳过并返回：

```text
已跳过重复填写：字段“需求名称”当前已是目标值，无需再次 fill（第 2 步已确认）
```

`fill(submit=true)` 永不跳过。写入不同值允许执行，视为修改。敏感字段不保存
明文，也不参与同值跳过比较。

## 未生效尝试

写入后下一步快照字段仍为空时，记录尝试值、实际值与原因；提示词会提醒模型
不要重复同样无效方式，并建议换交互方式后用 `read(kind="value")` 确认。

## 可选 `memory` 字段

任意动作可附带顶层可选 `memory` 字符串：

```json
{
  "action": "fill",
  "ref": "e1",
  "text": "admin",
  "memory": "已填写用户名 admin，尚未提交"
}
```

内容写入 `StepRecord.memory`，并作为未验证进度笔记注入提示词。不要在 `memory`
中写入密码、密钥或未确认的推测。

## 历史压缩

较早步骤摘要保留动作、目标角色/名称、关键参数（如填写值）、结果消息与
`memory`；密码值脱敏。

## 配置

```dotenv
ARTEMIS_WEB_TASK_MEMORY=true
```

设为 `false` 可关闭提示词注入、字段记录和重复填写跳过。
