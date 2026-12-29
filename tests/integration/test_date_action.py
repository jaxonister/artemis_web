"""date 动作（原生/文本/自定义日期组件）集成测试。"""

from typing import Any

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.constants import ErrorType, TaskStatus
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ActionError, ElementDescriptor


def _input(
    selector: str,
    name: str,
    *,
    type_value: str = "text",
) -> ElementDescriptor:
    return ElementDescriptor(
        ref="e1",
        role="textbox",
        name=name,
        tag="input",
        type=type_value,
        css_path=selector,
    )


def _trigger(selector: str, name: str) -> ElementDescriptor:
    return ElementDescriptor(
        ref="e1",
        role="button",
        name=name,
        tag="button",
        css_path=selector,
    )


@pytest.mark.asyncio
async def test_date_native_date_and_datetime_inputs(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """原生 date / datetime-local 输入应通过 fill 写入并校验。"""
    await driver.page.goto(f"{local_http_server}/date.html")
    native = _input("#native-date", "原生日期", type_value="date")
    assert await driver.date(native, "2026-12-24") == "2026-12-24"
    assert await driver.page.input_value("#native-date") == "2026-12-24"

    datetime_input = _input(
        "#native-datetime",
        "原生日期时间",
        type_value="datetime-local",
    )
    assert (
        await driver.date(datetime_input, "2026-12-24T10:30")
        == "2026-12-24T10:30"
    )
    assert (
        await driver.page.input_value("#native-datetime")
        == "2026-12-24T10:30"
    )
    # 仅提供日期时 datetime-local 补全为 00:00
    assert (
        await driver.date(datetime_input, "2026-12-25")
        == "2026-12-25T00:00"
    )
    assert (
        await driver.page.input_value("#native-datetime")
        == "2026-12-25T00:00"
    )


@pytest.mark.asyncio
async def test_date_editable_text_input(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """可编辑文本输入应点击后填充并校验值。"""
    await driver.page.goto(f"{local_http_server}/date.html")
    text_input = _input("#text-date", "文本日期", type_value="text")
    assert await driver.date(text_input, "2026-12-24") == "2026-12-24"
    assert await driver.page.input_value("#text-date") == "2026-12-24"


@pytest.mark.asyncio
async def test_date_custom_readonly_panel_by_attribute(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """自定义只读组件应点击打开面板，并按 title/data-date 选择日期。"""
    await driver.page.goto(f"{local_http_server}/date.html")
    custom = _trigger("#custom-trigger", "自定义日期")

    # 24 号单元格没有 data-date，只带 title="选择日期 2026-12-24"
    assert await driver.date(custom, "2026-12-24") == "2026-12-24"
    assert (
        await driver.page.evaluate("window.__selectedCustomDate")
        == "2026-12-24"
    )
    assert await driver.page.input_value("#custom-value") == "2026-12-24"
    assert (
        await driver.page.locator("#custom-trigger").inner_text()
        == "2026-12-24"
    )

    # 23 号单元格带 data-date 属性
    assert await driver.date(custom, "2026-12-23") == "2026-12-23"
    assert (
        await driver.page.evaluate("window.__selectedCustomDate")
        == "2026-12-23"
    )


@pytest.mark.asyncio
async def test_date_day_text_fallback(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """无日期属性时可按当前可见面板的“日”文本选择，并跳过禁用单元格。"""
    await driver.page.goto(f"{local_http_server}/date.html")
    dayonly = _trigger("#dayonly-trigger", "纯文本日期")

    assert await driver.date(dayonly, "2026-12-24") == "2026-12-24"
    assert await driver.page.evaluate("window.__selectedDayOnly") == "2026-12-24"
    assert (
        await driver.page.locator("#dayonly-trigger").inner_text()
        == "2026-12-24"
    )

    # 兜底也兼容“12月26日”这类本地化文本
    assert await driver.date(dayonly, "2026-12-26") == "2026-12-26"
    assert await driver.page.evaluate("window.__selectedDayOnly") == "2026-12-26"


@pytest.mark.asyncio
async def test_date_not_found_cell_raises(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """当前面板找不到目标日期时应返回可调试错误。"""
    await driver.page.goto(f"{local_http_server}/date.html")
    custom = _trigger("#custom-trigger", "自定义日期")
    with pytest.raises(ActionError) as exc_info:
        await driver.date(custom, "2026-12-31", timeout_ms=250)
    assert exc_info.value.error_type == ErrorType.NOT_FOUND
    assert "未找到日期单元格" in exc_info.value.message
    assert "2026-12-31" in exc_info.value.message
    assert "翻月" in exc_info.value.message


@pytest.mark.asyncio
async def test_date_invalid_value_and_native_mismatch(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """driver 层也应校验日期格式，并拒绝 date 输入框的时间部分。"""
    await driver.page.goto(f"{local_http_server}/date.html")
    native = _input("#native-date", "原生日期", type_value="date")
    with pytest.raises(ActionError) as exc_info:
        await driver.date(native, "2026/12/24")
    assert "日期格式错误" in exc_info.value.message

    with pytest.raises(ActionError) as exc_info:
        await driver.date(native, "2026-12-24T10:30")
    assert "YYYY-MM-DD" in exc_info.value.message


@pytest.mark.asyncio
async def test_date_controlled_input_not_updated_raises(
    driver: PlaywrightDriver,
) -> None:
    """可编辑输入被组件重置时应给出清晰失败信息。"""
    await driver.page.set_content(
        """
        <input id="stuck" type="text" aria-label="锁定日期">
        <script>
          document.getElementById('stuck').addEventListener('input', (event) => {
            event.target.value = '2000-01-01';
          });
        </script>
        """
    )
    stuck = _input("#stuck", "锁定日期")
    with pytest.raises(ActionError) as exc_info:
        await driver.date(stuck, "2026-12-24")
    assert "日期输入未生效" in exc_info.value.message
    assert "2000-01-01" in exc_info.value.message


@pytest.mark.asyncio
async def test_runner_date_dispatch(
    driver: PlaywrightDriver,
    local_http_server: str,
    fake_llm: Any,
) -> None:
    """runner 应分发 date 动作并返回可读结果。"""
    await driver.page.goto(f"{local_http_server}/date.html")
    snapshot = await driver.snapshot()
    native_ref = next(
        element.ref
        for element in snapshot.elements
        if element.css_path == "#native-date"
    )
    custom_ref = next(
        element.ref
        for element in snapshot.elements
        if element.css_path == "#custom-trigger"
    )
    fake_llm.responses = [
        {"action": "date", "ref": native_ref, "value": "2026-12-24"},
        {"action": "date", "ref": custom_ref, "value": "2026-12-23"},
        {"action": "finish", "status": "success", "summary": "完成"},
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=5)
    result = await runner.run(goal="设置日期")
    assert result.status == TaskStatus.SUCCESS
    messages = [step.message for step in runner.transcript.steps]
    assert any("已设置日期：2026-12-24" in message for message in messages)
    assert any("已设置日期：2026-12-23" in message for message in messages)
    assert await driver.page.input_value("#native-date") == "2026-12-24"
    assert (
        await driver.page.evaluate("window.__selectedCustomDate")
        == "2026-12-23"
    )


@pytest.mark.asyncio
async def test_date_formatted_onchange_syncs_hidden_fields(
    driver: PlaywrightDriver,
) -> None:
    """带格式属性的日期输入应按格式写入并触发事件同步隐藏字段。"""
    await driver.page.set_content(
        """
        <input id="fmt-date" type="text" aria-label="收款日期"
               placeholder="dd/mm/yyyy"
               oninput="window.__inputCount=(window.__inputCount||0)+1"
               onblur="window.__blurCount=(window.__blurCount||0)+1"
               onchange="syncDate(this.value, 'MM/dd/yyyy')">
        <input id="hidden-day" type="hidden" name="day">
        <input id="hidden-month" type="hidden" name="month">
        <input id="hidden-year" type="hidden" name="year">
        <script>
          function syncDate(value, format) {
            const parts = String(value || '').split('/');
            if (parts.length !== 3) return;
            const isMonthFirst = format.toLowerCase().indexOf('mm') === 0;
            const month = Number(isMonthFirst ? parts[0] : parts[1]);
            const day = Number(isMonthFirst ? parts[1] : parts[0]);
            const year = Number(parts[2]);
            if (
              !(month >= 1 && month <= 12)
              || !(day >= 1 && day <= 31)
              || !year
            ) {
              return;
            }
            document.getElementById('hidden-day').value = String(day);
            document.getElementById('hidden-month').value = String(month);
            document.getElementById('hidden-year').value = String(year);
            window.__changeCount = (window.__changeCount || 0) + 1;
          }
        </script>
        """
    )
    date_input = _input("#fmt-date", "收款日期")
    assert (
        await driver.date(date_input, "2026-12-19")
        == "12/19/2026"
    )
    assert await driver.page.input_value("#fmt-date") == "12/19/2026"
    assert await driver.page.input_value("#hidden-day") == "19"
    assert await driver.page.input_value("#hidden-month") == "12"
    assert await driver.page.input_value("#hidden-year") == "2026"
    assert await driver.page.evaluate("window.__changeCount || 0") >= 1
    assert await driver.page.evaluate("window.__inputCount || 0") >= 1
    assert await driver.page.evaluate("window.__blurCount || 0") >= 1


@pytest.mark.asyncio
async def test_date_placeholder_and_aria_label_formats(
    driver: PlaywrightDriver,
) -> None:
    """placeholder 与 aria-label 中的日期格式应被识别并按格式写入。"""
    await driver.page.set_content(
        """
        <input id="placeholder-date" type="text"
               aria-label="收货日期" placeholder="dd/mm/yyyy">
        <input id="aria-date" type="text"
               aria-label="账单日期 (yyyy/mm/dd)">
        <script>
          window.__events = [];
          document.getElementById('placeholder-date')
            .addEventListener('change', function () {
              window.__events.push('change:' + this.value);
            });
        </script>
        """
    )
    placeholder_input = _input("#placeholder-date", "收货日期")
    assert (
        await driver.date(placeholder_input, "2026-12-19")
        == "19/12/2026"
    )
    assert (
        await driver.page.input_value("#placeholder-date") == "19/12/2026"
    )
    events = await driver.page.evaluate("window.__events")
    assert "change:19/12/2026" in events

    aria_input = _input("#aria-date", "账单日期 (yyyy/mm/dd)")
    assert (
        await driver.date(aria_input, "2026-12-19")
        == "2026/12/19"
    )
    assert await driver.page.input_value("#aria-date") == "2026/12/19"


@pytest.mark.asyncio
async def test_date_unrecognized_format_falls_back_to_iso(
    driver: PlaywrightDriver,
) -> None:
    """无法识别日期格式时保持原有 YYYY-MM-DD 回退行为。"""
    await driver.page.set_content(
        '<input id="plain-date" type="text" aria-label="普通日期" '
        'placeholder="请输入日期">'
    )
    plain = _input("#plain-date", "普通日期")
    assert await driver.date(plain, "2026-12-24") == "2026-12-24"
    assert await driver.page.input_value("#plain-date") == "2026-12-24"
