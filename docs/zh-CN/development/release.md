# 发布与打包

[English](../../development/release.md) | 简体中文

[返回文档首页](../README.md)

## 版本标签

推送匹配 `v*` 的标签触发发布流程：

```bash
git tag v0.1.0
git push origin v0.1.0
```

## GitHub Actions 工作流

`.github/workflows/release.yml` 在标签推送时执行：

1. 检出代码并安装 Python 3.11。
2. 安装 `build` 并运行 `python -m build`。
3. 将 `dist/*` 上传为 workflow artifact。
4. 创建 GitHub Release 并附加构建文件，或更新同一标签的已有 Release。

## 打包元数据

`pyproject.toml` 使用 PEP 639 许可证字段：

```toml
license = "LicenseRef-MITNC-1.0"
license-files = ["LICENSE"]
```

构建后端要求 `setuptools>=77`。

## 本地构建检查

```bash
pip wheel . --no-deps --no-build-isolation -w dist
```

安装 `build` 后也可以运行：

```bash
python -m build
```

## 发布检查清单

- [ ] 更新 `pyproject.toml` 版本号
- [ ] 更新 `CHANGELOG.md`
- [ ] 离线测试通过
- [ ] 文档已更新
- [ ] 已推送标签（`vX.Y.Z`）
- [ ] 已确认 GitHub Release 构建产物
