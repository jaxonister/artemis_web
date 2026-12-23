# Release and Packaging

English | [简体中文](../zh-CN/development/release.md)

[Back to documentation index](../README.md)

## Version Tags

Releases are triggered by pushing a tag matching `v*`:

```bash
git tag v0.1.0
git push origin v0.1.0
```

## GitHub Actions Workflow

`.github/workflows/release.yml` runs on tag pushes:

1. Checks out the repository and sets up Python 3.11.
2. Installs `build` and runs `python -m build`.
3. Uploads `dist/*` as a workflow artifact.
4. Creates a GitHub Release with the built files, or updates an existing
   release for the same tag.

## Package Metadata

`pyproject.toml` uses PEP 639 license fields:

```toml
license = "LicenseRef-MITNC-1.0"
license-files = ["LICENSE"]
```

The build backend requires `setuptools>=77`.

## Local Build Check

```bash
pip wheel . --no-deps --no-build-isolation -w dist
```

Or, with `build` installed:

```bash
python -m build
```

## Release Checklist

- [ ] Version updated in `pyproject.toml`
- [ ] `CHANGELOG.md` updated
- [ ] Offline tests pass
- [ ] Documentation updated
- [ ] Tag pushed (`vX.Y.Z`)
- [ ] GitHub Release artifacts verified
