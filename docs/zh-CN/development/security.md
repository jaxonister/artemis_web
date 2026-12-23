# 安全

[English](../../development/security.md) | 简体中文

[返回文档首页](../README.md)

另见根目录 [SECURITY.md](../../../SECURITY.md)。

## 密钥与配置

- API Key 只保存在 `.env` 或 MCP Server 的 `env` 块中。
- `.env` 已被 gitignore，禁止提交或粘贴到 Issue。
- `.env.example` 只包含占位符。
- 密钥泄露后应立即轮换。

## 产物中的敏感数据

trace、截图、DOM 快照、报告和录屏可能包含页面内容与表单值。请将 `traces/` 与
`logs/` 视为本地私有数据。

引擎在支持的场景下会对提示词与任务记忆中的密码/敏感字段脱敏，但截图与原始
trace 仍可能包含页面内容。分享产物前请先检查。

## 报告漏洞

不要在公开 Issue 中包含利用细节、凭据或私有数据。请通过仓库安全联系方式或
GitHub Security Advisory 私下报告。

## 支持版本

安全修复应用于默认开发分支上的最新发布版本。
