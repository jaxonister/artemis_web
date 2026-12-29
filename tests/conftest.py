"""pytest 共享 fixture。"""

from collections.abc import AsyncIterator, Iterator

import pytest

from artemis_web.config.settings import settings
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.llm.fake import FakeLLMClient


@pytest.fixture(autouse=True)
def _disable_custom_js_by_default(monkeypatch) -> None:
    """默认关闭自定义 JS，避免本地 ``.env`` 影响用例结果。

    需要自定义 JS 的用例在测试体内自行 monkeypatch 打开。
    """
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_CUSTOM_JS_ENABLED",
        False,
    )


@pytest.fixture(autouse=True)
def _disable_finish_check_and_force_exit(monkeypatch) -> None:
    """默认关闭完成校验与 CLI 强制退出，避免影响既有用例。

    完成校验/强制退出的专项用例在测试体内自行打开。
    """
    monkeypatch.setattr(settings, "ARTEMIS_WEB_FINISH_CHECK", False)
    monkeypatch.setattr(settings, "ARTEMIS_WEB_CLI_FORCE_EXIT", False)


@pytest.fixture
async def driver(monkeypatch) -> AsyncIterator[PlaywrightDriver]:
    """启动无头 Chromium 驱动，测试结束后关闭。"""
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_FEEDBACK_TIMEOUT_MS",
        200,
    )
    driver = PlaywrightDriver(
        engine="chromium",
        headless=True,
        timeout_ms=5000,
    )
    await driver.launch()
    try:
        yield driver
    finally:
        await driver.close()


@pytest.fixture
async def driver_page(driver: PlaywrightDriver):
    """返回驱动当前页面。"""
    return driver.page


@pytest.fixture
def fake_llm() -> FakeLLMClient:
    """返回一个空的 Fake LLM 客户端。"""
    return FakeLLMClient()


@pytest.fixture
def local_http_server() -> Iterator[str]:
    """启动本地 HTTP 测试服务器，提供 demo_site 静态页与 /api 接口。

    产出 ``base_url``，供下载、上传、网络响应、登录态等集成测试使用。
    """
    import threading
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
    from pathlib import Path

    site_dir = Path(__file__).parent / "fixtures" / "demo_site"

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
            super().__init__(
                *args,
                directory=str(site_dir),
                **kwargs,
            )

        def log_message(self, format, *args) -> None:  # noqa: A002, ANN002
            """静默测试服务器访问日志。"""

        def do_GET(self) -> None:  # noqa: N802
            if self.path.split("?")[0] == "/api/orders":
                body = b'{"items": [{"id": 1}, {"id": 2}]}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path.split("?")[0] == "/api/error":
                body = b'{"error": "boom"}'
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path.split("?")[0] == "/api/slow":
                import time

                time.sleep(0.4)
                body = b'{"ok": true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            super().do_GET()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    base_url = f"http://{host}:{port}"
    try:
        yield base_url
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
