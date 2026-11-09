"""驱动工厂。"""

from artemis_web.config.settings import Settings
from artemis_web.drivers.playwright_driver import PlaywrightDriver


def create_driver(*, settings: Settings) -> PlaywrightDriver:
    """根据配置创建 Playwright 驱动。

    :param settings: 运行时配置。
    :return: 尚未启动的 Playwright 驱动实例。
    """
    return PlaywrightDriver(
        engine=settings.BROWSER_ENGINE,
        headless=settings.BROWSER_HEADLESS,
        timeout_ms=settings.BROWSER_TIMEOUT_MS,
        filter_js=settings.ARTEMIS_WEB_ELEMENT_FILTER_JS,
        filter_timeout_ms=settings.ARTEMIS_WEB_ELEMENT_FILTER_TIMEOUT_MS,
    )
