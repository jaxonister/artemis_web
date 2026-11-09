"""滚动动作。"""

from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ElementDescriptor
from artemis_web.tools.base import BaseAction


class ScrollTool(BaseAction):
    """滚动页面或容器。"""

    action_name = "scroll"

    def __init__(
        self,
        *,
        direction: str = "down",
        ref: str = "",
        reason: str = "",
    ) -> None:
        super().__init__(ref=ref, reason=reason)
        self.direction = direction

    async def execute(
        self,
        *,
        driver: PlaywrightDriver,
        element: ElementDescriptor | None,
    ) -> None:
        await driver.scroll(self.direction, element=element)
