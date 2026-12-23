# 项目结构

[English](../../development/project-structure.md) | 简体中文

[返回文档首页](../README.md)

```text
artemis_web/
├── .github/workflows/release.yml   # Tag 触发自动打包与发布
├── .env.example                    # 配置模板
├── LICENSE                         # MITNC-1.0 许可证
├── README.md                       # 英文 README
├── README.zh-CN.md                 # 中文 README
├── pyproject.toml                  # 打包、依赖与 pytest 配置
├── docs/                           # 英文文档
├── filters/                        # 自定义 JS 提取器与示例
├── src/artemis_web/
│   ├── __init__.py
│   ├── constants.py                # 错误类型与任务状态
│   ├── config/                     # 配置、常量、路径
│   ├── utils/                      # 日志
│   ├── drivers/                    # 驱动抽象与 Playwright 实现
│   ├── perception/                 # 提取、定位、反爬、OCR
│   ├── tools/                      # 动作工具封装
│   ├── llm/                        # 客户端、Schema、解析、提示词、假模型
│   ├── memory/                     # 步骤记录、任务记忆、历史压缩
│   ├── agents/flash/               # Flash 循环、上下文、完成校验
│   ├── trace/                      # trace 存储、记录、回放
│   ├── reporting/                  # 报告构建、标签、模板
│   ├── codegen/                    # pytest 代码生成
│   ├── runtime/                    # 任务注册表、会话、人机协同
│   ├── mcp/                        # MCP Server 与工具
│   └── cli/                        # Typer CLI
└── tests/
    ├── fixtures/                   # 本地演示站点
    ├── unit/                       # 单元测试
    └── integration/                # 集成测试与真实站点测试
```

## 运行时目录

以下目录运行时生成，已被 `.gitignore` 忽略：

- `traces/`：任务 trace、报告、截图、录屏
- `logs/`：按天轮转日志
- `build/`、`dist/`、`*.egg-info/`：构建产物
