"""下拉选择动作。"""

from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ElementDescriptor
from artemis_web.tools.base import BaseAction


class SelectTool(BaseAction):
    """选择下拉选项。"""

    action_name = "select"

    def __init__(
        self,
        *,
        ref: str,
        value: str,
        reason: str = "",
    ) -> None:
        super().__init__(ref=ref, reason=reason)
        self.value = value

    async def execute(
        self,
        *,
        driver: PlaywrightDriver,
        element: ElementDescriptor | None,
    ) -> None:
        if element is None:
            raise ValueError("选择动作缺少目标元素")
        await driver.select(element, self.value)
