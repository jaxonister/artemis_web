"""浏览器驱动抽象接口。"""

from abc import ABC, abstractmethod
from typing import Any

from artemis_web.drivers.types import ElementDescriptor, PageSnapshot


class BaseWebDriver(ABC):
    """所有浏览器驱动的统一契约。"""

    @property
    @abstractmethod
    def page(self) -> Any:
        """返回当前活动页面对象。"""

    @property
    @abstractmethod
    def context(self) -> Any:
        """返回当前浏览器上下文。"""

    @property
    @abstractmethod
    def current_url(self) -> str:
        """返回当前页面 URL。"""

    @abstractmethod
    async def launch(self) -> None:
        """启动浏览器并建立上下文。"""

    @abstractmethod
    async def close(self) -> None:
        """关闭浏览器并释放资源。"""

    @abstractmethod
    async def navigate(self, url: str) -> None:
        """导航到指定 URL。"""

    @abstractmethod
    async def snapshot(self, *, screenshot: bool = False) -> PageSnapshot:
        """采集当前页面快照。"""

    @abstractmethod
    async def click(
        self,
        element: ElementDescriptor,
        *,
        force: bool = False,
    ) -> str | None:
        """点击元素；可返回附加说明。"""

    @abstractmethod
    async def fill(
        self,
        element: ElementDescriptor,
        text: str,
        *,
        submit: bool = False,
    ) -> None:
        """向输入框填入文本。"""

    @abstractmethod
    async def select(self, element: ElementDescriptor, value: str) -> None:
        """选择下拉选项。"""

    @abstractmethod
    async def check(self, element: ElementDescriptor, *, checked: bool) -> None:
        """勾选或取消勾选。"""

    @abstractmethod
    async def hover(self, element: ElementDescriptor) -> None:
        """悬停元素。"""

    @abstractmethod
    async def press_key(
        self,
        key: str,
        *,
        element: ElementDescriptor | None = None,
    ) -> None:
        """按下键盘按键。"""

    @abstractmethod
    async def scroll(
        self,
        direction: str,
        *,
        element: ElementDescriptor | None = None,
    ) -> None:
        """滚动页面或容器。"""

    @abstractmethod
    async def click_xy(self, x: float, y: float) -> None:
        """按绝对坐标点击，作为兜底手段。"""

    @abstractmethod
    async def start_trace(self) -> None:
        """开始 Playwright 原生 trace 录制。"""

    @abstractmethod
    async def stop_trace(self) -> None:
        """停止 trace 并保存 trace.zip。"""
