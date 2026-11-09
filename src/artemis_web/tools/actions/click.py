"""点击动作。"""

from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ElementDescriptor
from artemis_web.tools.base import BaseAction


class ClickTool(BaseAction):
    """点击指定元素。"""

    action_name = "click"

    def __init__(
        self,
        *,
        ref: str,
        reason: str = "",
        force: bool = False,
    ) -> None:
        super().__init__(ref=ref, reason=reason)
        self.force = force

    async def execute(
        self,
        *,
        driver: PlaywrightDriver,
        element: ElementDescriptor | None,
    ) -> None:
        if element is None:
            raise ValueError("点击动作缺少目标元素")
        await driver.click(element, force=self.force)
