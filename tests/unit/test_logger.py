"""日志模块单元测试。"""

import asyncio
from pathlib import Path

from artemis_web.utils.logger import get_logger, setup_logger


def test_logger_writes_daily_file(tmp_path: Path) -> None:
    """日志应输出到按天命名的文件。"""
    setup_logger(log_dir=tmp_path, level="INFO")
    logger = get_logger("test")
    logger.info("hello")

    async def _flush() -> None:
        await logger.complete()

    asyncio.run(_flush())
    files = list(tmp_path.glob("artemis_web_*.log"))
    assert files
    assert "hello" in files[0].read_text(encoding="utf-8")
