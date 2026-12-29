"""浏览器驱动包。"""

from artemis_web.drivers.base import BaseWebDriver
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import (
    ActionError,
    BBox,
    ElementDescriptor,
    FrameDescriptor,
    PageSnapshot,
)

__all__ = [
    "ActionError",
    "BBox",
    "BaseWebDriver",
    "ElementDescriptor",
    "FrameDescriptor",
    "PageSnapshot",
    "PlaywrightDriver",
]
