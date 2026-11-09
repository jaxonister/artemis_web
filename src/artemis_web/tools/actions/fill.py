"""填写动作。"""

from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ElementDescriptor
from artemis_web.tools.base import BaseAction


class FillTool(BaseAction):
    """向输入框填写文本。"""

    action_name = "fill"

    def __init__(
        self,
        *,
        ref: str,
        text: str,
        reason: str = "",
        submit: bool = False,
    ) -> None:
        super().__init__(ref=ref, reason=reason)
        self.text = text
        self.submit = submit

    async def execute(
        self,
        *,
        driver: PlaywrightDriver,
        element: ElementDescriptor | None,
    ) -> None:
        if element is None:
            raise ValueError("填写动作缺少目标元素")
        await driver.fill(element, self.text, submit=self.submit)
