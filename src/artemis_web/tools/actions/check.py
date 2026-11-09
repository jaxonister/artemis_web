"""勾选动作。"""

from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ElementDescriptor
from artemis_web.tools.base import BaseAction


class CheckTool(BaseAction):
    """勾选或取消勾选。"""

    action_name = "check"

    def __init__(
        self,
        *,
        ref: str,
        checked: bool,
        reason: str = "",
    ) -> None:
        super().__init__(ref=ref, reason=reason)
        self.checked = checked

    async def execute(
        self,
        *,
        driver: PlaywrightDriver,
        element: ElementDescriptor | None,
    ) -> None:
        if element is None:
            raise ValueError("勾选动作缺少目标元素")
        await driver.check(element, checked=self.checked)
