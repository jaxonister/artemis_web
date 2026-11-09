"""按键动作。"""

from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ElementDescriptor
from artemis_web.tools.base import BaseAction


class PressKeyTool(BaseAction):
    """按下键盘按键。"""

    action_name = "press_key"

    def __init__(
        self,
        *,
        key: str,
        ref: str = "",
        reason: str = "",
    ) -> None:
        super().__init__(ref=ref, reason=reason)
        self.key = key

    async def execute(
        self,
        *,
        driver: PlaywrightDriver,
        element: ElementDescriptor | None,
    ) -> None:
        await driver.press_key(self.key, element=element)
