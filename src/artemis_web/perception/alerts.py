"""页面可见提示/告警提取。"""

from pathlib import Path

from playwright.async_api import Page

from artemis_web.config.settings import settings
from artemis_web.drivers.types import AlertDescriptor
from artemis_web.utils.logger import get_logger

logger = get_logger(__name__)

_ALERTS_JS_PATH = Path(__file__).with_name("alerts_js.js")
_VALIDATION_JS_PATH = Path(__file__).with_name("validation_js.js")

_LEVEL_PRIORITY = {
    "error": 0,
    "warning": 1,
    "success": 2,
    "info": 3,
}


class AlertExtractor:
    """提取页面可见的 alert/error/toast/notice 文本。"""

    def __init__(self) -> None:
        self._js_source = _ALERTS_JS_PATH.read_text(encoding="utf-8")
        self._validation_js_source = _VALIDATION_JS_PATH.read_text(
            encoding="utf-8"
        )

    async def extract(self, page: Page) -> list[AlertDescriptor]:
        """提取当前页面的可见提示。

        每一帧最多保留 ``ARTEMIS_WEB_MAX_ALERTS_PER_FRAME`` 条，
        按 error → warning → success → info 优先级保留，
        避免导航/列表类页面把上下文灌满。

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
            frame_alerts: list[AlertDescriptor] = []
            for raw_item in raw_items or []:
                text = str(raw_item.get("text", "")).strip()
                if not text or text in seen_texts:
                    continue
                seen_texts.add(text)
                frame_alerts.append(
                    AlertDescriptor(
                        frame_index=frame_index,
                        **raw_item,
                    )
                )
            frame_alerts.sort(
                key=lambda alert: _LEVEL_PRIORITY.get(alert.level, 99)
            )
            alerts.extend(
                frame_alerts[: settings.ARTEMIS_WEB_MAX_ALERTS_PER_FRAME]
            )
        return alerts

    async def extract_validation(self, page: Page) -> list[AlertDescriptor]:
        """提取表单校验失败信息（:invalid 字段与可见错误文本）。

        仅在点击提交/保存类动作后、页面未导航时由驱动调用，
        用于把字段级校验反馈给模型。

        :param page: Playwright 页面对象。
        :return: 校验失败提示列表。
        """
        alerts: list[AlertDescriptor] = []
        seen_texts: set[str] = set()
        for frame_index, frame in enumerate(page.frames):
            try:
                raw_items = await frame.evaluate(
                    self._validation_js_source
                )
            except Exception as error:  # noqa: BLE001
                logger.warning(
                    "提取表单校验失败，已跳过：frame_index={}, error={}",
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
        return alerts[: settings.ARTEMIS_WEB_MAX_ALERTS_PER_FRAME]
