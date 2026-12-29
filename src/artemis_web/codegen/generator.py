"""从 trace 生成 pytest 测试代码。"""

import json
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from artemis_web.codegen.locators import locator_to_code

_TEMPLATE_DIR = Path(__file__).parent / "templates"
_SCROLL_DELTA = 600


class TestCodeGenerator:
    """把一次成功任务的 trace 转换为 pytest 测试文件。"""

    __test__ = False

    def __init__(self, *, trace_dir: Path, test_name: str | None = None) -> None:
        self._trace_dir = Path(trace_dir)
        self._test_name = test_name

    def generate(self) -> str:
        """生成测试代码。

        :return: 完整的 Python 测试文件内容。
        """
        status = self._read_json(self._trace_dir / "status.json", default={})
        steps = [
            step
            for step in self._read_json(
                self._trace_dir / "trace.json",
                default=[],
            )
            if step.get("result", {}).get("status") == "ok"
        ]
        test_name = self._test_name or f"test_task_{status.get('task_id', 'unknown')}"
        test_name = self._sanitize_identifier(test_name)

        body_lines: list[str] = []
        for step in steps:
            body_lines.extend(self._step_to_lines(step))

        body = (
            "\n".join(f"    {line}" for line in body_lines)
            if body_lines
            else "    pass"
        )
        goal = str(status.get("goal", "")).replace('"', "'").replace("\n", " ")
        docstring = f"任务目标：{goal}" if goal else "由 ARTEMIS Web 自动生成"

        environment = Environment(
            loader=FileSystemLoader(str(_TEMPLATE_DIR)),
            autoescape=select_autoescape([]),
        )
        template = environment.get_template("test_case.py.j2")
        return template.render(
            test_name=test_name,
            docstring=docstring,
            body=body,
        )

    @staticmethod
    def _read_json(path: Path, *, default):
        if not path.exists():
            return default
        return json.loads(path.read_text(encoding="utf-8"))

    @staticmethod
    def _sanitize_identifier(value: str) -> str:
        sanitized = "".join(
            character if character.isalnum() or character == "_" else "_"
            for character in value
        )
        return sanitized or "test_generated"

    def _step_to_lines(self, step: dict) -> list[str]:
        action = step.get("action", {})
        target = step.get("target") or {}
        targets = step.get("targets") or []
        action_name = action.get("action", "")
        strategy = str(step.get("strategy") or "")

        def code(element: dict) -> str:
            return locator_to_code(element, strategy=strategy)

        if strategy == "coordinate" and target.get("bbox"):
            bbox = target["bbox"]
            x = bbox["x"] + bbox["width"] / 2
            y = bbox["y"] + bbox["height"] / 2
            return [
                f"page.mouse.click({x:.0f}, {y:.0f})"
                "  # 坐标兜底，建议人工替换为语义定位"
            ]

        if action_name == "navigate":
            return [f"page.goto({action.get('url', '')!r})"]

        if action_name == "click":
            return self._click_lines(code(target), action)

        if action_name == "download":
            timeout_ms = int(action.get("timeout_ms", 30000))
            filename = action.get("filename")
            try:
                click_code = f"{code(target)}.click()"
            except ValueError:
                click_code = "# 下载目标缺少可用定位，需人工补充点击代码"
            save_code = (
                f"download.save_as({filename!r})"
                if filename
                else "download.save_as(download.suggested_filename)"
            )
            return [
                f"with page.expect_download(timeout={timeout_ms}) as download_info:",
                f"    {click_code}",
                "download = download_info.value",
                f"{save_code}  # 按需调整保存目录",
            ]

        if action_name == "fill":
            lines = [
                f"{code(target)}.fill({action.get('text', '')!r})"
            ]
            if action.get("submit"):
                lines.append(f"{code(target)}.press('Enter')")
            return lines

        if action_name == "type":
            locator = code(target)
            lines = [f"{locator}.click()"]
            if action.get("clear_first", True):
                lines.append(f"{locator}.fill('')")
            lines.append(
                f"{locator}.press_sequentially("
                f"{action.get('text', '')!r}, "
                f"delay={int(action.get('delay_ms', 50))})"
            )
            return lines

        if action_name == "clear":
            return [f"{code(target)}.fill('')"]

        if action_name == "focus":
            return [f"{code(target)}.focus()"]

        if action_name == "focus_and_clear":
            locator = code(target)
            return [f"{locator}.focus()", f"{locator}.fill('')"]

        if action_name == "erase":
            locator = code(target)
            lines = [f"{locator}.focus()"]
            for _ in range(max(1, int(action.get("chars", 1)))):
                lines.append("page.keyboard.press('Backspace')")
            return lines

        if action_name == "upload":
            return [
                f"{code(target)}.set_input_files("
                f"{action.get('files', [])!r})"
            ]

        if action_name == "select":
            by = action.get("by", "value")
            if by == "label":
                option = f"label={action.get('label', '')!r}"
            elif by == "index":
                option = f"index={int(action.get('index', 0))}"
            else:
                option = f"value={action.get('value', '')!r}"
            return [f"{code(target)}.select_option({option})"]

        if action_name == "choose":
            lines: list[str] = []
            try:
                trigger_locator = code(target)
            except ValueError:
                trigger_locator = ""
            if trigger_locator:
                lines.append(f"{trigger_locator}.click()")
            else:
                lines.append(
                    "# choose 触发元素缺少可用定位，需人工补充点击代码"
                )
            option = action.get("option")
            option_ref = action.get("option_ref")
            index = action.get("index")
            exact = bool(action.get("exact"))
            if option is not None:
                lines.append(
                    f"page.get_by_role('option', name={option!r}, "
                    f"exact={exact}).first.click()"
                )
            elif index is not None:
                lines.append(
                    f"page.get_by_role('option').nth({int(index)}).click()"
                )
            else:
                option_target = targets[0] if targets else {}
                try:
                    option_locator = code(option_target)
                except ValueError:
                    option_locator = ""
                if option_locator:
                    lines.append(f"{option_locator}.click()")
                else:
                    lines.append(
                        f"# 选项 {option_ref!r} 缺少可用定位，"
                        "需人工补充选择代码"
                    )
            return lines

        if action_name == "date":
            value = str(action.get("value", ""))
            tag = str(target.get("tag") or "").lower()
            type_value = str(target.get("type") or "").lower()
            if tag == "input" and type_value in {
                "date",
                "datetime-local",
                "text",
                "",
            }:
                try:
                    return [f"{code(target)}.fill({value!r})"]
                except ValueError:
                    pass
            lines = []
            try:
                trigger_locator = code(target)
                lines.append(f"{trigger_locator}.click()")
            except ValueError:
                lines.append(
                    "# date 触发元素缺少可用定位，需人工补充点击代码"
                )
            selector = f'[data-date="{value}"]'
            lines.append(f"page.locator({selector!r}).first.click()")
            return lines

        if action_name == "clipboard":
            operation = action.get("operation", "read")
            lines = [
                "clipboard_origin = '/'.join(page.url.split('/')[:3])"
            ]
            if operation == "write":
                text_value = action.get("text", "")
                lines.extend(
                    [
                        "context.grant_permissions(['clipboard-write'], "
                        "origin=clipboard_origin)",
                        "page.evaluate("
                        '"(text) => navigator.clipboard.writeText(text)", '
                        f"{text_value!r})",
                    ]
                )
                return lines
            lines.extend(
                [
                    "context.grant_permissions(['clipboard-read'], "
                    "origin=clipboard_origin)",
                    "clipboard_text = page.evaluate("
                    '"() => navigator.clipboard.readText()")',
                ]
            )
            return lines

        if action_name == "check":
            checked = bool(action.get("checked"))
            if self._is_native_checkbox(target):
                return [f"{code(target)}.set_checked({checked})"]
            locator = code(target)
            if checked:
                return [
                    f"if not _is_checked({locator}):",
                    f"    {locator}.click()",
                ]
            return [
                f"if _is_checked({locator}):",
                f"    {locator}.click()",
            ]

        if action_name == "hover":
            return [f"{code(target)}.hover()"]

        if action_name == "long_press":
            return [
                f"{code(target)}.click("
                f"delay={int(action.get('duration_ms', 800))})"
            ]

        if action_name == "double_click":
            return [f"{code(target)}.dblclick()"]

        if action_name == "right_click":
            return [f"{code(target)}.click(button='right')"]

        if action_name == "drag":
            if len(targets) >= 2:
                source = code(targets[0])
                destination = code(targets[1])
                return [f"{source}.drag_to({destination})"]
            return ["# 拖拽缺少源/目标定位，需人工补充"]

        if action_name == "click_xy":
            x = float(action.get("x", 0))
            y = float(action.get("y", 0))
            return [
                f"page.mouse.click({x:.0f}, {y:.0f})"
                "  # 视觉坐标兜底，建议人工替换为语义定位"
            ]

        if action_name == "dismiss_overlays":
            return [
                "# 关闭非表单弹窗：dismiss_overlays 为运行时能力，"
                "生成代码需按页面补充关闭逻辑"
            ]

        if action_name == "ocr":
            return ["# OCR 识别：由运行时 OCR 模型执行，生成代码需接入 OCR"]
        if action_name == "solve_captcha":
            return [
                "# 识别并填入验证码：由运行时 OCR 模型执行，"
                "生成代码需接入 OCR"
            ]

        if action_name == "swipe":
            return self._swipe_lines(action=action, target=target)

        if action_name == "batch":
            lines: list[str] = []
            for index, sub_step in enumerate(action.get("steps", [])):
                if not isinstance(sub_step, dict):
                    continue
                sub_target = (
                    targets[index]
                    if index < len(targets)
                    else {}
                )
                try:
                    lines.extend(
                        self._step_to_lines(
                            {
                                "action": sub_step,
                                "target": sub_target,
                                "strategy": strategy,
                            }
                        )
                    )
                except ValueError:
                    lines.append(
                        f"# 批量子步骤 {sub_step.get('action')} "
                        "缺少可用定位，需人工补充"
                    )
            return lines or ["# 批量操作：无子步骤"]

        if action_name == "click_sequence":
            lines: list[str] = []
            for index, sub_step in enumerate(action.get("steps", [])):
                sub_target = (
                    targets[index]
                    if index < len(targets)
                    else {}
                )
                sub_name = sub_step.get("action")
                if sub_name in {"click", "fill", "type"}:
                    try:
                        sub_locator = code(sub_target)
                    except ValueError:
                        lines.append(
                            f"# 子步骤 {sub_name} 缺少可用定位，"
                            "需人工补充"
                        )
                        continue
                if sub_name == "click":
                    for click_line in TestCodeGenerator._click_lines(
                        sub_locator,
                        sub_step,
                    ):
                        lines.append(click_line)
                elif sub_name == "fill":
                    lines.append(
                        f"{sub_locator}.fill("
                        f"{sub_step.get('text', '')!r})"
                    )
                elif sub_name == "type":
                    lines.append(
                        f"{sub_locator}.press_sequentially("
                        f"{sub_step.get('text', '')!r})"
                    )
                elif sub_name == "press_key":
                    lines.append(
                        f"page.keyboard.press({sub_step.get('key', '')!r})"
                    )
            return lines or ["# click_sequence：无子步骤"]

        if action_name == "viewport":
            width = int(action.get("width", 1280))
            height = int(action.get("height", 800))
            return [
                "page.set_viewport_size("
                f"{{'width': {width}, 'height': {height}}})"
            ]

        if action_name == "storage":
            scope = action.get("scope", "local")
            storage_object = (
                "localStorage"
                if scope == "local"
                else "sessionStorage"
            )
            operation = action.get("operation", "get")
            key = action.get("key")
            value = action.get("value")
            if operation == "get":
                return [
                    f"stored = page.evaluate("
                    f"\"(k) => {storage_object}.getItem(k)\", {key!r})"
                ]
            if operation == "set":
                return [
                    f"page.evaluate("
                    f"\"([k, v]) => {storage_object}.setItem(k, v)\", "
                    f"[{key!r}, {value!r}])"
                ]
            if operation == "remove":
                return [
                    f"page.evaluate("
                    f"\"(k) => {storage_object}.removeItem(k)\", {key!r})"
                ]
            return [
                f"page.evaluate(\"() => {storage_object}.clear()\")"
            ]

        if action_name == "cookie":
            operation = action.get("operation", "list")
            if operation == "list":
                if action.get("url"):
                    return [
                        f"cookies = context.cookies(urls=[{action['url']!r}])"
                    ]
                return ["cookies = context.cookies()"]
            if operation == "set":
                parts = [
                    f"'name': {action.get('name', '')!r}",
                    f"'value': {action.get('value', '')!r}",
                ]
                if action.get("url"):
                    parts.append(f"'url': {action['url']!r}")
                elif action.get("domain"):
                    parts.append(f"'domain': {action['domain']!r}")
                    parts.append(
                        f"'path': {action.get('path') or '/'!r}"
                    )
                else:
                    parts.append("'url': page.url")
                return [f"context.add_cookies([{{{', '.join(parts)}}}])"]
            if operation == "delete":
                name = action.get("name", "")
                if action.get("url"):
                    lines = [
                        f"for cookie in context.cookies("
                        f"urls=[{action['url']!r}]):",
                        f"    if cookie['name'] == {name!r}:",
                    ]
                    if action.get("domain"):
                        lines.append(
                            f"        if cookie['domain'] == "
                            f"{action['domain']!r}:"
                        )
                        indent = "            "
                    else:
                        indent = "        "
                    lines.append(
                        f"{indent}context.clear_cookies("
                        f"name={name!r}, domain=cookie['domain'], "
                        "path=cookie['path'])"
                    )
                    return lines
                path_part = (
                    f", path={action['path']!r}"
                    if action.get("path")
                    else ""
                )
                return [
                    f"context.clear_cookies(name={name!r}, "
                    f"domain={action.get('domain', '')!r}{path_part})"
                ]
            return ["context.clear_cookies()"]

        if action_name == "drag_xy":
            from_x = float(action.get("from_x", 0))
            from_y = float(action.get("from_y", 0))
            to_x = float(action.get("to_x", 0))
            to_y = float(action.get("to_y", 0))
            steps = int(action.get("steps", 10))
            duration_ms = int(action.get("duration_ms", 500))
            return [
                f"page.mouse.move({from_x:g}, {from_y:g})",
                "page.mouse.down()",
                f"page.mouse.move({to_x:g}, {to_y:g}, steps={steps})",
                "page.mouse.up()  # "
                f"原动作 duration_ms={duration_ms}",
            ]

        if action_name == "key_down":
            return [f"page.keyboard.down({action.get('key', '')!r})"]

        if action_name == "key_up":
            return [f"page.keyboard.up({action.get('key', '')!r})"]

        if action_name == "press_key":
            key = action.get("key", "")
            if action.get("ref"):
                return [f"{code(target)}.press({key!r})"]
            return [f"page.keyboard.press({key!r})"]

        if action_name == "scroll":
            return self._scroll_lines(
                action=action,
                target=target,
                strategy=strategy,
            )

        if action_name == "history":
            if action.get("direction") == "back":
                return ["page.go_back()"]
            return ["page.go_forward()"]

        if action_name == "reload":
            return ["page.reload()"]

        if action_name == "tabs":
            return self._tab_lines(action=action)

        if action_name == "wait":
            return self._wait_lines(
                action=action,
                target=target,
                strategy=strategy,
            )

        if action_name == "read":
            return self._read_lines(
                action=action,
                target=target,
                strategy=strategy,
            )

        if action_name == "screenshot":
            name = action.get("name") or "screenshot"
            return [
                f"page.screenshot(path={name!r} + '.png', "
                f"full_page={bool(action.get('full_page'))})"
            ]

        if action_name == "eval_js":
            return [
                f"page.evaluate({action.get('script', '')!r})"
                "  # eval_js"
            ]

        if action_name == "assert":
            return self._assertion_lines(
                action=action,
                target=target,
                strategy=strategy,
            )

        if action_name == "finish":
            summary = str(action.get("summary", "")).replace("\n", " ")
            return [f"# 任务结束：{summary}"]

        if action_name == "request_human":
            message = str(action.get("message", "")).replace("\n", " ")
            return [f"# 需要人工接管：{message}"]

        return [f"# 未识别的动作：{action_name}"]

    @staticmethod
    def _click_lines(locator: str, action: dict) -> list[str]:
        """生成点击代码；带对话框参数时先注册一次性 dialog 处理。"""
        dialog_action = action.get("dialog_action", "accept")
        dialog_text = action.get("dialog_text")
        if dialog_action == "dismiss":
            return [
                "page.once('dialog', lambda dialog: dialog.dismiss())",
                f"{locator}.click()",
            ]
        if dialog_text is not None:
            return [
                f"page.once('dialog', lambda dialog: "
                f"dialog.accept({dialog_text!r}))",
                f"{locator}.click()",
            ]
        return [f"{locator}.click()"]

    @staticmethod
    def _swipe_lines(*, action: dict, target: dict) -> list[str]:
        distance = int(action.get("distance_percent", 60))
        bbox = target.get("bbox")
        if bbox:
            center_x = bbox["x"] + bbox["width"] / 2
            center_y = bbox["y"] + bbox["height"] / 2
            half_width = bbox["width"] * distance / 200
            half_height = bbox["height"] * distance / 200
            setup: list[str] = []
        else:
            setup = [
                "width = page.viewport_size['width']",
                "height = page.viewport_size['height']",
                "center_x = width / 2",
                "center_y = height / 2",
            ]
            center_x = "center_x"
            center_y = "center_y"
            half_width = f"width * {distance / 200}"
            half_height = f"height * {distance / 200}"

        direction = action.get("direction", "up")
        if direction == "up":
            start = f"({center_x}, {center_y} + {half_height})"
            end = f"({center_x}, {center_y} - {half_height})"
        elif direction == "down":
            start = f"({center_x}, {center_y} - {half_height})"
            end = f"({center_x}, {center_y} + {half_height})"
        elif direction == "left":
            start = f"({center_x} + {half_width}, {center_y})"
            end = f"({center_x} - {half_width}, {center_y})"
        else:
            start = f"({center_x} - {half_width}, {center_y})"
            end = f"({center_x} + {half_width}, {center_y})"

        return [
            *setup,
            f"page.mouse.move({start})",
            "page.mouse.down()",
            f"page.mouse.move({end}, steps=12)",
            "page.mouse.up()",
        ]

    @staticmethod
    def _is_native_checkbox(target: dict) -> bool:
        """判断 trace 中的目标是否为原生复选框/单选框。"""
        tag = str(target.get("tag") or "").lower()
        type_value = str(target.get("type") or "").lower()
        return tag == "input" and type_value in {"checkbox", "radio"}

    @staticmethod
    def _scroll_lines(
        *,
        action: dict,
        target: dict,
        strategy: str,
    ) -> list[str]:
        to = action.get("to")
        if to == "top":
            return ["page.evaluate('window.scrollTo(0, 0)')"]
        if to == "bottom":
            return [
                "page.evaluate("
                "'window.scrollTo(0, document.body.scrollHeight)')"
            ]
        if action.get("ref"):
            locator = locator_to_code(target, strategy=strategy)
            delta_x = int(action.get("delta_x", 0))
            delta_y = int(action.get("delta_y", 0))
            if delta_x == 0 and delta_y == 0:
                return [f"{locator}.scroll_into_view_if_needed()"]
            return [
                f"{locator}.evaluate("
                f"'(el, d) => el.scrollBy(d.x, d.y)', "
                f"{{'x': {delta_x}, 'y': {delta_y}}})"
            ]
        direction = action.get("direction", "down")
        delta_x = int(action.get("delta_x", 0)) or (
            _SCROLL_DELTA if direction == "right"
            else -_SCROLL_DELTA if direction == "left"
            else 0
        )
        delta_y = int(action.get("delta_y", 0)) or (
            _SCROLL_DELTA if direction == "down"
            else -_SCROLL_DELTA if direction == "up"
            else 0
        )
        return [f"page.mouse.wheel({delta_x}, {delta_y})"]

    @staticmethod
    def _tab_lines(*, action: dict) -> list[str]:
        operation = action.get("operation", "list")
        if operation == "new":
            lines = ["page = context.new_page()"]
            if action.get("url"):
                lines.append(f"page.goto({action['url']!r})")
            return lines
        if operation == "switch":
            return [
                f"page = context.pages[{int(action.get('index', 0))}]"
            ]
        if operation == "close":
            index = action.get("index")
            if index is None:
                return ["page.close()"]
            return [f"context.pages[{int(index)}].close()"]
        return ["# 标签页列表：按需遍历 context.pages"]

    @staticmethod
    def _wait_lines(
        *,
        action: dict,
        target: dict,
        strategy: str,
    ) -> list[str]:
        kind = action.get("kind", "seconds")
        if kind == "seconds":
            milliseconds = int(float(action.get("seconds", 1.0)) * 1000)
            return [f"page.wait_for_timeout({milliseconds})"]
        if kind == "url":
            return [
                f"page.wait_for_url('**{action.get('value', '')}**')"
            ]
        if kind == "network_idle":
            return ["page.wait_for_load_state('networkidle')"]
        if kind == "response":
            conditions = [f"url 匹配 {action.get('value', '')!r}"]
            if action.get("status") is not None:
                conditions.append(f"status={action.get('status')}")
            if action.get("method"):
                conditions.append(f"method={action.get('method')}")
            joined = "、".join(conditions)
            return [
                f"# wait(kind='response')：等待 {joined} 的响应；"
                "可在触发动作外层使用 page.expect_response 断言"
            ]
        if kind == "text":
            return [
                f"expect(page.get_by_text("
                f"{action.get('value', '')!r})).to_be_visible()"
            ]
        try:
            locator = locator_to_code(target, strategy=strategy)
        except ValueError:
            return ["# 等待元素缺少可用定位，需人工补充"]
        if kind == "element_visible":
            return [f"expect({locator}).to_be_visible()"]
        return [f"expect({locator}).to_be_hidden()"]

    @staticmethod
    def _read_lines(
        *,
        action: dict,
        target: dict,
        strategy: str,
    ) -> list[str]:
        kind = action.get("kind", "text")
        frame_index = action.get("frame_index")
        frame_expr = (
            f"page.frames[{frame_index}]"
            if frame_index is not None
            else "page"
        )
        if kind == "title":
            return ["title = page.title()"]
        if kind == "url":
            return ["url = page.url"]
        if kind == "alerts":
            return ["alerts = _alerts(page)"]
        if kind == "downloads":
            return [
                "# read(kind='downloads')：下载记录需在触发动作时用 "
                "page.expect_download 收集"
            ]
        if kind == "native_dialogs":
            return [
                "# read(kind='native_dialogs')：原生对话框记录需用 "
                "page.on('dialog', ...) 收集"
            ]
        if kind == "responses":
            return [
                "# read(kind='responses')：网络响应记录需用 "
                "page.on('response', ...) 收集"
            ]
        if kind == "table":
            return [
                f"table_text = {frame_expr}.locator("
                f"'table, [role=\"table\"], [role=\"grid\"]'"
                ").first.inner_text()"
            ]
        if kind == "text" and not target:
            return [f"text = {frame_expr}.locator('body').inner_text()"]
        try:
            locator = locator_to_code(target, strategy=strategy)
        except ValueError:
            return ["# 读取目标缺少可用定位，需人工补充"]
        if kind == "text":
            return [f"text = {locator}.inner_text()"]
        if kind == "value":
            return [f"value = {locator}.input_value()"]
        if kind == "attribute":
            return [
                f"attr_value = {locator}.get_attribute("
                f"{action.get('attribute', '')!r})"
            ]
        if kind == "count":
            return [f"count = {locator}.count()"]
        return ["# 未识别的读取类型"]

    @staticmethod
    def _assertion_lines(
        *,
        action: dict,
        target: dict,
        strategy: str,
    ) -> list[str]:
        kind = action.get("kind", "")
        value = action.get("value", "")
        locator = ""
        if action.get("ref"):
            try:
                locator = locator_to_code(
                    target,
                    strategy=strategy,
                )
            except ValueError:
                locator = ""
        if kind == "url_contains":
            return [f"assert {value!r} in page.url"]
        if kind == "url_equals":
            return [f"expect(page).to_have_url({value!r})"]
        if kind == "title_contains":
            return [f"assert {value!r} in page.title()"]
        if kind == "text_contains":
            if locator:
                return [f"expect({locator}).to_contain_text({value!r})"]
            return [
                f"expect(page.locator('body')).to_contain_text({value!r})"
            ]
        if kind == "text_equals":
            if not locator:
                return ["# 断言 text_equals 缺少可用定位，需人工补充"]
            return [f"expect({locator}).to_have_text({value!r})"]
        if kind == "value_equals":
            if not locator:
                return ["# 断言 value_equals 缺少可用定位，需人工补充"]
            return [f"expect({locator}).to_have_value({value!r})"]
        if kind == "checked":
            if not locator:
                return ["# 断言 checked 缺少可用定位，需人工补充"]
            if action.get("checked"):
                return [f"assert _is_checked({locator})"]
            return [f"assert not _is_checked({locator})"]
        if kind == "enabled":
            if not locator:
                return ["# 断言 enabled 缺少可用定位，需人工补充"]
            return [f"expect({locator}).to_be_enabled()"]
        if kind == "visible":
            if not locator:
                return ["# 断言 visible 缺少可用定位，需人工补充"]
            return [f"expect({locator}).to_be_visible()"]
        if kind == "hidden":
            if not locator:
                return ["# 断言 hidden 缺少可用定位，需人工补充"]
            return [f"expect({locator}).to_be_hidden()"]
        if kind == "url_not_contains":
            return [f"assert {value!r} not in page.url"]
        if kind == "title_equals":
            return [f"assert page.title() == {value!r}"]
        if kind == "value_contains":
            if not locator:
                return [
                    "# 断言 value_contains 缺少可用定位，需人工补充"
                ]
            return [f"assert {value!r} in {locator}.input_value()"]
        if kind == "attribute_contains":
            if not locator:
                return [
                    "# 断言 attribute_contains 缺少可用定位，需人工补充"
                ]
            return [
                f"assert {value!r} in ({locator}.get_attribute("
                f"{action.get('attribute', '')!r}) or '')"
            ]
        if kind == "text_not_contains":
            if locator:
                return [f"assert {value!r} not in {locator}.inner_text()"]
            return [
                f"assert {value!r} not in page.locator('body').inner_text()"
            ]
        if kind == "attribute_equals":
            if not locator:
                return [
                    "# 断言 attribute_equals 缺少可用定位，需人工补充"
                ]
            return [
                f"expect({locator}).to_have_attribute("
                f"{action.get('attribute', '')!r}, {value!r})"
            ]
        if kind == "download_exists":
            return [
                f"# 断言：存在下载记录 {value!r}"
                "（需在触发下载时收集 expect_download）"
            ]
        if kind == "response_status":
            return [
                f"# 断言：URL 匹配 {value!r} 的响应状态码为 "
                f"{action.get('expected')}（可用 page.expect_response 校验）"
            ]
        if kind == "dialog_message_contains":
            return [
                f"# 断言：最近原生对话框消息包含 {value!r}"
                "（需用 page.on('dialog', ...) 记录）"
            ]
        if kind == "alert_contains":
            return [
                f"assert any({value!r} in alert['text']"
                " for alert in _alerts(page))"
            ]
        if kind == "alert_absent":
            return [
                f"assert not any({value!r} in alert['text']"
                " for alert in _alerts(page))"
            ]
        if kind == "no_error_alert":
            return [
                "assert not any(alert['level'] == 'error'"
                " for alert in _alerts(page))"
            ]
        if kind == "page_text_contains":
            return [
                f"expect(page.locator('body')).to_contain_text({value!r})"
            ]
        if kind == "page_text_not_contains":
            return [
                "expect(page.locator('body')).not_to_contain_text("
                f"{value!r})"
            ]
        if kind == "count":
            expected = action.get("expected", 0)
            if not locator:
                return [
                    f"# 断言：元素总数应为 {expected}"
                    "（运行时统计，需人工补充选择器）"
                ]
            return [f"assert {locator}.count() == {expected}"]
        return [f"# 未识别的断言：{kind}"]


def write_test_file(
    code: str,
    output_path: Path,
    *,
    overwrite: bool = False,
) -> Path:
    """把生成的代码写入文件。

    :param code: 测试代码。
    :param output_path: 输出路径。
    :param overwrite: 是否允许覆盖。
    :return: 输出路径。
    :raises FileExistsError: 文件已存在且未允许覆盖时。
    """
    output_path = Path(output_path)
    if output_path.exists() and not overwrite:
        raise FileExistsError(f"测试文件已存在，拒绝覆盖：{output_path}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(code, encoding="utf-8")
    return output_path
