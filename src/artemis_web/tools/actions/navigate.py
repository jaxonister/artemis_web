"""导航动作。"""

from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ElementDescriptor
from artemis_web.tools.base import BaseAction


class NavigateTool(BaseAction):
    """导航到指定 URL。"""

    action_name = "navigate"

    def __init__(self, *, url: str, reason: str = "") -> None:
        super().__init__(ref="", reason=reason)
        self.url = url

    async def execute(
        self,
        *,
        driver: PlaywrightDriver,
        element: ElementDescriptor | None,
    ) -> None:
        await driver.navigate(self.url)
