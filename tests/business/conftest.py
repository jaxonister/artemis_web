"""业务测试公共配置：运行开关、默认跳过逻辑与唯一后缀 fixture。"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest

BUSINESS_MARKER = "business"
RUN_BUSINESS_ENV = "RUN_BUSINESS_TESTS"


def _is_business_enabled(config: pytest.Config) -> bool:
    """判断是否显式开启业务测试。

    :param config: pytest 配置对象。
    :returns: ``--run-business`` 或环境变量 ``RUN_BUSINESS_TESTS=1`` 任一开启时为 ``True``。
    """
    return bool(config.getoption("--run-business")) or os.getenv(
        RUN_BUSINESS_ENV
    ) == "1"


def pytest_addoption(parser: pytest.Parser) -> None:
    """注册业务测试命令行开关。

    :param parser: pytest 参数解析器。
    """
    parser.addoption(
        "--run-business",
        action="store_true",
        default=False,
        help="运行外部站点自然语言业务任务（默认跳过）",
    )


def pytest_collection_modifyitems(
    config: pytest.Config,
    items: list[pytest.Item],
) -> None:
    """未开启业务测试开关时，为业务目录下的全部用例添加跳过标记。

    :param config: pytest 配置对象。
    :param items: 本次收集到的测试项列表。
    """
    if _is_business_enabled(config):
        return

    business_dir = (config.rootpath / "tests" / "business").resolve()
    skip_marker = pytest.mark.skip(
        reason=(
            "业务测试默认关闭：会调用真实模型并访问外部互联网站点，"
            "请使用 --run-business 或设置环境变量 RUN_BUSINESS_TESTS=1 后运行"
        )
    )
    for item in items:
        item_path = Path(str(item.path)).resolve()
        is_business_path = business_dir in item_path.parents
        if BUSINESS_MARKER in item.keywords or is_business_path:
            item.add_marker(skip_marker)


@pytest.fixture
def unique_suffix() -> str:
    """返回本次用例唯一的随机后缀，避免公共演示站数据冲突。

    :returns: 8 位十六进制随机字符串。
    """
    return uuid.uuid4().hex[:8]
