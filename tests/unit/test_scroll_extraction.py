"""可滚动容器识别与通用弹层识别单元测试。"""

from pathlib import Path

import pytest

from artemis_web.drivers.types import ElementDescriptor
from artemis_web.llm.prompts import SYSTEM_PROMPT, format_elements
from artemis_web.perception.extractor import DomExtractor

FIXTURES = Path(__file__).parents[1] / "fixtures" / "demo_site"


@pytest.mark.asyncio
async def test_dialog_marks_scroll_container_and_dialog_context(
    driver_page,
) -> None:
    """标准 dialog 内长列表应标记 SCROLL，非滚动子元素不标记。"""
    await driver_page.goto((FIXTURES / "dialog_scroll.html").as_uri())
    await driver_page.wait_for_timeout(100)
    elements = await DomExtractor().extract(driver_page)
    scroll_box = next(
        element
        for element in elements
        if element.name == "条目列表"
    )
    assert scroll_box.is_scrollable is True
    assert scroll_box.scroll_info.startswith("y=0/")
    assert scroll_box.container.startswith("dialog: 选择条目")
    intro = next(
        element
        for element in elements
        if element.name.startswith("列表说明")
    )
    assert intro.is_scrollable is False
    assert intro.container.startswith("dialog: 选择条目")


@pytest.mark.asyncio
async def test_fixed_overlay_without_aria_is_detected(driver_page) -> None:
    """无 ARIA 固定定位弹层应被通用几何规则识别，且不匹配背景按钮。"""
    await driver_page.goto(
        (FIXTURES / "fixed_modal_scroll.html").as_uri()
    )
    await driver_page.wait_for_timeout(100)
    elements = await DomExtractor().extract(driver_page)
    scroll_box = next(
        element
        for element in elements
        if element.name == "固定选项列表"
    )
    assert scroll_box.is_scrollable is True
    assert scroll_box.container.startswith("dialog: 固定弹层标题")
    background = next(
        element for element in elements if element.name == "背景按钮"
    )
    assert background.container == ""
    confirm = next(
        element for element in elements if element.name == "关闭"
    )
    assert confirm.container.startswith("dialog: 固定弹层标题")


@pytest.mark.asyncio
async def test_fixed_nav_and_footer_not_treated_as_modal(
    driver_page,
) -> None:
    """固定导航条与底部工具栏不应让内部元素带上 dialog 上下文。"""
    await driver_page.set_content(
        """
        <header style="position:fixed;top:0;left:0;width:100%;height:48px">
          <a href="#home">导航链接</a>
          <button>导航按钮</button>
          <input aria-label="站内搜索">
        </header>
        <div style="height:2000px">背景正文</div>
        <nav role="navigation"
             style="position:fixed;top:48px;left:0;width:100%;height:36px">
          <a href="#menu">菜单链接</a>
        </nav>
        <footer role="contentinfo"
                style="position:fixed;bottom:0;left:0;width:100%;height:48px">
          <a href="#about">底部链接</a>
          <button>底部按钮</button>
        </footer>
        <div style="position:fixed;bottom:0;left:0;width:100%;height:32px">
          <button>工具栏按钮</button>
        </div>
        """
    )
    elements = await DomExtractor().extract(driver_page)
    names = {
        "导航链接",
        "导航按钮",
        "站内搜索",
        "菜单链接",
        "底部链接",
        "底部按钮",
        "工具栏按钮",
    }
    for element in elements:
        if element.name in names:
            assert element.container == ""


@pytest.mark.asyncio
async def test_class_name_alone_is_not_treated_as_modal(
    driver_page,
) -> None:
    """仅靠 class 名关键字不能识别为弹层（标准语义/几何规则才生效）。"""
    await driver_page.set_content(
        '<div class="modal-outer-container" '
        'style="position:relative;width:300px;height:120px">'
        "<button>普通按钮</button></div>"
    )
    elements = await DomExtractor().extract(driver_page)
    button = next(
        element for element in elements if element.name == "普通按钮"
    )
    assert button.container == ""


@pytest.mark.asyncio
async def test_nested_scrollables_only_mark_inner_key_container(
    driver_page,
) -> None:
    """嵌套滚动容器只标记最内层关键容器，避免快照刷屏。"""
    await driver_page.set_content(
        """
        <div id="outer" style="height:120px;overflow-y:auto">
          <div style="height:400px">
            <div id="inner" aria-label="内层列表"
                 style="height:60px;overflow-y:auto">
              <div style="height:300px">内容</div>
            </div>
          </div>
        </div>
        """
    )
    elements = await DomExtractor().extract(driver_page)
    by_name = {element.name: element for element in elements}
    assert by_name["内层列表"].is_scrollable is True
    assert not any(
        element.is_scrollable and element.name != "内层列表"
        for element in elements
    )


@pytest.mark.asyncio
async def test_iframe_scroll_container_extracted_with_frame_index(
    driver_page,
) -> None:
    """iframe 内可滚动列表应逐 frame 提取并带 frame_index。"""
    await driver_page.goto((FIXTURES / "iframe_scroll.html").as_uri())
    await driver_page.wait_for_timeout(300)
    elements = await DomExtractor().extract(driver_page)
    scroll_box = next(
        element for element in elements if element.name == "框架列表"
    )
    assert scroll_box.is_scrollable is True
    assert scroll_box.frame_index == 1
    assert scroll_box.scroll_info.startswith("y=0/")


def test_format_elements_marks_scrollable_container() -> None:
    """可滚动容器应渲染 |SCROLL| 标记与滚动位置摘要。"""
    text = format_elements(
        [
            ElementDescriptor(
                ref="e1",
                role="region",
                name="条目列表",
                tag="div",
                is_scrollable=True,
                scroll_info="y=0/1234",
            ),
            ElementDescriptor(
                ref="e2",
                role="button",
                name="确认",
                tag="button",
            ),
        ]
    )
    lines = text.splitlines()
    assert "|SCROLL|" in lines[0]
    assert "scroll=y=0/1234" in lines[0]
    assert "|SCROLL|" not in lines[1]


def test_system_prompt_mentions_scroll_marker_and_dialog_rules() -> None:
    """系统提示词应说明 |SCROLL| 标记、弹层内滚动与直接点击规则。"""
    assert "|SCROLL|" in SYSTEM_PROMPT
    assert "没有 `|SCROLL|` 标记的元素不要假设可滚动" in SYSTEM_PROMPT
    assert "弹层内容未全部出现时可" in SYSTEM_PROMPT
    assert "不必先" in SYSTEM_PROMPT and "反复滚动" in SYSTEM_PROMPT
    lower = SYSTEM_PROMPT.lower()
    for marker in ("moodle", "dolibarr", "suitecrm", "snipe", "oxd-"):
        assert marker not in lower
