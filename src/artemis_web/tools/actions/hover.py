"""悬停动作。"""

from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ElementDescriptor
from artemis_web.tools.base import BaseAction


class HoverTool(BaseAction):
    """悬停指定元素。"""

    action_name = "hover"

    async def execute(
        self,
        *,
        driver: PlaywrightDriver,
        element: ElementDescriptor | None,
    ) -> None:
        if element is None:
            raise ValueError("悬停动作缺少目标元素")
        await driver.hover(element)
