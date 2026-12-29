"""弹层、容器与 iframe 滚动行为集成测试。"""

from pathlib import Path

import pytest

from artemis_web.constants import ErrorType
from artemis_web.drivers.types import ActionError, ScrollResult
from artemis_web.perception.extractor import DomExtractor

FIXTURES = Path(__file__).parents[1] / "fixtures" / "demo_site"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("fixture_name", "list_selector"),
    [
        ("dialog_scroll.html", "#dialog-scroll"),
        ("fixed_modal_scroll.html", "#fixed-list"),
    ],
)
async def test_no_ref_scroll_hits_modal_scroll_container(
    driver,
    fixture_name: str,
    list_selector: str,
) -> None:
    """无 ref 滚动应命中弹层内滚动容器，不滚动背景页面。"""
    await driver.page.goto((FIXTURES / fixture_name).as_uri())
    await driver.page.wait_for_timeout(100)
    result = await driver.scroll("down", delta_y=200)
    assert isinstance(result, ScrollResult)
    assert result.is_applied is True
    assert result.scroll_top == 200
    assert await driver.page.evaluate(
        f"document.querySelector('{list_selector}').scrollTop"
    ) == 200
    assert await driver.page.evaluate("window.scrollY") == 0


@pytest.mark.asyncio
async def test_ref_scroll_climbs_to_nearest_scrollable_ancestor(
    driver,
) -> None:
    """对非滚动子元素滚动应上溯最近可滚动祖先并在该容器生效。"""
    await driver.page.goto(
        (FIXTURES / "dialog_scroll.html").as_uri()
    )
    await driver.page.wait_for_timeout(100)
    elements = await DomExtractor().extract(driver.page)
    intro = next(
        element
        for element in elements
        if element.name.startswith("列表说明")
    )
    assert intro.is_scrollable is False
    result = await driver.scroll("down", element=intro, delta_y=220)
    assert result.is_applied is True
    assert result.scroll_top == 220
    assert await driver.page.evaluate(
        "document.querySelector('#dialog-scroll').scrollTop"
    ) == 220
    assert await driver.page.evaluate("window.scrollY") == 0


@pytest.mark.asyncio
async def test_ref_scroll_non_scrollable_returns_failure_hint(driver) -> None:
    """目标及其祖先都不可滚动时应返回明确失败提示。"""
    await driver.page.set_content("<p>短页面</p><button>按钮</button>")
    elements = await DomExtractor().extract(driver.page)
    button = next(
        element for element in elements if element.name == "按钮"
    )
    result = await driver.scroll("down", element=button, delta_y=120)
    assert result.is_applied is False
    assert "该元素及其祖先不可滚动" in result.message
    assert "read" in result.message


@pytest.mark.asyncio
async def test_to_top_bottom_prefers_modal_scroll_container(driver) -> None:
    """to=top/bottom 应优先滚动弹层内可滚动容器而不滚背景页。"""
    await driver.page.goto(
        (FIXTURES / "dialog_scroll.html").as_uri()
    )
    await driver.page.wait_for_timeout(100)
    down = await driver.scroll("down", to="bottom")
    assert down.is_applied is True
    inner_bottom = await driver.page.evaluate(
        "document.querySelector('#dialog-scroll').scrollTop"
    )
    assert inner_bottom > 0
    assert await driver.page.evaluate("window.scrollY") == 0
    up = await driver.scroll("up", to="top")
    assert up.is_applied is True
    assert await driver.page.evaluate(
        "document.querySelector('#dialog-scroll').scrollTop"
    ) == 0
    assert await driver.page.evaluate("window.scrollY") == 0


@pytest.mark.asyncio
async def test_scroll_feedback_distinguishes_applied_and_boundary(
    driver,
) -> None:
    """有效滚动应返回位置变化，边界重复滚动应返回明确无效提示。"""
    await driver.page.goto(
        (FIXTURES / "dialog_scroll.html").as_uri()
    )
    await driver.page.wait_for_timeout(100)
    effective = await driver.scroll("down", delta_y=180)
    assert effective.is_applied is True
    assert effective.scroll_top == 180
    assert "滚动已生效" in effective.message
    assert "scrollTop=180/" in effective.message

    await driver.scroll("down", to="bottom")
    boundary = await driver.scroll("down", delta_y=200)
    assert boundary.is_applied is False
    assert "滚动未生效" in boundary.message
    assert "已到边界或不可滚动" in boundary.message
    assert "read" in boundary.message


@pytest.mark.asyncio
async def test_iframe_scroll_uses_frame_context_and_signature(driver) -> None:
    """iframe 内滚动应在对应 frame 执行并计入滚动签名。"""
    await driver.page.goto(
        (FIXTURES / "iframe_scroll.html").as_uri()
    )
    await driver.page.wait_for_timeout(300)
    before = await driver._scroll_signature(driver.page)
    result = await driver.scroll("down", delta_y=200)
    assert result.is_applied is True
    assert result.frame_index == 1
    assert result.scroll_top == 200
    frame = driver.page.frames[1]
    assert await frame.evaluate(
        "document.querySelector('#frame-list').scrollTop"
    ) == 200
    after = await driver._scroll_signature(driver.page)
    assert after != before
    assert "f1:" in after

    elements = await DomExtractor().extract(driver.page)
    intro = next(
        element
        for element in elements
        if element.name.startswith("框架列表说明")
    )
    ref_result = await driver.scroll("down", element=intro, delta_y=160)
    assert ref_result.is_applied is True
    assert ref_result.frame_index == 1
    assert await frame.evaluate(
        "document.querySelector('#frame-list').scrollTop"
    ) == 360


@pytest.mark.asyncio
async def test_fixed_bars_with_links_and_buttons_are_not_modal(driver) -> None:
    """贴顶/贴底固定导航条与工具栏不应被误判为弹层。"""
    bars = [
        (
            '<header style="position:fixed;top:0;left:0;width:100%;'
            'height:48px;background:#fff">'
            '<input aria-label="站内搜索"><button>搜索</button></header>'
        ),
        (
            '<nav role="navigation" style="position:fixed;top:0;left:0;'
            'width:100%;height:48px;background:#fff">'
            '<a href="#home">首页</a><button>菜单</button></nav>'
        ),
        (
            '<footer role="contentinfo" style="position:fixed;bottom:0;'
            'left:0;width:100%;height:48px;background:#fff">'
            '<a href="#about">关于</a><button>帮助</button></footer>'
        ),
        (
            '<div style="position:fixed;top:0;left:0;width:100%;'
            'height:48px;background:#fff">'
            '<a href="#top">顶部链接</a><button>顶部按钮</button></div>'
        ),
        (
            '<div style="position:fixed;bottom:0;left:0;width:100%;'
            'height:48px;background:#fff">'
            '<a href="#bottom">底部链接</a><button>底部按钮</button></div>'
        ),
    ]
    for bar in bars:
        await driver.page.set_content(
            f"""
            <style>body {{ margin: 0; }}</style>
            {bar}
            <main style="padding: 60px 0">
              <p>背景正文标记</p>
              <div style="height: 2400px">背景长内容</div>
            </main>
            """
        )
        await driver.page.evaluate("window.scrollTo(0, 0)")
        text = await driver.read(kind="text")
        assert "背景正文标记" in text
        result = await driver.scroll("down", delta_y=200)
        assert result.is_applied is True
        assert await driver.page.evaluate("window.scrollY") > 0


@pytest.mark.asyncio
async def test_semantic_dialog_without_scrollable_does_not_scroll_background(
    driver,
) -> None:
    """语义弹层内无可滚动容器时返回明确提示且不滚动背景页。"""
    await driver.page.set_content(
        """
        <style>body { margin: 0; height: 2400px; }</style>
        <dialog open style="width: 300px">
          <p>短弹层</p><button>确认</button>
        </dialog>
        <div style="height: 2200px">背景长内容</div>
        """
    )
    result = await driver.scroll("down", delta_y=200)
    assert result.is_applied is False
    assert "弹层内没有可滚动容器" in result.message
    assert await driver.page.evaluate("window.scrollY") == 0


@pytest.mark.asyncio
async def test_geometry_modal_without_scrollable_falls_back_to_page_scroll(
    driver,
) -> None:
    """仅几何兜底弹层内无可滚动容器时应回退到页面滚动。"""
    await driver.page.set_content(
        """
        <style>body { margin: 0; height: 2400px; }</style>
        <div style="height: 2200px">背景长内容</div>
        <div style="position: fixed; left: 50%; top: 50%;
                    transform: translate(-50%, -50%);
                    width: 300px; height: 160px; background: #fff">
          <p>无 ARIA 弹层面板</p>
          <button>关闭</button>
        </div>
        """
    )
    result = await driver.scroll("down", delta_y=200)
    assert result.is_applied is True
    assert await driver.page.evaluate("window.scrollY") > 0


@pytest.mark.asyncio
async def test_read_text_returns_unified_modal_content(driver) -> None:
    """read(kind=text) 应通过通用弹层识别读取弹层正文。"""
    await driver.page.goto(
        (FIXTURES / "fixed_modal_scroll.html").as_uri()
    )
    await driver.page.wait_for_timeout(100)
    text = await driver.read(kind="text")
    assert "固定弹层标题" in text
    assert "固定条目 1" in text
    assert "背景按钮" not in text


@pytest.mark.asyncio
async def test_background_covered_by_fixed_overlay(driver) -> None:
    """无 ARIA 通用固定弹层同样能识别背景点击被遮挡。"""
    await driver.page.goto(
        (FIXTURES / "fixed_modal_scroll.html").as_uri()
    )
    await driver.page.wait_for_timeout(100)
    elements = await DomExtractor().extract(driver.page)
    background = next(
        element for element in elements if element.name == "背景按钮"
    )
    with pytest.raises(ActionError) as exc_info:
        await driver.click(background)
    assert exc_info.value.error_type == ErrorType.COVERED
    assert "弹窗" in exc_info.value.message or "弹层" in exc_info.value.message
