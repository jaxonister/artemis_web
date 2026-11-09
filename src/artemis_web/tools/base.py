"""动作基类。"""

from abc import ABC, abstractmethod

from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ElementDescriptor


class BaseAction(ABC):
    """所有页面动作的统一接口。"""

    action_name: str = ""

    def __init__(self, *, ref: str = "", reason: str = "") -> None:
        self.ref = ref
        self.reason = reason

    @abstractmethod
    async def execute(
        self,
        *,
        driver: PlaywrightDriver,
        element: ElementDescriptor | None,
    ) -> None:
        """执行动作。

        :param driver: 浏览器驱动。
        :param element: 目标元素，导航等动作可为 None。
        """

    def describe(self) -> str:
        """返回动作的可读描述。"""
        return f"{self.action_name}(ref={self.ref})"
