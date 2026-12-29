"""执行报告单元测试。"""

import json
from html.parser import HTMLParser
from pathlib import Path

from artemis_web.reporting import write_reports
from artemis_web.reporting.builder import (
    build_artifacts,
    build_report_model_from_data,
)
from artemis_web.reporting.html import render_html, render_html_report
from artemis_web.reporting.markdown import (
    render_markdown,
    render_output_markdown_from_data,
)


def test_markdown_report_contains_steps() -> None:
    """Markdown 报告应包含任务信息与步骤。"""
    status = {"task_id": "t1", "status": "success", "goal": "登录"}
    steps = [
        {
            "index": 1,
            "action": {"action": "click", "ref": "e1"},
            "result": {"status": "ok"},
        }
    ]
    text = render_markdown(status=status, steps=steps)
    assert "# 任务报告" in text
    assert "登录" in text
    assert "click" in text


def test_html_report_contains_task_id() -> None:
    """HTML 报告应包含任务 ID。"""
    status = {"task_id": "t1", "status": "success", "goal": "登录"}
    html = render_html(status=status, steps=[])
    assert "t1" in html
    assert "任务报告" in html


def test_output_markdown_matches_artemis_sections() -> None:
    """ARTEMIS 式报告应包含 Status/Evidence/Ledger 等区块。"""
    status = {
        "task_id": "t1",
        "status": "success",
        "goal": "登录",
        "model": "gpt-4o-mini",
        "browser_engine": "chromium",
        "headless": True,
        "duration_ms": 1200,
        "prompt_tokens": 100,
        "completion_tokens": 20,
        "total_tokens": 120,
    }
    steps = [
        {
            "index": 1,
            "action": {
                "action": "assert",
                "kind": "url_contains",
                "value": "/dashboard",
            },
            "result": {"status": "ok", "message": "断言通过"},
            "assertion": {
                "kind": "url_contains",
                "expected": "/dashboard",
                "actual": "https://x/dashboard",
                "status": "passed",
            },
            "perception": {"extracted_count": 3},
            "after_url": "https://x/dashboard",
            "duration_ms": 100,
        }
    ]
    text = render_output_markdown_from_data(status=status, steps=steps)
    for section in (
        "## Status",
        "## Evidence",
        "## Explanation",
        "## Verification Ledger",
        "## Test Summary",
        "## Environment",
        "## Artifacts",
    ):
        assert section in text
    assert "passed: 1" in text
    assert "/dashboard" in text


def test_report_includes_alerts(tmp_path: Path) -> None:
    """报告应包含页面提示区块。"""
    status = {"task_id": "t1", "status": "failed", "goal": "登录"}
    steps = [
        {
            "index": 1,
            "action": {"action": "click"},
            "result": {"status": "error", "message": "登录失败"},
            "alerts": [
                {
                    "text": "用户名或密码错误",
                    "level": "error",
                    "selector": ".alert-error",
                }
            ],
        }
    ]
    (tmp_path / "status.json").write_text(
        json.dumps(status),
        encoding="utf-8",
    )
    (tmp_path / "trace.json").write_text(
        json.dumps(steps, ensure_ascii=False),
        encoding="utf-8",
    )
    write_reports(tmp_path)
    text = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "页面提示" in text
    assert "用户名或密码错误" in text


def test_write_reports_creates_files(tmp_path: Path) -> None:
    """应把报告写入任务目录。"""
    (tmp_path / "status.json").write_text(
        json.dumps({"task_id": "t1", "status": "success", "goal": "登录"}),
        encoding="utf-8",
    )
    (tmp_path / "trace.json").write_text("[]", encoding="utf-8")
    markdown_path, html_path = write_reports(tmp_path)
    assert markdown_path.exists()
    assert html_path.exists()
    assert (tmp_path / "notes" / "output.md").exists()
    assert (tmp_path / "report.json").exists()
    report_json = json.loads(
        (tmp_path / "report.json").read_text(encoding="utf-8")
    )
    assert report_json["status_label"] == "SUCCESS"



def test_video_artifacts_prefer_active_page(tmp_path: Path) -> None:
    """多标签页录屏应优先展示当前活动页面对应的视频。"""
    video_dir = tmp_path / "playwright" / "video"
    video_dir.mkdir(parents=True)
    (video_dir / "page_old.webm").write_bytes(b"old")
    (video_dir / "page_new.webm").write_bytes(b"new")
    (tmp_path / "playwright" / "videos.json").write_text(
        json.dumps(
            {
                "videos": [
                    {
                        "file": "video/page_old.webm",
                        "url": "https://x.test/old",
                        "is_active": False,
                    },
                    {
                        "file": "video/page_new.webm",
                        "url": "https://x.test/new",
                        "is_active": True,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    artifacts = build_artifacts(tmp_path)
    assert artifacts["video"] == "playwright/video/page_new.webm"
    assert artifacts["video_2"] == "playwright/video/page_old.webm"


def test_video_artifacts_fallback_to_latest(tmp_path: Path) -> None:
    """没有录屏清单时退回到修改时间最新的视频。"""
    import os

    video_dir = tmp_path / "playwright" / "video"
    video_dir.mkdir(parents=True)
    old = video_dir / "page_old.webm"
    new = video_dir / "page_new.webm"
    old.write_bytes(b"old")
    new.write_bytes(b"new")
    os.utime(old, (1000, 1000))
    os.utime(new, (2000, 2000))
    artifacts = build_artifacts(tmp_path)
    assert artifacts["video"] == "playwright/video/page_new.webm"


def test_video_artifacts_skip_empty_and_missing_files(
    tmp_path: Path,
) -> None:
    """清单与兜底扫描都不引用空文件或缺失文件。"""
    video_dir = tmp_path / "playwright" / "video"
    video_dir.mkdir(parents=True)
    (video_dir / "empty.webm").write_bytes(b"")
    (video_dir / "valid.webm").write_bytes(b"video")
    (tmp_path / "playwright" / "videos.json").write_text(
        json.dumps(
            {
                "videos": [
                    {
                        "file": "video/empty.webm",
                        "url": "https://x.test/empty",
                        "is_active": True,
                    },
                    {
                        "file": "video/missing.webm",
                        "url": "https://x.test/missing",
                        "is_active": False,
                    },
                    {
                        "file": "video/valid.webm",
                        "url": "https://x.test/valid",
                        "is_active": False,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    artifacts = build_artifacts(tmp_path)
    assert artifacts["video"] == "playwright/video/valid.webm"
    assert "video_2" not in artifacts

    (tmp_path / "playwright" / "videos.json").unlink()
    (video_dir / "valid.webm").unlink()
    assert "video" not in build_artifacts(tmp_path)


def _timed_steps() -> list[dict]:
    return [
        {
            "index": 1,
            "action": {"action": "click", "ref": "e1"},
            "target": {"role": "button", "name": "登录"},
            "strategy": "role_exact",
            "result": {"status": "ok"},
            "duration_ms": 3000,
            "timings": {
                "snapshot_ms": 500,
                "llm_ms": 1000,
                "screenshot_ms": 100,
                "action_ms": 1200,
                "feedback_ms": 800,
            },
        },
        {
            "index": 2,
            "action": {"action": "fill", "ref": "e2"},
            "target": {"role": "textbox", "name": "用户名"},
            "strategy": "label",
            "result": {"status": "ok"},
            "duration_ms": 1000,
            "timings": {
                "snapshot_ms": 200,
                "llm_ms": 300,
                "screenshot_ms": 50,
                "action_ms": 400,
                "feedback_ms": 0,
            },
        },
    ]


def test_builder_performance_summary() -> None:
    """报告应汇总各阶段耗时并挑选最慢步骤。"""
    model = build_report_model_from_data(
        status={"task_id": "t", "status": "success"},
        steps=_timed_steps(),
    )
    assert model.performance.has_timings is True
    assert model.performance.snapshot_ms == 700
    assert model.performance.llm_ms == 1300
    assert model.performance.action_ms == 800
    assert model.performance.feedback_ms == 800
    assert model.performance.total_ms == 4000
    assert model.performance.slowest_steps[0].index == 1


def test_html_report_uses_chinese_labels() -> None:
    """动作、状态与定位策略应显示中文。"""
    html = render_html(
        status={"task_id": "t", "status": "success"},
        steps=_timed_steps(),
    )
    assert "点击" in html
    assert "成功" in html
    assert "角色精确" in html
    assert "快照" in html
    assert "反馈等待" in html
    assert "<details open>" in html


def test_html_report_hides_empty_sections() -> None:
    """没有提示、断言与 timings 时不应渲染对应面板。"""
    html = render_html(
        status={"task_id": "t", "status": "success"},
        steps=[],
    )
    assert 'id="alerts"' not in html
    assert 'id="assertions"' not in html
    assert 'id="performance"' not in html


def test_html_report_embeds_video(tmp_path: Path) -> None:
    """活动页面录屏应以内嵌播放器展示。"""
    video_dir = tmp_path / "playwright" / "video"
    video_dir.mkdir(parents=True)
    (video_dir / "page_new.webm").write_bytes(b"video")
    (tmp_path / "playwright" / "videos.json").write_text(
        json.dumps(
            {
                "videos": [
                    {
                        "file": "video/page_new.webm",
                        "url": "https://x.test",
                        "is_active": True,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    model = build_report_model_from_data(
        status={"task_id": "t", "status": "success"},
        steps=_timed_steps(),
        task_dir=tmp_path,
    )
    html = render_html_report(report=model)
    assert "<video" in html
    assert "playwright/video/page_new.webm" in html


def test_report_title_derived_from_goal() -> None:
    """报告名称应从目标首行推导，URL 任务使用站点名。"""
    model = build_report_model_from_data(
        status={
            "task_id": "t1",
            "goal": "1.访问网址：https://www.youlu.com，关闭弹窗",
        },
        steps=[],
    )
    assert model.report_title == "youlu.com 自动化任务"


def test_long_failed_message_is_collapsible_and_open() -> None:
    """失败步骤的长消息应默认展开完整内容。"""
    message = (
        "失败[unknown]：勾选检查 e163 失败\nCall log:\n"
        + "  - waiting for locator(\"xpath=/html[1]/body[1]/div[16]/"
        + "x" * 400
    )
    html = render_html(
        status={"task_id": "t", "status": "failed"},
        steps=[
            {
                "index": 1,
                "action": {"action": "assert", "kind": "checked"},
                "result": {"status": "error", "message": message},
                "target": {},
            }
        ],
    )
    assert "展开完整内容" in html
    assert '<details class="long-text" open>' in html
    assert "…" in html


def test_html_contains_lightbox_and_task_info(tmp_path: Path) -> None:
    """报告应包含灯箱、任务信息卡片与截图触发点。"""
    screenshots = tmp_path / "screenshots"
    screenshots.mkdir()
    (screenshots / "0001.png").write_bytes(b"png")
    model = build_report_model_from_data(
        status={"task_id": "t", "status": "success", "goal": "登录"},
        steps=_timed_steps()[:1],
        task_dir=tmp_path,
    )
    html = render_html_report(report=model)
    assert 'id="lightbox"' in html
    assert 'id="lightbox-close"' in html
    assert 'id="lightbox-prev"' in html
    assert 'id="lightbox-next"' in html
    assert 'id="lightbox-counter"' in html
    assert 'id="lightbox-title"' in html
    assert 'data-lightbox="screenshots/0001.png"' in html
    assert 'data-step="1"' in html
    assert 'data-action="点击"' in html
    assert 'id="task-info"' in html
    assert "任务目标" in html


def test_finish_check_is_shown_as_interception() -> None:
    """完成校验拦截应显示为校验拦截并保留原因与缺失项。"""
    html = render_html(
        status={"task_id": "t", "status": "success"},
        steps=[
            {
                "index": 3,
                "action": {
                    "action": "finish_check",
                    "completed": False,
                    "reason": "轨迹中没有上传动作",
                    "missing": ["上传图片", "提交表单"],
                },
                "result": {
                    "status": "error",
                    "message": "完成校验未通过：轨迹中没有上传动作",
                },
            }
        ],
    )
    assert 'class="step is-intercept"' in html
    assert 'data-status="intercepted"' in html
    assert "校验拦截" in html
    assert "校验拦截原因" in html
    assert "轨迹中没有上传动作" in html
    assert "缺少的证据" in html
    assert "上传图片" in html
    assert "提交表单" in html
    assert "status-intercepted" in html


def test_report_shows_batch_sub_actions() -> None:
    """批量动作应在步骤中展示子动作列表。"""
    html = render_html(
        status={"task_id": "t", "status": "success"},
        steps=[
            {
                "index": 1,
                "action": {
                    "action": "batch",
                    "steps": [
                        {
                            "action": "fill",
                            "ref": "e1",
                            "text": "admin",
                        },
                        {"action": "click", "ref": "e2"},
                    ],
                },
                "targets": [
                    {"role": "textbox", "name": "用户名"},
                    {"role": "button", "name": "登录"},
                ],
                "target": {},
                "result": {"status": "ok"},
            }
        ],
    )
    assert "批量操作" in html
    assert "sub-actions" in html
    assert "填写" in html
    assert "用户名" in html


def test_report_shows_failure_scene_evidence() -> None:
    """失败现场应在 Markdown 与 HTML 报告中展示证据链接。"""
    status = {
        "task_id": "t1",
        "status": "failed",
        "goal": "打开页面",
        "error": "custom_js_error",
        "failure_scene": {
            "url": "https://example.test/slow",
            "title": "慢页面",
            "screenshot": "screenshots/failure_snapshot.png",
            "dom_html": "dom/failure_snapshot.html",
            "metadata": "dom/failure_snapshot.json",
            "html_truncated": False,
            "errors": ["页面已关闭"],
        },
    }
    markdown = render_markdown(status=status, steps=[])
    assert "## 失败现场" in markdown
    assert "https://example.test/slow" in markdown
    assert "screenshots/failure_snapshot.png" in markdown
    assert "dom/failure_snapshot.html" in markdown
    html = render_html(status=status, steps=[])
    assert 'id="failure-scene"' in html
    assert "失败现场" in html
    assert "screenshots/failure_snapshot.png" in html
    assert "dom/failure_snapshot.html" in html
    assert "页面已关闭" in html


_VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}


class _ReportParser(HTMLParser):
    """解析报告 DOM，收集标签、article 属性与脚本内容。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[str] = []
        self.articles: list[dict] = []
        self.script_texts: list[str] = []
        self._current: dict | None = None
        self._depth = 0
        self._in_script = False

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        self.tags.append(tag)
        if tag == "script":
            self._in_script = True
        if tag == "article":
            self._current = {
                "id": dict(attrs).get("id", ""),
                "attrs": dict(attrs),
                "text": [],
            }
            self.articles.append(self._current)
            self._depth = 0
        if self._current is not None and tag not in _VOID_TAGS:
            self._depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            self._in_script = False
        if self._current is not None and tag not in _VOID_TAGS:
            self._depth -= 1
            if self._depth <= 0:
                self._current = None
                self._depth = 0

    def handle_data(self, data: str) -> None:
        if self._in_script:
            self.script_texts.append(data)
        if self._current is not None:
            self._current["text"].append(data)


def _frame_message(*, srcdocs: list[str]) -> str:
    """构造 read(kind="frame") 的 JSON 消息。"""
    frames = [
        {
            "frame_index": 0,
            "parent_frame_index": None,
            "depth": 0,
            "name": "",
            "id": "",
            "src": "",
            "srcdoc": "",
            "url": "https://example.test/nested-frames/",
            "bbox": None,
        }
    ]
    for frame_index, srcdoc in enumerate(srcdocs, start=1):
        frames.append(
            {
                "frame_index": frame_index,
                "parent_frame_index": 0,
                "depth": 1,
                "name": f"frame-{frame_index}",
                "id": f"frame-{frame_index}",
                "src": "",
                "srcdoc": srcdoc,
                "url": "about:srcdoc",
                "bbox": {
                    "x": 10.0,
                    "y": 20.0,
                    "width": 300.0,
                    "height": 100.0,
                },
            }
        )
    return "读取结果：" + json.dumps(frames, ensure_ascii=False)


def test_html_report_escapes_message_and_attributes() -> None:
    """消息中的标签与引号必须转义，不能注入节点或打断属性。"""
    injection = '"</div><script>alert(1)</script><html><body>x</body></html>'
    html = render_html(
        status={"task_id": "t", "status": "failed", "goal": "转义"},
        steps=[
            {
                "index": 1,
                "action": {"action": "click", "ref": "e1"},
                "result": {"status": "error", "message": injection},
            }
        ],
    )
    assert "<script>alert(1)</script>" not in html
    assert "<html><body>x</body></html>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html

    parser = _ReportParser()
    parser.feed(html)
    assert parser.tags.count("html") == 1
    assert parser.tags.count("body") == 1
    assert len(
        [tag for tag in parser.tags if tag == "script"]
    ) == 1
    assert "alert(1)" not in "".join(parser.script_texts)
    assert len(parser.articles) == 1
    article = parser.articles[0]
    assert article["id"] == "step-1"
    assert set(article["attrs"]) == {
        "class",
        "id",
        "data-status",
        "data-assertion-failed",
        "data-search",
    }
    assert "alert(1)" in article["attrs"]["data-search"]
    assert "</div>" not in article["attrs"]["data-search"]


def test_frame_read_report_keeps_article_dom_intact() -> None:
    """多 frame 读取结果不应破坏 article 结构或泄漏到其他步骤。"""
    srcdoc_top = (
        "\n<html><body style=\"background:#fef3c7\">\n"
        "  <h3 id=\"top-heading\">Top Frame</h3>\n"
        f"  {'x' * 200}TOP-FRAME-TAIL\n"
        "</body></html>"
    )
    srcdoc_left = (
        "\n<html><body><h3 id=\"left-heading\">Left Frame</h3>\n"
        f"  {'y' * 200}LEFT-FRAME-TAIL\n"
        "</body></html>"
    )
    frame_message = _frame_message(srcdocs=[srcdoc_top, srcdoc_left])
    html = render_html(
        status={"task_id": "t", "status": "success", "goal": "Nested Frames"},
        steps=[
            {
                "index": 1,
                "action": {"action": "navigate", "url": "https://x.test"},
                "result": {"status": "ok", "message": "成功"},
            },
            {
                "index": 2,
                "action": {
                    "action": "read",
                    "kind": "frame",
                    "reason": "确认 frame 结构",
                },
                "result": {"status": "ok", "message": frame_message},
            },
            {
                "index": 8,
                "action": {"action": "reload"},
                "result": {"status": "ok", "message": "成功"},
            },
            {
                "index": 9,
                "action": {
                    "action": "read",
                    "kind": "frame",
                    "reason": "确认 frame 结构",
                },
                "result": {"status": "ok", "message": frame_message},
            },
        ],
    )
    assert "TOP-FRAME-TAIL" not in html
    assert "LEFT-FRAME-TAIL" not in html
    assert "srcdoc 共" in html

    parser = _ReportParser()
    parser.feed(html)
    assert parser.tags.count("html") == 1
    assert parser.tags.count("body") == 1
    assert [article["id"] for article in parser.articles] == [
        "step-1",
        "step-2",
        "step-8",
        "step-9",
    ]
    for article in parser.articles:
        assert article["attrs"].get("data-search") is not None
    step1_text = "".join(parser.articles[0]["text"])
    step2_text = "".join(parser.articles[1]["text"])
    step9_text = "".join(parser.articles[3]["text"])
    assert "frame-1" not in step1_text
    assert "Top Frame" not in step1_text
    assert "读取结果" not in step1_text
    assert "读取结果" in step2_text
    assert "frame-1" in step2_text
    assert "读取结果" in step9_text
    assert "frame-1" in step9_text


def test_frame_srcdoc_is_summarized_in_report_only(tmp_path: Path) -> None:
    """srcdoc 仅在报告展示层摘要，完整内容保留在 report.json 与 trace。"""
    srcdoc = (
        "\n<html><body style=\"margin:0;\">\n"
        "  <h3 id=\"top-heading\">Top Frame</h3>\n"
        f"  {'z' * 300}SRCDOC-FULL-TAIL\n"
        "</body></html>"
    )
    status = {
        "task_id": "t1",
        "status": "success",
        "goal": "验证 srcdoc 摘要",
    }
    steps = [
        {
            "index": 1,
            "action": {"action": "read", "kind": "frame"},
            "result": {
                "status": "ok",
                "message": _frame_message(srcdocs=[srcdoc]),
            },
        }
    ]
    model = build_report_model_from_data(status=status, steps=steps)
    step = model.steps[0]
    assert step.message == steps[0]["result"]["message"]
    assert "SRCDOC-FULL-TAIL" in step.message
    assert "SRCDOC-FULL-TAIL" not in step.display_message
    assert f"srcdoc 共 {len(srcdoc)} 字符" in step.display_message
    assert "SRCDOC-FULL-TAIL" not in step.message_preview
    assert len(step.search_text) <= 501

    (tmp_path / "status.json").write_text(
        json.dumps(status, ensure_ascii=False),
        encoding="utf-8",
    )
    (tmp_path / "trace.json").write_text(
        json.dumps(steps, ensure_ascii=False),
        encoding="utf-8",
    )
    trace_before = (tmp_path / "trace.json").read_text(encoding="utf-8")
    write_reports(tmp_path)
    assert (
        (tmp_path / "trace.json").read_text(encoding="utf-8")
        == trace_before
    )
    report_json = json.loads(
        (tmp_path / "report.json").read_text(encoding="utf-8")
    )
    assert "SRCDOC-FULL-TAIL" in report_json["steps"][0]["message"]
    html = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert "SRCDOC-FULL-TAIL" not in html
    assert "srcdoc 共" in html


def test_non_frame_read_message_is_not_rewritten() -> None:
    """普通 read 读取结果即使含 srcdoc 字段也不做 frame 摘要改写。"""
    message = '读取结果：[{"srcdoc": "keep-me", "frame_index": 1}]'
    model = build_report_model_from_data(
        status={"task_id": "t", "status": "success"},
        steps=[
            {
                "index": 1,
                "action": {"action": "read", "kind": "text"},
                "result": {"status": "ok", "message": message},
            }
        ],
    )
    assert model.steps[0].display_message == message


def test_report_search_text_keeps_chinese_and_caps_length() -> None:
    """搜索属性应保留中文与换行消息，并限制总长度。"""
    long_message = "第一行\n第二行 " + "长文本" * 500
    model = build_report_model_from_data(
        status={"task_id": "t", "status": "success"},
        steps=[
            {
                "index": 1,
                "action": {"action": "click", "reason": "点击登录按钮"},
                "target": {"role": "button", "name": "登录"},
                "result": {"status": "ok", "message": long_message},
            }
        ],
    )
    step = model.steps[0]
    assert step.search_text.startswith("1 click 点击")
    assert "点击登录按钮" in step.search_text
    assert len(step.search_text) == 501
    html = render_html_report(report=model)
    assert "第一行\n第二行" in html
    assert "white-space: pre-wrap" in html
    parser = _ReportParser()
    parser.feed(html)
    attrs = parser.articles[0]["attrs"]
    assert len(attrs["data-search"]) == 501
    assert "点击登录按钮" in attrs["data-search"]
