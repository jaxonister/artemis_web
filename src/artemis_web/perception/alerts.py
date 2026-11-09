"""页面可见提示/告警提取。"""

from pathlib import Path

from playwright.async_api import Page

from artemis_web.drivers.types import AlertDescriptor
from artemis_web.utils.logger import get_logger

logger = get_logger(__name__)

_ALERTS_JS_PATH = Path(__file__).with_name("alerts_js.js")


class AlertExtractor:
    """提取页面可见的 alert/error/toast/notice 文本。"""

    def __init__(self) -> None:
        self._js_source = _ALERTS_JS_PATH.read_text(encoding="utf-8")

    async def extract(self, page: Page) -> list[AlertDescriptor]:
        """提取当前页面的可见提示。

        :param page: Playwright 页面对象。
        :return: 去重后的提示列表。
        """
        alerts: list[AlertDescriptor] = []
        seen_texts: set[str] = set()
        for frame_index, frame in enumerate(page.frames):
            try:
                raw_items = await frame.evaluate(self._js_source)
            except Exception as error:  # noqa: BLE001
                logger.warning(
                    "提取提示失败，已跳过：frame_index={}, error={}",
                    frame_index,
                    error,
                )
                continue
            for raw_item in raw_items or []:
                text = str(raw_item.get("text", "")).strip()
                if not text or text in seen_texts:
                    continue
                seen_texts.add(text)
                alerts.append(
                    AlertDescriptor(
                        frame_index=frame_index,
                        **raw_item,
                    )
                )
        return alerts
