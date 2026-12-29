"""iframe 快照帧信息、按 frame 提取与读取能力集成测试。"""

import json
from pathlib import Path

import pytest

from artemis_web.agents.flash.finish_checker import FinishVerdict
from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.llm.schemas import FinishAction
from artemis_web.perception.custom_js import CustomJsExtractor

FIXTURES = Path(__file__).parents[1] / "fixtures" / "demo_site"
PROJECT_ROOT = Path(__file__).parents[2]


async def _open_nested_frames(driver) -> None:
    await driver.page.goto((FIXTURES / "nested_iframe.html").as_uri())
    await driver.page.wait_for_load_state("load")
    await driver.page.wait_for_timeout(500)


def _frames_by_name(snapshot) -> dict:
    return {frame.name: frame for frame in snapshot.frames if frame.name}


@pytest.mark.asyncio
async def test_snapshot_collects_nested_frame_metadata(driver) -> None:
    """快照应记录父子关系、name/id/src/srcdoc/url/bbox，且 frame_index 对齐。"""
    await _open_nested_frames(driver)
    snapshot = await driver.snapshot()
    frames = _frames_by_name(snapshot)
    assert {"outer", "inner", "srcdoc-frame"} <= set(frames)
    main = snapshot.frames[0]
    assert main.frame_index == 0
    assert main.parent_frame_index is None
    assert main.depth == 0

    outer = frames["outer"]
    assert outer.parent_frame_index == 0
    assert outer.depth == 1
    assert outer.id == "outer-frame"
    assert outer.src == "nested_outer.html"
    assert outer.url.endswith("nested_outer.html")
    assert outer.bbox is not None
    assert outer.bbox.width > 0

    inner = frames["inner"]
    assert inner.parent_frame_index == outer.frame_index
    assert inner.depth == 2
    assert inner.id == "inner-frame"
    assert inner.src == "nested_inner.html"
    assert inner.url.endswith("nested_inner.html")

    srcdoc = frames["srcdoc-frame"]
    assert srcdoc.parent_frame_index == 0
    assert "SRC" in srcdoc.srcdoc
    assert srcdoc.src == ""

    page_frames = driver.page.frames
    for descriptor in snapshot.frames:
        assert 0 <= descriptor.frame_index < len(page_frames)
        assert page_frames[descriptor.frame_index].url == descriptor.url


@pytest.mark.asyncio
async def test_builtin_extractor_sets_frame_index_and_clicks_in_frame(
    driver,
) -> None:
    """内置提取器应为各 frame 元素标记正确 frame_index，并可跨 frame 点击。"""
    await _open_nested_frames(driver)
    snapshot = await driver.snapshot()
    frames = _frames_by_name(snapshot)
    by_name = {element.name: element for element in snapshot.elements}
    assert by_name["主页面按钮"].frame_index == 0
    assert by_name["外框按钮"].frame_index == frames["outer"].frame_index
    assert by_name["内框按钮"].frame_index == frames["inner"].frame_index
    assert by_name["SRC按钮"].frame_index == frames["srcdoc-frame"].frame_index

    inner_element = by_name["内框按钮"]
    await driver.click(inner_element)
    inner_frame = driver.page.frames[inner_element.frame_index]
    assert "内框已点" in await inner_frame.locator("button").inner_text()


@pytest.mark.asyncio
async def test_fill_and_read_inside_iframe_by_frame_index(driver) -> None:
    """iframe 内输入框应按 frame_index 定位、填写与读取，且 ref 跨快照复用。"""
    await _open_nested_frames(driver)
    snapshot = await driver.snapshot()
    frames = _frames_by_name(snapshot)
    input_element = next(
        element
        for element in snapshot.elements
        if element.name == "内框输入框"
    )
    assert input_element.frame_index == frames["inner"].frame_index
    await driver.fill(input_element, "iframe-value")
    assert (
        await driver.read(kind="value", element=input_element)
        == "iframe-value"
    )
    second = await driver.snapshot()
    reused = next(
        element
        for element in second.elements
        if element.name == "内框输入框"
    )
    assert reused.ref == input_element.ref
    assert reused.frame_index == input_element.frame_index


@pytest.mark.asyncio
async def test_custom_js_extracts_elements_per_frame_without_duplicates(
    driver,
) -> None:
    """custom_js 模式应逐 frame 执行脚本，元素带正确 frame_index 且可定位。"""
    await _open_nested_frames(driver)
    js_source = (
        PROJECT_ROOT / "filters" / "custom_extractor.js"
    ).read_text(encoding="utf-8")
    driver._custom_js_extractor = CustomJsExtractor(
        js_source=js_source,
        empty_timeout_seconds=1.0,
        max_frames=20,
        max_frame_depth=3,
    )
    snapshot = await driver.snapshot()
    assert snapshot.extraction_mode == "custom_js"
    frames = _frames_by_name(snapshot)
    elements = snapshot.elements
    names = [element.name for element in elements]
    assert names.count("内框按钮") == 1
    assert names.count("外框按钮") == 1
    assert names.count("主页面按钮") == 1

    by_name = {element.name: element for element in elements}
    assert by_name["主页面按钮"].frame_index == 0
    assert by_name["外框按钮"].frame_index == frames["outer"].frame_index
    assert by_name["内框按钮"].frame_index == frames["inner"].frame_index
    assert by_name["SRC按钮"].frame_index == frames["srcdoc-frame"].frame_index

    inner_element = by_name["内框按钮"]
    await driver.click(inner_element)
    inner_frame = driver.page.frames[inner_element.frame_index]
    assert "内框已点" in await inner_frame.locator("button").inner_text()


@pytest.mark.asyncio
async def test_read_frame_metadata_and_iframe_attributes(driver) -> None:
    """read(kind=frame) 与 iframe 属性读取应返回元数据与完整 srcdoc。"""
    await _open_nested_frames(driver)
    frames = _frames_by_name(await driver.snapshot())
    outer_index = frames["outer"].frame_index
    inner_index = frames["inner"].frame_index
    srcdoc_index = frames["srcdoc-frame"].frame_index

    all_frames = json.loads(await driver.read(kind="frame"))
    assert isinstance(all_frames, list)
    assert {item["frame_index"] for item in all_frames} >= {
        0,
        outer_index,
        inner_index,
        srcdoc_index,
    }
    outer_item = next(
        item for item in all_frames if item["frame_index"] == outer_index
    )
    assert outer_item["parent_frame_index"] == 0
    assert outer_item["name"] == "outer"
    assert outer_item["src"] == "nested_outer.html"

    single = json.loads(
        await driver.read(kind="frame", frame_index=inner_index)
    )
    assert len(single) == 1
    assert single[0]["name"] == "inner"
    assert single[0]["parent_frame_index"] == outer_index

    assert (
        await driver.read(
            kind="attribute",
            frame_index=outer_index,
            attribute="name",
        )
        == "outer"
    )
    assert (
        await driver.read(
            kind="attribute",
            frame_index=outer_index,
            attribute="id",
        )
        == "outer-frame"
    )
    assert (
        await driver.read(
            kind="attribute",
            frame_index=outer_index,
            attribute="src",
        )
        == "nested_outer.html"
    )
    srcdoc_value = await driver.read(
        kind="attribute",
        frame_index=srcdoc_index,
        attribute="srcdoc",
    )
    assert "SRC按钮" in srcdoc_value

    inner_text = await driver.read(kind="text", frame_index=inner_index)
    assert "内框按钮" in inner_text


@pytest.mark.asyncio
async def test_collect_frames_respects_count_and_depth_limits(driver) -> None:
    """frame 元数据收集应遵守最大数量与最大深度限制。"""
    await _open_nested_frames(driver)
    limited = await driver.collect_frames(max_frames=2)
    assert len(limited) == 2
    shallow = await driver.collect_frames(max_depth=1)
    names = {frame.name for frame in shallow}
    assert "outer" in names
    assert "inner" not in names


@pytest.mark.asyncio
async def test_finish_check_receives_frame_evidence(driver, fake_llm) -> None:
    """完成校验应拿到 frames 元数据摘要与 frame 文本读取结果。"""

    class CapturingChecker:
        def __init__(self) -> None:
            self.kwargs: dict = {}

        async def check(self, **kwargs) -> FinishVerdict:
            self.kwargs = kwargs
            return FinishVerdict(completed=True)

    await _open_nested_frames(driver)
    snapshot = await driver.snapshot()
    checker = CapturingChecker()
    runner = FlashRunner(
        driver=driver,
        llm=fake_llm,
        finish_checker=checker,  # type: ignore[arg-type]
    )
    verdict = await runner._verify_finish(
        goal="验证 iframe 内容",
        action=FinishAction(status="success", summary="完成"),
        snapshot=snapshot,
    )
    assert verdict.completed is True
    frames_text = str(checker.kwargs.get("frames_text") or "")
    assert "iframe" in frames_text
    assert "outer" in frames_text
    assert "inner" in frames_text
    assert "nested_outer.html" in frames_text
    assert "内框按钮" in frames_text
