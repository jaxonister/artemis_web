# 贡献指南

[English](../../development/contributing.md) | 简体中文

[返回文档首页](../README.md)

另见根目录 [CONTRIBUTING.md](../../../CONTRIBUTING.md)。

## 开发环境

```bash
git clone <repository-url>
cd artemis_web
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
artemis-web install-browser
cp .env.example .env
```

## 工作流程

1. 较大改动先通过 Issue 讨论。
2. 创建聚焦的分支。
3. 为新行为补充或更新测试。
4. 运行离线测试。
5. 用户可见行为变化时同步更新文档。
6. 提交 Pull Request，说明改动与测试结果。

## 编码规范

- 遵循现有架构与模块边界。
- 使用绝对路径导入，禁止相对导入。
- 参数、返回值与属性声明类型。
- 结构化数据优先使用 Pydantic。
- 常量、枚举与配置集中维护。
- 业务日志禁止使用 `print()`，使用项目日志入口。

## Commit 信息

使用简体中文，格式：

```text
类型: 描述
```

常用类型：`feat`、`fix`、`docs`、`test`、`refactor`、`chore`。

## 文档

- 用户可见变化同步更新 `README.md` 与 `README.zh-CN.md`。
- 同步更新 `docs/` 与 `docs/zh-CN/` 对应文档。
- 不写入个人路径、真实凭据或内部过程文档。

## Pull Request 检查清单

- [ ] 已补充或更新测试
- [ ] 离线测试通过，或已说明未执行的测试
- [ ] 已更新文档
- [ ] 未提交密钥、`.env`、日志或 trace
- [ ] Commit 信息符合规范
