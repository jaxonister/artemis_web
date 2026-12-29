"""报告转义与 frame srcdoc 展示的离线集成测试。"""

import json
from html.parser import HTMLParser
from pathlib import Path

from artemis_web.reporting import write_reports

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
    """解析生成的 report.html，校验 DOM 结构与属性。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[str] = []
        self.articles: list[dict] = []
        self.script_texts: list[str] = []
        self._current: dict | None = None
        self._depth = 0
        self._in_script = False
        self._script_buffer: list[str] = []

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        self.tags.append(tag)
        if tag == "script":
            self._in_script = True
            self._script_buffer = []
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
            self.script_texts.append("".join(self._script_buffer))
        if self._current is not None and tag not in _VOID_TAGS:
            self._depth -= 1
            if self._depth <= 0:
                self._current = None
                self._depth = 0

    def handle_data(self, data: str) -> None:
        if self._in_script:
            self._script_buffer.append(data)
        if self._current is not None:
            self._current["text"].append(data)


def _frame_message(*, count: int = 3, injection: str = "") -> str:
    """构造带长 srcdoc 的多 frame 读取结果。"""
    frames = [
        {
            "frame_index": 0,
            "parent_frame_index": None,
            "depth": 0,
            "name": "",
            "id": "",
            "src": "",
            "srcdoc": "",
            "url": "https://www.testmuai.com/selenium-playground/nested-frames/",
            "bbox": None,
        }
    ]
    for index in range(1, count + 1):
        srcdoc = (
            "\n<html><body style=\"margin:0;background:#fef3c7;\">\n"
            f"  <h3 id=\"frame-{index}-heading\">Top Frame {index}</h3>\n"
            f"  {'p' * 250}SRCDOC-TAIL-{index}{injection}\n"
            "</body></html>"
        )
        frames.append(
            {
                "frame_index": index,
                "parent_frame_index": 0,
                "depth": 1,
                "name": f"frame-{index}",
                "id": f"frame-{index}",
                "src": "",
                "srcdoc": srcdoc,
                "url": "about:srcdoc",
                "bbox": {"x": 1.0, "y": 2.0, "width": 3.0, "height": 4.0},
            }
        )
    return "读取结果：" + json.dumps(frames, ensure_ascii=False)


def _write_task(
    tmp_path: Path,
    *,
    status: dict,
    steps: list[dict],
) -> tuple[str, dict, str]:
    """写入任务文件并生成报告，返回 HTML、report.json 与原始 trace。"""
    (tmp_path / "status.json").write_text(
        json.dumps(status, ensure_ascii=False),
        encoding="utf-8",
    )
    trace_text = json.dumps(steps, ensure_ascii=False)
    (tmp_path / "trace.json").write_text(trace_text, encoding="utf-8")
    write_reports(tmp_path)
    html = (tmp_path / "report.html").read_text(encoding="utf-8")
    report_json = json.loads(
        (tmp_path / "report.json").read_text(encoding="utf-8")
    )
    return html, report_json, trace_text


def test_written_report_escapes_html_and_summarizes_srcdoc(
    tmp_path: Path,
) -> None:
    """生成的报告应转义注入内容，且仅在展示层摘要 srcdoc。"""
    injection = '"</div><script>alert(1)</script><html><body>x</body></html>'
    frame_message = _frame_message(count=3, injection=injection)
    status = {
        "task_id": "t_frames",
        "status": "success",
        "goal": "1.访问网址：https://www.testmuai.com/，验证嵌套 frame",
    }
    steps = [
        {
            "index": 1,
            "action": {"action": "navigate", "url": "https://x.test/"},
            "result": {"status": "ok", "message": "成功"},
        },
        {
            "index": 2,
            "action": {
                "action": "read",
                "kind": "frame",
                "reason": "读取 iframe 元数据",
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
                "reason": "读取 iframe 元数据",
            },
            "result": {"status": "ok", "message": frame_message},
        },
    ]
    html, report_json, trace_text = _write_task(
        tmp_path,
        status=status,
        steps=steps,
    )

    assert "<script>alert(1)</script>" not in html
    assert "<html><body>x</body></html>" not in html
    assert "SRCDOC-TAIL-1" not in html
    assert "srcdoc 共" in html
    assert (
        (tmp_path / "trace.json").read_text(encoding="utf-8")
        == trace_text
    )
    assert "SRCDOC-TAIL-1" in report_json["steps"][1]["message"]
    assert "SRCDOC-TAIL-1" not in report_json["steps"][1]["display_message"]

    parser = _ReportParser()
    parser.feed(html)
    assert parser.tags.count("html") == 1
    assert parser.tags.count("body") == 1
    assert parser.tags.count("script") == 1
    assert "alert(1)" not in "".join(parser.script_texts)
    assert [article["id"] for article in parser.articles] == [
        "step-1",
        "step-2",
        "step-8",
        "step-9",
    ]
    for article in parser.articles:
        attrs = article["attrs"]
        assert "data-search" in attrs
        assert "data-status" in attrs
        assert len(attrs["data-search"]) <= 501
    step1_text = "".join(parser.articles[0]["text"])
    assert "frame-1" not in step1_text
    assert "读取结果" not in step1_text
    assert "读取结果" in "".join(parser.articles[1]["text"])


def test_written_report_keeps_normal_steps_and_failure_scene(
    tmp_path: Path,
) -> None:
    """普通中文消息、长文本折叠、校验拦截与失败现场不回归。"""
    long_message = "第一行中文\n第二行内容\n" + "长文本" * 200
    status = {
        "task_id": "t_regression",
        "status": "failed",
        "goal": "登录后台并提交表单",
        "error": "元素未找到 <div id=\"x\">",
        "failure_scene": {
            "url": "https://example.test/login?a=1&b=2",
            "title": "登录页",
            "screenshot": "screenshots/failure_snapshot.png",
            "dom_html": "dom/failure_snapshot.html",
            "errors": ["页面已关闭 <b>"],
        },
    }
    steps = [
        {
            "index": 1,
            "action": {"action": "click", "reason": "点击登录按钮"},
            "target": {"role": "button", "name": "登录"},
            "result": {"status": "ok", "message": long_message},
            "alerts": [
                {
                    "level": "warning",
                    "text": "提示：<script>alert(2)</script>",
                }
            ],
        },
        {
            "index": 2,
            "action": {
                "action": "finish_check",
                "completed": False,
                "reason": "缺少提交动作",
                "missing": ["提交表单"],
            },
            "result": {
                "status": "error",
                "message": "完成校验未通过：缺少提交动作",
            },
        },
    ]
    html, report_json, _ = _write_task(tmp_path, status=status, steps=steps)

    assert "第一行中文\n第二行内容" in html
    assert "展开完整内容" in html
    assert 'class="long-text"' in html
    assert "校验拦截" in html
    assert "缺少提交动作" in html
    assert 'id="failure-scene"' in html
    assert "&lt;script&gt;alert(2)&lt;/script&gt;" in html
    assert "<script>alert(2)</script>" not in html
    assert "&lt;div id=&#34;x&#34;&gt;" in html

    parser = _ReportParser()
    parser.feed(html)
    assert parser.tags.count("html") == 1
    assert parser.tags.count("body") == 1
    assert parser.tags.count("script") == 1
    assert parser.articles[0]["attrs"]["data-search"].startswith(
        "1 click 点击"
    )
    assert "点击登录按钮" in parser.articles[0]["attrs"]["data-search"]
    assert report_json["steps"][0]["message"] == long_message
