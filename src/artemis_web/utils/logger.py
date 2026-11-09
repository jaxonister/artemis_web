"""统一日志入口。

业务代码必须通过本模块获取 logger，禁止直接使用 print 或原生 logging。
"""

import sys
from pathlib import Path

from loguru import logger as _logger
from loguru._logger import Logger

_LOG_FORMAT = (
    "{time:YYYY-MM-DD HH:mm:ss.SSS} | {level:<8} | "
    "{extra[logger_name]}:{line} | {message}"
)

_configured_log_dir: Path | None = None
_configured_level: str | None = None


def setup_logger(*, log_dir: Path, level: str = "INFO") -> None:
    """初始化日志输出。

    :param log_dir: 日志文件目录。
    :param level: 日志级别。
    """
    global _configured_log_dir, _configured_level

    resolved_dir = Path(log_dir).expanduser().resolve()
    if (
        _configured_log_dir == resolved_dir
        and _configured_level == level
    ):
        return

    _logger.remove()
    _logger.configure(extra={"logger_name": "artemis_web"})
    _logger.add(
        sys.stderr,
        level=level,
        format=_LOG_FORMAT,
        backtrace=False,
        diagnose=False,
    )
    resolved_dir.mkdir(parents=True, exist_ok=True)
    _logger.add(
        resolved_dir / "artemis_web_{time:YYYY-MM-DD}.log",
        level=level,
        format=_LOG_FORMAT,
        rotation="00:00",
        retention="30 days",
        encoding="utf-8",
        enqueue=True,
        backtrace=False,
        diagnose=False,
    )
    _configured_log_dir = resolved_dir
    _configured_level = level


def get_logger(name: str) -> Logger:
    """获取带模块名的 logger。

    :param name: 模块名称。
    :return: 绑定模块名的 loguru Logger。
    """
    return _logger.bind(logger_name=name)
