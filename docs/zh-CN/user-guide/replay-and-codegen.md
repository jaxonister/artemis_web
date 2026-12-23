# 回放与测试代码生成

[English](../../user-guide/replay-and-codegen.md) | 简体中文

[返回文档首页](../README.md)

## 回放 Trace

```bash
artemis-web replay <task_id> [--headed]
```

回放按 `trace.json` 中记录的动作顺序执行，不调用模型；遇到第一个失败步骤即停止
并返回步骤号。

常见用途：

- 环境变化后重跑确定性路径
- 浏览器或代码升级后验证 trace
- 不消耗模型调用复现问题

## 生成 pytest 代码

```bash
artemis-web generate <task_id> \
  --output tests/generated/test_login.py --verify
```

参数：

- `--output PATH`：必填输出路径；不会覆盖已存在文件
- `--test-name NAME`：可选 pytest 函数名
- `--verify`：用 pytest 运行生成的测试

生成用例使用**同步** Playwright API，包含：

- 根据记录动作推导的元素定位
- 需要时的 iframe 前缀
- 语义重复命中时的 XPath 消歧
- 原生与自绘复选框处理
- 页面级断言与 `read(alerts)` 检查

`tests/generated/` 通过 `pyproject.toml` 的 `norecursedirs` 默认不参与全量 pytest
收集。

## 限制

代码生成适用于成功的确定性路径；依赖人工决策、验证码或未记录状态的路径，
生成后可能需要手动调整。
