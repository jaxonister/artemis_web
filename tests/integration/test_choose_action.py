"""choose 动作（自定义下拉/Combobox）集成测试。"""

from typing import Any

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.constants import ErrorType, TaskStatus
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ActionError, ElementDescriptor


def _trigger(
    selector: str,
    name: str,
    *,
    role: str = "combobox",
) -> ElementDescriptor:
    return ElementDescriptor(
        ref="e1",
        role=role,
        name=name,
        tag="button",
        css_path=selector,
    )


@pytest.mark.asyncio
async def test_choose_by_option_text_and_exact(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """应按可见文本选择，并支持 exact 区分“上海”与“上海浦东”。"""
    await driver.page.goto(f"{local_http_server}/choose.html")
    trigger = _trigger("#city-trigger", "城市选择")

    selected = await driver.choose(trigger, option="上海浦东", exact=True)
    assert selected == "上海浦东"
    assert await driver.page.evaluate("window.__selectedCity") == "上海浦东"
    assert await driver.page.input_value("#city-value") == "上海浦东"

    # 子串匹配：“浦东”命中“上海浦东”
    selected = await driver.choose(trigger, option="浦东", exact=False)
    assert selected == "上海浦东"

    selected = await driver.choose(trigger, option="上海", exact=True)
    assert selected == "上海"
    assert await driver.page.evaluate("window.__selectedCity") == "上海"
    assert (
        await driver.page.locator("#city-result").inner_text()
        == "已选择：上海"
    )


@pytest.mark.asyncio
async def test_choose_by_option_ref_from_snapshot(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """option_ref 应使用当前快照中的选项元素 ref 定位并点击。"""
    await driver.page.goto(f"{local_http_server}/choose.html")
    await driver.page.click("#city-trigger")
    snapshot = await driver.snapshot()
    option = next(
        element
        for element in snapshot.elements
        if element.role == "option" and element.name == "深圳"
    )
    trigger = _trigger("#city-trigger", "城市选择")

    selected = await driver.choose(trigger, option_element=option)
    assert selected == "深圳"
    assert await driver.page.evaluate("window.__selectedCity") == "深圳"

    # 也支持直接传快照 ref 字符串
    await driver.page.click("#city-trigger")
    snapshot = await driver.snapshot()
    pudong = next(
        element
        for element in snapshot.elements
        if element.role == "option" and element.name == "上海浦东"
    )
    selected = await driver.choose(trigger, option_ref=pudong.ref)
    assert selected == "上海浦东"
    assert await driver.page.evaluate("window.__selectedCity") == "上海浦东"


@pytest.mark.asyncio
async def test_choose_by_index_with_list_items(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """li 列表项应支持按可见序号选择。"""
    await driver.page.goto(f"{local_http_server}/choose.html")
    trigger = _trigger(
        "#dept-trigger",
        "部门选择",
        role="button",
    )

    selected = await driver.choose(trigger, index=1)
    assert selected == "产品部"
    assert await driver.page.evaluate("window.__selectedDept") == "产品部"
    assert await driver.page.input_value("#dept-value") == "产品部"


@pytest.mark.asyncio
async def test_choose_not_found_and_index_out_of_range(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """找不到选项或序号越界时应返回清晰 ActionError。"""
    await driver.page.goto(f"{local_http_server}/choose.html")
    city = _trigger("#city-trigger", "城市选择")
    with pytest.raises(ActionError) as exc_info:
        await driver.choose(city, option="不存在", timeout_ms=200)
    assert exc_info.value.error_type == ErrorType.TIMEOUT
    assert "不存在" in exc_info.value.message

    # 失败后下拉面板仍处于展开状态，重新加载页面再验证下一个场景
    await driver.page.goto(f"{local_http_server}/choose.html")
    dept = _trigger("#dept-trigger", "部门选择", role="button")
    with pytest.raises(ActionError) as exc_info:
        await driver.choose(dept, index=5, timeout_ms=200)
    assert exc_info.value.error_type == ErrorType.NOT_FOUND
    assert "越界" in exc_info.value.message


@pytest.mark.asyncio
async def test_native_select_action_still_works(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """新增 choose 不应影响原生 select 动作。"""
    await driver.page.goto(f"{local_http_server}/actions.html")
    snapshot = await driver.snapshot()
    select_element = next(
        element for element in snapshot.elements if element.tag == "select"
    )
    await driver.select(select_element, "sh", by="value")
    assert await driver.page.input_value("select") == "sh"


@pytest.mark.asyncio
async def test_choose_on_native_select_falls_back_or_errors_clearly(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """choose 命中原生 select 时应回退选择，找不到选项时给出明确错误。"""
    await driver.page.goto(f"{local_http_server}/actions.html")
    snapshot = await driver.snapshot()
    select_element = next(
        element for element in snapshot.elements if element.tag == "select"
    )
    selected = await driver.choose(select_element, option="上海")
    assert selected == "上海"
    assert await driver.page.input_value("select") == "sh"

    await driver.page.goto(f"{local_http_server}/actions.html")
    snapshot = await driver.snapshot()
    select_element = next(
        element for element in snapshot.elements if element.tag == "select"
    )
    with pytest.raises(ActionError) as exc_info:
        await driver.choose(select_element, option="不存在")
    assert exc_info.value.error_type == ErrorType.NOT_FOUND
    assert "原生 <select>" in exc_info.value.message
    assert "select" in exc_info.value.message


@pytest.mark.asyncio
async def test_choose_missing_option_does_not_report_unrelated_list_items(
    driver: PlaywrightDriver,
) -> None:
    """下拉未展开或无选项时不得把页面无关 li 报成可选选项。"""
    await driver.page.set_content(
        """
        <button id="trigger" type="button" role="combobox"
                aria-label="城市选择">请选择</button>
        <ul id="unrelated">
          <li>无关列表项A</li>
          <li>无关列表项B</li>
        </ul>
        """
    )
    trigger = _trigger("#trigger", "城市选择")
    with pytest.raises(ActionError) as exc_info:
        await driver.choose(trigger, option="不存在", timeout_ms=150)
    message = exc_info.value.message
    assert exc_info.value.error_type == ErrorType.TIMEOUT
    assert (
        "未检测到可见选项（下拉可能未展开或页面没有可选项）"
        in message
    )
    assert "无关列表项A" not in message
    assert "无关列表项B" not in message


@pytest.mark.asyncio
async def test_choose_scoped_dialog_popup_returns_real_options(
    driver: PlaywrightDriver,
) -> None:
    """打开的自定义弹层内选项应可被选择，且失败提示只列作用域内候选。"""
    await driver.page.set_content(
        """
        <button id="open-dialog" type="button" role="combobox"
                aria-label="弹层选择"
                onclick="document.getElementById('picker').showModal()">
          请选择
        </button>
        <dialog id="picker">
          <div role="option" id="opt-a"
               onclick="window.__picked='弹层A'; this.closest('dialog').close()">
            弹层A
          </div>
          <div role="option" id="opt-b"
               onclick="window.__picked='弹层B'; this.closest('dialog').close()">
            弹层B
          </div>
          <button type="button">取消</button>
        </dialog>
        <ul id="outside">
          <li>页面无关项</li>
        </ul>
        """
    )
    trigger = _trigger("#open-dialog", "弹层选择")
    selected = await driver.choose(trigger, option="弹层B")
    assert selected == "弹层B"
    assert await driver.page.evaluate("window.__picked") == "弹层B"

    with pytest.raises(ActionError) as exc_info:
        await driver.choose(trigger, option="不存在", timeout_ms=150)
    message = exc_info.value.message
    assert "弹层A" in message
    assert "弹层B" in message
    assert "页面无关项" not in message


@pytest.mark.asyncio
async def test_choose_select2_uses_only_open_result_container(
    driver: PlaywrightDriver,
) -> None:
    """Select2 只收集当前打开结果容器的选项，不混入其他结果列表。"""
    await driver.page.set_content(
        """
        <span class="select2-container select2-container--default">
          <span class="select2-selection" id="cur-trigger"
                role="combobox" aria-label="国家">
            <span class="select2-selection__rendered">请选择</span>
          </span>
        </span>
        <ul class="select2-results">
          <li class="select2-results__option">旧结果项</li>
        </ul>
        <script>
          document.getElementById('cur-trigger').addEventListener(
            'click',
            function () {
              if (document.querySelector('.select2-container--open')) return;
              const wrap = document.createElement('span');
              wrap.className = 'select2-container select2-container--open';
              wrap.innerHTML =
                '<span class="select2-dropdown">' +
                '<ul class="select2-results" role="listbox">' +
                '<li class="select2-results__option" role="option" ' +
                'onclick="window.__picked=\\'当前A\\'; ' +
                'this.closest(\\'.select2-container--open\\').remove()">' +
                '当前A</li>' +
                '<li class="select2-results__option" role="option" ' +
                'onclick="window.__picked=\\'当前B\\'; ' +
                'this.closest(\\'.select2-container--open\\').remove()">' +
                '当前B</li>' +
                '</ul></span>';
              document.body.appendChild(wrap);
            }
          );
        </script>
        """
    )
    trigger = _trigger("#cur-trigger", "国家")
    selected = await driver.choose(trigger, option="当前A")
    assert selected == "当前A"
    assert await driver.page.evaluate("window.__picked") == "当前A"

    await driver.page.evaluate(
        "document.querySelector('.select2-container--open')"
        "?.remove()"
    )
    with pytest.raises(ActionError) as exc_info:
        await driver.choose(trigger, option="不存在", timeout_ms=150)
    message = exc_info.value.message
    assert "当前A" in message
    assert "当前B" in message
    assert "旧结果项" not in message


@pytest.mark.asyncio
async def test_choose_on_native_select_reports_real_options(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """choose 命中原生 select 时失败提示应列出真实 option 文本。"""
    await driver.page.goto(f"{local_http_server}/actions.html")
    snapshot = await driver.snapshot()
    select_element = next(
        element for element in snapshot.elements if element.tag == "select"
    )
    with pytest.raises(ActionError) as exc_info:
        await driver.choose(select_element, option="不存在")
    message = exc_info.value.message
    assert exc_info.value.error_type == ErrorType.NOT_FOUND
    assert "原生 <select>" in message
    assert "北京" in message
    assert "上海" in message


@pytest.mark.asyncio
async def test_choose_similar_options_prefers_exact_target(
    driver: PlaywrightDriver,
) -> None:
    """相似候选项应优先精确匹配目标项并回读确认显示值。"""
    await driver.page.set_content(
        """
        <button id="country-trigger" type="button" role="combobox"
                aria-label="国家选择" aria-expanded="false"
                onclick="toggleList()">请选择</button>
        <div id="country-panel" role="listbox" hidden>
          <div role="option" onclick="pickCountry('United States Minor Outlying Islands (UM)')">
            United States Minor Outlying Islands (UM)
          </div>
          <div role="option" onclick="pickCountry('United States')">
            United States
          </div>
        </div>
        <script>
          function toggleList() {
            const panel = document.getElementById('country-panel');
            panel.hidden = !panel.hidden;
            document.getElementById('country-trigger').setAttribute(
              'aria-expanded', String(!panel.hidden)
            );
          }
          function pickCountry(value) {
            window.__picked = value;
            const trigger = document.getElementById('country-trigger');
            trigger.innerText = value;
            trigger.setAttribute('aria-expanded', 'false');
            document.getElementById('country-panel').hidden = true;
          }
        </script>
        """
    )
    trigger = _trigger("#country-trigger", "国家选择")
    selected = await driver.choose(trigger, option="United States")
    assert selected == "United States"
    assert await driver.page.evaluate("window.__picked") == "United States"
    assert (
        await driver.page.locator("#country-trigger").inner_text()
        == "United States"
    )


@pytest.mark.asyncio
async def test_choose_mismatch_retries_second_candidate_then_errors(
    driver: PlaywrightDriver,
) -> None:
    """候选点击后显示值与目标不一致时应尝试下一个候选，全部失败报错。"""
    await driver.page.set_content(
        """
        <button id="decoy-trigger" type="button" role="combobox"
                aria-label="选项选择" aria-expanded="false"
                onclick="toggleDecoy()">请选择</button>
        <div id="decoy-panel" role="listbox" hidden>
          <div role="option" onclick="pickDecoy('Alpha')">Alpha</div>
          <div role="option" onclick="pickDecoy('Alpha Two')">Alpha Two</div>
        </div>
        <script>
          function toggleDecoy() {
            const panel = document.getElementById('decoy-panel');
            panel.hidden = !panel.hidden;
            document.getElementById('decoy-trigger').setAttribute(
              'aria-expanded', String(!panel.hidden)
            );
          }
          function pickDecoy(clicked) {
            window.__decoyAttempts = (window.__decoyAttempts || 0) + 1;
            window.__lastClicked = clicked;
            const trigger = document.getElementById('decoy-trigger');
            trigger.innerText = 'Beta';
            trigger.setAttribute('aria-expanded', 'false');
            document.getElementById('decoy-panel').hidden = true;
          }
        </script>
        """
    )
    trigger = _trigger("#decoy-trigger", "选项选择")
    with pytest.raises(ActionError) as exc_info:
        await driver.choose(trigger, option="Alpha", timeout_ms=1500)
    message = exc_info.value.message
    assert "实际选中值“Beta”" in message
    assert "期望接近“Alpha”" in message
    assert "已尝试 2 个候选项" in message
    assert await driver.page.evaluate("window.__decoyAttempts") == 2


@pytest.mark.asyncio
async def test_choose_mismatch_without_second_candidate_errors(
    driver: PlaywrightDriver,
) -> None:
    """只有一个候选且点击后显示不一致时，不静默成功并返回明确错误。"""
    await driver.page.set_content(
        """
        <button id="single-trigger" type="button" role="combobox"
                aria-label="单选下拉" aria-expanded="false"
                onclick="toggleSingle()">请选择</button>
        <div id="single-panel" role="listbox" hidden>
          <div role="option" onclick="pickSingle()">Alpha</div>
        </div>
        <script>
          function toggleSingle() {
            const panel = document.getElementById('single-panel');
            panel.hidden = !panel.hidden;
            document.getElementById('single-trigger').setAttribute(
              'aria-expanded', String(!panel.hidden)
            );
          }
          function pickSingle() {
            const trigger = document.getElementById('single-trigger');
            trigger.innerText = 'Gamma';
            trigger.setAttribute('aria-expanded', 'false');
            document.getElementById('single-panel').hidden = true;
          }
        </script>
        """
    )
    trigger = _trigger("#single-trigger", "单选下拉")
    with pytest.raises(ActionError) as exc_info:
        await driver.choose(trigger, option="Alpha", timeout_ms=400)
    message = exc_info.value.message
    assert "实际选中值“Gamma”" in message
    assert "期望接近“Alpha”" in message


@pytest.mark.asyncio
async def test_runner_choose_dispatch(
    driver: PlaywrightDriver,
    local_http_server: str,
    fake_llm: Any,
) -> None:
    """runner 应分发 choose 动作并返回可读结果。"""
    await driver.page.goto(f"{local_http_server}/choose.html")
    snapshot = await driver.snapshot()
    city_ref = next(
        element.ref
        for element in snapshot.elements
        if element.css_path == "#city-trigger"
    )
    dept_ref = next(
        element.ref
        for element in snapshot.elements
        if element.css_path == "#dept-trigger"
    )
    fake_llm.responses = [
        {"action": "choose", "ref": city_ref, "option": "上海"},
        {"action": "choose", "ref": dept_ref, "index": 2},
        {"action": "finish", "status": "success", "summary": "完成"},
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=5)
    result = await runner.run(goal="选择自定义下拉")
    assert result.status == TaskStatus.SUCCESS
    messages = [step.message for step in runner.transcript.steps]
    assert any("已选择：上海" in message for message in messages)
    assert any("已选择：测试部" in message for message in messages)
    assert await driver.page.evaluate("window.__selectedCity") == "上海"
    assert await driver.page.evaluate("window.__selectedDept") == "测试部"


@pytest.mark.asyncio
async def test_choose_multiple_select2_uses_only_trigger_scope(
    driver: PlaywrightDriver,
) -> None:
    """页面存在多个 Select2 时只使用触发器自己的搜索框与选项。"""
    await driver.page.set_content(
        """
        <div class="select2-container">
          <span class="select2-selection" id="trigger-a" role="combobox"
                aria-label="国家A" aria-expanded="true"
                aria-controls="list-a"
                onclick="window.__clickA=(window.__clickA||0)+1">
            请选择
          </span>
        </div>
        <div class="select2-container select2-container--open">
          <span class="select2-dropdown">
            <input class="select2-search__field" id="search-a"
                   aria-label="搜索A">
            <ul class="select2-results" id="list-a" role="listbox">
              <li class="select2-results__option" role="option"
                  onclick="window.__picked='A:Alpha'">Alpha</li>
              <li class="select2-results__option" role="option"
                  onclick="window.__picked='A:Alpine'">Alpine</li>
              <li class="select2-results__option" role="option"
                  onclick="window.__picked='A:Beta'">Beta</li>
            </ul>
          </span>
        </div>
        <div class="select2-container">
          <span class="select2-selection" id="trigger-b" role="combobox"
                aria-label="国家B" aria-expanded="true"
                aria-controls="list-b"
                onclick="window.__clickB=(window.__clickB||0)+1">
            请选择
          </span>
        </div>
        <div class="select2-container select2-container--open">
          <span class="select2-dropdown">
            <input class="select2-search__field" id="search-b"
                   aria-label="搜索B">
            <ul class="select2-results" id="list-b" role="listbox">
              <li class="select2-results__option" role="option"
                  onclick="window.__picked='B:Gamma'">Gamma</li>
              <li class="select2-results__option" role="option"
                  onclick="window.__picked='B:Delta'">Delta</li>
            </ul>
          </span>
        </div>
        <script>
          function bindFilter(inputId, listId) {
            const input = document.getElementById(inputId);
            const list = document.getElementById(listId);
            input.addEventListener('input', function () {
              const query = input.value.toLowerCase();
              list.querySelectorAll('[role="option"]').forEach(function (opt) {
                const visible = opt.textContent.toLowerCase().includes(query);
                opt.style.display = visible ? '' : 'none';
              });
            });
          }
          bindFilter('search-a', 'list-a');
          bindFilter('search-b', 'list-b');
        </script>
        """
    )
    trigger_a = _trigger("#trigger-a", "国家A")
    trigger_b = _trigger("#trigger-b", "国家B")

    selected = await driver.choose(trigger_a, option="Alpine", timeout_ms=1500)
    assert selected == "Alpine"
    assert await driver.page.evaluate("window.__picked") == "A:Alpine"
    assert await driver.page.input_value("#search-a") == "Alpine"
    assert await driver.page.input_value("#search-b") == ""
    assert await driver.page.evaluate("window.__clickA || 0") == 0
    assert await driver.page.evaluate("window.__clickB || 0") == 0

    with pytest.raises(ActionError) as exc_info:
        await driver.choose(trigger_a, option="不存在", timeout_ms=300)
    message = exc_info.value.message
    assert "Alpha" in message
    assert "Beta" in message
    assert "Gamma" not in message
    assert "Delta" not in message

    selected_b = await driver.choose(trigger_b, option="Gamma", timeout_ms=1500)
    assert selected_b == "Gamma"
    assert await driver.page.evaluate("window.__picked") == "B:Gamma"
    assert await driver.page.input_value("#search-b") == "Gamma"


@pytest.mark.asyncio
async def test_choose_expanded_trigger_does_not_click_again(
    driver: PlaywrightDriver,
) -> None:
    """下拉已展开时不应重复点击触发器。"""
    await driver.page.set_content(
        """
        <button id="toggle-trigger" type="button" role="combobox"
                aria-label="开关下拉" aria-expanded="false"
                aria-controls="toggle-panel"
                onclick="openToggle()">请选择</button>
        <div id="toggle-panel" role="listbox" hidden>
          <div role="option" id="opt-1" onclick="pickOption('One')">One</div>
          <div role="option" id="opt-2" onclick="pickOption('Two')">Two</div>
        </div>
        <script>
          function openToggle() {
            window.__toggleClicks = (window.__toggleClicks || 0) + 1;
            document.getElementById('toggle-panel').hidden = false;
            document.getElementById('toggle-trigger')
              .setAttribute('aria-expanded', 'true');
          }
          function pickOption(value) {
            window.__togglePicked = value;
            const trigger = document.getElementById('toggle-trigger');
            trigger.innerText = value;
            trigger.setAttribute('aria-expanded', 'true');
          }
        </script>
        """
    )
    trigger = _trigger("#toggle-trigger", "开关下拉")
    assert await driver.choose(trigger, option="One", timeout_ms=1500) == "One"
    assert await driver.page.evaluate("window.__toggleClicks") == 1
    assert await driver.page.evaluate("window.__togglePicked") == "One"

    assert await driver.choose(trigger, option="Two", timeout_ms=1500) == "Two"
    assert await driver.page.evaluate("window.__toggleClicks") == 1
    assert await driver.page.evaluate("window.__togglePicked") == "Two"


@pytest.mark.asyncio
async def test_choose_long_list_scrolls_own_dropdown_until_found(
    driver: PlaywrightDriver,
) -> None:
    """无搜索框的长列表应逐步滚动自己的下拉容器直到找到目标。"""
    options_html = "".join(
        f'<div role="option" class="opt" '
        f'onclick="window.__longPicked=this.textContent.trim()">'
        f"Item {index}</div>"
        for index in range(1, 31)
    )
    await driver.page.set_content(
        f"""
        <style>.opt {{ height: 20px; }}</style>
        <button id="long-trigger" type="button" role="combobox"
                aria-label="长列表选择" aria-expanded="true"
                aria-controls="long-list">请选择</button>
        <div id="long-list" role="listbox"
             style="height: 80px; overflow-y: auto; position: relative;">
          {options_html}
        </div>
        <script>
          (function () {{
            const list = document.getElementById('long-list');
            const items = Array.from(
              list.querySelectorAll('[role="option"]')
            );
            function reveal() {{
              const start = Math.floor(list.scrollTop / 20);
              const end = start + 8;
              items.forEach(function (item, index) {{
                item.style.visibility =
                  index <= end ? 'visible' : 'hidden';
              }});
            }}
            items.forEach(function (item, index) {{
              item.style.visibility = index < 6 ? 'visible' : 'hidden';
            }});
            list.addEventListener('scroll', reveal);
          }})();
        </script>
        """
    )
    trigger = _trigger("#long-trigger", "长列表选择")
    selected = await driver.choose(
        trigger,
        option="Item 25",
        exact=True,
        timeout_ms=4000,
    )
    assert selected == "Item 25"
    assert await driver.page.evaluate("window.__longPicked") == "Item 25"
    scroll_top = await driver.page.evaluate(
        "document.getElementById('long-list').scrollTop"
    )
    assert scroll_top > 0


@pytest.mark.asyncio
async def test_choose_closed_own_popup_does_not_leak_other_dropdown(
    driver: PlaywrightDriver,
) -> None:
    """自己的下拉未展开时不得把页面上其他可见下拉内容当作候选。"""
    await driver.page.set_content(
        """
        <button id="closed-trigger" type="button" role="combobox"
                aria-label="未展开下拉" aria-expanded="false"
                aria-controls="closed-panel">请选择</button>
        <div id="closed-panel" role="listbox" hidden>
          <div role="option">OwnHidden</div>
        </div>
        <div id="other-list" role="listbox">
          <div role="option" onclick="window.__otherPicked='OtherOption'">
            OtherOption
          </div>
        </div>
        """
    )
    trigger = _trigger("#closed-trigger", "未展开下拉")
    with pytest.raises(ActionError) as exc_info:
        await driver.choose(trigger, option="不存在", timeout_ms=250)
    message = exc_info.value.message
    assert (
        "未检测到可见选项（下拉可能未展开或页面没有可选项）"
        in message
    )
    assert "OtherOption" not in message
    assert await driver.page.evaluate("window.__otherPicked || ''") == ""
