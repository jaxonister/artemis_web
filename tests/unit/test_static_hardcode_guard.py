"""运行时源码站点硬编码静态守卫测试。"""

import re
from pathlib import Path

SRC_ROOT = Path(__file__).parents[2] / "src" / "artemis_web"

BANNED_PATTERNS = (
    r"moodle",
    r"dolibarr",
    r"suitecrm",
    r"\bsnipe(?:it)?\b",
    r"oxd-",
    r"modal-outer-container",
    r"modal-middle-container",
    r"modal-inner-container",
    r"login-modal",
    r"blockedlog",
    r"modal-container",
    r"modal-body",
    r"dpchange\w*",
    r"datepaiment",
)


def _runtime_files() -> list[Path]:
    """列出运行时源码目录下的文本文件。"""
    return [
        path
        for path in SRC_ROOT.rglob("*")
        if path.is_file()
        and path.suffix
        in {".py", ".js", ".html", ".j2", ".json", ".css", ".txt"}
    ]


def test_runtime_src_has_no_site_specific_hardcode() -> None:
    """src/artemis_web 运行时代码不得出现测试站点名或站点特定类名。"""
    pattern = re.compile("|".join(BANNED_PATTERNS), re.IGNORECASE)
    violations: list[str] = []
    for path in _runtime_files():
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            text = path.read_text(encoding="utf-8", errors="ignore")
        for line_no, line in enumerate(text.splitlines(), start=1):
            match = pattern.search(line)
            if match:
                relative = path.relative_to(SRC_ROOT)
                violations.append(
                    f"{relative}:{line_no}: {match.group(0)}: {line.strip()}"
                )
    assert violations == []
