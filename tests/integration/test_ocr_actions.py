"""OCR 动作集成测试。"""

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.config.settings import settings
from artemis_web.drivers.types import ActionError
from artemis_web.perception.ocr import OcrError
from artemis_web.llm.schemas import SolveCaptchaAction

_IMAGE = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0l"
    "EQVR42mP8/x8AAusB9Y9Z0YQAAAAASUVORK5CYII="
)


class FakeOcr:
    """固定返回验证码文本的假 OCR。"""

    def __init__(self, text: str = "ABCD", *, fail: bool = False) -> None:
        self.text = text
        self.fail = fail

    async def recognize(self, image_base64: str) -> str:
        if self.fail:
            raise OcrError(code="ocr_refused", detail="模型拒绝")
        return self.text


async def _prepare_page(driver) -> None:
    await driver.page.set_content(
        f"""
        <form>
          <input id="captcha" placeholder="请输入验证码">
          <img src="data:image/png;base64,{_IMAGE}"
               style="width:80px;height:30px">
        </form>
        """
    )


@pytest.mark.asyncio
async def test_solve_captcha_fills_input(driver, fake_llm) -> None:
    """OCR 成功时应把结果填入验证码输入框。"""
    await _prepare_page(driver)
    snapshot = await driver.snapshot()
    input_element = next(
        element
        for element in snapshot.elements
        if element.placeholder == "请输入验证码"
    )
    runner = FlashRunner(
        driver=driver,
        llm=fake_llm,
        ocr_handler=FakeOcr("ABCD"),
    )
    message = await runner._execute_solve_captcha(
        action=SolveCaptchaAction(
            action="solve_captcha",
            input_ref=input_element.ref,
        ),
        snapshot=snapshot,
    )
    assert "ABCD" in message
    assert (
        await driver.page.locator("#captcha").input_value()
    ) == "ABCD"


@pytest.mark.asyncio
async def test_solve_captcha_failure_does_not_fill(
    driver,
    fake_llm,
) -> None:
    """OCR 失败时应直接报错且不填值。"""
    await _prepare_page(driver)
    snapshot = await driver.snapshot()
    input_element = next(
        element
        for element in snapshot.elements
        if element.placeholder == "请输入验证码"
    )
    runner = FlashRunner(
        driver=driver,
        llm=fake_llm,
        ocr_handler=FakeOcr(fail=True),
    )
    with pytest.raises(ActionError) as exc_info:
        await runner._execute_solve_captcha(
            action=SolveCaptchaAction(
                action="solve_captcha",
                input_ref=input_element.ref,
            ),
            snapshot=snapshot,
        )
    assert exc_info.value.error_type.value == "ocr_error"
    assert (
        await driver.page.locator("#captcha").input_value()
    ) == ""


class FakeLlmWithOcr:
    """同时提供 JSON 与文本能力的假模型。"""

    async def complete_json(self, **kwargs) -> dict:
        return {"action": "finish", "status": "success", "summary": "ok"}

    async def complete_text(self, **kwargs) -> str:
        return "WXYZ"


@pytest.mark.asyncio
async def test_default_ocr_reuses_task_model(driver, monkeypatch) -> None:
    """未配置 OCR_* 时应复用执行任务的同一个模型。"""
    monkeypatch.setattr(settings, "OCR_MODEL", "")
    monkeypatch.setattr(settings, "OCR_BASE_URL", None)
    monkeypatch.setattr(settings, "OCR_API_KEY", None)
    await _prepare_page(driver)
    snapshot = await driver.snapshot()
    input_element = next(
        element
        for element in snapshot.elements
        if element.placeholder == "请输入验证码"
    )
    runner = FlashRunner(
        driver=driver,
        llm=FakeLlmWithOcr(),
    )
    await runner._execute_solve_captcha(
        action=SolveCaptchaAction(
            action="solve_captcha",
            input_ref=input_element.ref,
        ),
        snapshot=snapshot,
    )
    assert (
        await driver.page.locator("#captcha").input_value()
    ) == "WXYZ"
