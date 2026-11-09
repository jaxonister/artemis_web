"""DOM 稳定等待。

动作执行后通过页面签名轮询判断页面是否已稳定，避免使用固定 sleep。
"""

import asyncio
import hashlib
import time

from playwright.async_api import Page

from artemis_web.config.constants import (
    DEFAULT_SETTLE_INTERVAL_MS,
    DEFAULT_SETTLE_TIMEOUT_MS,
)

_SIGNATURE_JS = """
() => {
  const text = document.body ? document.body.innerText : "";
  return JSON.stringify({
    url: location.href,
    text: text.slice(0, 5000),
    count: document.querySelectorAll("*").length,
  });
}
"""

_STABLE_SAMPLE_THRESHOLD = 2


async def dom_signature(page: Page) -> str:
    """计算当前页面的 DOM 签名。

    :param page: Playwright 页面对象。
    :return: 签名的 sha256 十六进制字符串。
    """
    raw_signature = await page.evaluate(_SIGNATURE_JS)
    return hashlib.sha256(str(raw_signature).encode("utf-8")).hexdigest()


async def wait_for_dom_stable(
    page: Page,
    *,
    timeout_ms: int = DEFAULT_SETTLE_TIMEOUT_MS,
    interval_ms: int = DEFAULT_SETTLE_INTERVAL_MS,
) -> bool:
    """等待 DOM 签名连续多次不变。

    :param page: Playwright 页面对象。
    :param timeout_ms: 最长等待毫秒数。
    :param interval_ms: 采样间隔毫秒数。
    :return: 稳定返回 True，超时返回 False。
    """
    deadline = time.monotonic() + timeout_ms / 1000
    previous_signature: str | None = None
    stable_samples = 0
    interval_seconds = interval_ms / 1000

    while True:
        try:
            current_signature = await dom_signature(page)
        except Exception:  # noqa: BLE001
            return False

        if current_signature == previous_signature:
            stable_samples += 1
            if stable_samples >= _STABLE_SAMPLE_THRESHOLD:
                return True
        else:
            stable_samples = 0
            previous_signature = current_signature

        if time.monotonic() >= deadline:
            return False
        await asyncio.sleep(interval_seconds)
