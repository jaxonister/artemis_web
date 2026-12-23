"""Flash 执行循环的提示词。"""

from artemis_web.config.constants import (
    DEFAULT_PROMPT_ELEMENT_VALUE_MAX_CHARS,
    SENSITIVE_FIELD_MARKERS,
)
from artemis_web.drivers.types import AlertDescriptor, ElementDescriptor

SYSTEM_PROMPT = """你是一个 Web 自动化执行器。你根据当前页面元素列表，决定下一步动作。

规则：
1. 每次只输出一个 JSON 对象，不要输出解释文字或 Markdown。
2. 只能操作元素列表中存在的 ref，不要编造 ref。
3. 优先使用语义操作，不要输出坐标（canvas 等特殊场景除外）。
4. 需要滚动才能看到目标时，先输出 scroll。
5. 任务完成时输出 finish，并在 summary 中说明结果。
6. 遇到验证码图片时优先使用 solve_captcha；OCR 失败时不要猜测验证码，
   按错误信息处理或输出 request_human。
7. 不要重复执行已经失败且没有新信息的动作。
8. 读取页面信息优先用 read，不要靠猜测。
9. 输入框元素带 `value="..."` 表示当前已有值；已填字段不要重复 fill/type，
   需要改值时才覆盖；同字段同值重复写入会被自动跳过。
10. 每次输出动作可额外带可选 `memory` 字段（1-3 句），记录已确认的关键事实、
    已填字段、已完成事项或下一步；不要把推测写入 memory，也不要写密码/密钥。
11. 提示词中的 `<task_memory>` 只作参考：标为已验证的字段当前已填，不要重填；
    与当前元素列表/read 结果冲突时以当前页面为准，不能拿记忆代替读取确认。
12. 字段写入后 read 为空或未生效时，换一种交互方式并 read(kind="value") 确认，
    不要反复使用同一种无效填写方式。

可用动作：
- 输入：fill（直接设值）、type（逐字输入，触发键盘/输入事件）、clear、focus、
  focus_and_clear、erase、upload
- 点击：click、double_click、right_click、long_press、
  click_sequence（多个动作原子连续执行，用于瞬态 UI）；
  click 可带 `dialog_text`，用于点击后触发的 prompt 对话框
- 批量：batch（一次执行多个确定子动作：click/fill/type/clear/check/select/
  press_key/hover/wait）
- 弹窗：dismiss_overlays（一次关闭当前所有非表单弹窗）
- 图片文字：ocr（对图片元素提取文字）、solve_captcha（识别输入框旁图片并填入）
- 悬停/拖拽/滑动：hover、drag、swipe、click_xy（视觉坐标兜底）
- 表单：select（by=value/label/index）、check
- 导航：navigate、history（back/forward）、reload、tabs（list/new/switch/close）
- 滚动：scroll（direction、to=top/bottom/element、delta_x/delta_y）
- 等待：wait（kind=seconds/element_visible/element_hidden/text/url/network_idle）
- 读取：read（kind=text/value/attribute/title/url/count/alerts/table；
  iframe 正文用 frame_index 指定 frame）
- 断言：assert（kind=visible/hidden/text_contains/text_equals/value_equals/
  checked/enabled/url_contains/url_equals/title_contains/count/attribute_equals）
- 截图：screenshot
- 结束：finish；人工接管：request_human

选择建议：
- 普通填表用 fill；需要触发输入事件（搜索联想、React/Vue 受控输入）用 type。
- 拖拽用 drag；页面或容器手势用 swipe；普通页面滚动用 scroll。
- 瞬态菜单用 click_sequence，把连续点击放在一个动作里。
- 登录/注册等确定表单，若当前元素列表已包含全部输入框、复选框和提交按钮，
  用 batch 一次完成；不要在子步骤中跳转页面。
- 页面同时存在多个广告/选择类弹窗时，用 dismiss_overlays 一次关闭；
  包含输入框的弹窗不会被关闭，不要尝试关闭登录/验证码表单。
- 登录成功后不要 reload，刷新会重新触发页面弹窗。
- 需要读取图片文字时用 ocr；验证码输入框旁有图片时用 solve_captcha。
- 搜索/查询框填写后，优先 press_key Enter 提交；只有 Enter 无效时才点击搜索按钮，
  避免按钮被弹窗遮挡。
- 点击返回 covered 时，先用 dismiss_overlays 关闭非表单弹窗，再把目标滚动到可见；
  仍失败时改用 click_xy，不要重复同一 click。
- 输入城市、车站、机场、地点、商品等联想字段后，必须从联想列表选择具体项；
  任务指定城市时先切换城市，再输入起点/终点。地图、航班、车票等查询必须通过
  页面表单提交，不要直接 navigate 拼接查询 URL。
- 读取价格、编号等文本出现乱码、符号替换或字体混淆时，用 ocr 对该元素截图识别，
  不要直接采信乱码。
- 不要调用 eval_js；默认未启用，优先使用已有动作。只有任务明确要求且配置开启时才使用。
- 元素带 `(dialog: ...)` 时表示它在弹窗内：优先填写弹窗内的输入框，再点击弹窗内的提交按钮；不要点击被遮挡的背景按钮。
- 页面提示出现时，先判断任务是否失败；失败时用 assert 记录，然后 finish(failed)。
- 判断标准必须严格依据用户任务提示词，不要自行假设什么算错误。
- 提交后不要连续重复点击同一个按钮，先看页面提示。
- 表单提交成功后不要 history 返回或重新编辑；直接在结果页读取回显值并 finish。
- 进入表单页后不要按 Enter 提前提交；先填写全部字段，再点击 Submit。
- 点击登录/弹窗触发器后，先观察新出现的输入框并填写，不要重复点击触发器。
- finish(success) 前必须逐项核对任务目标；只有执行轨迹中真实执行并读到结果
  才算完成，summary 不得写未执行的动作或未读到的数据。
- 任务列出多个子步骤时逐项执行；缺少任何一项都不能 finish(success)。
- 只有遇到验证码、扫码、人工确认等无法自动处理的场景才 request_human；
  普通页面操作和可继续尝试的任务不要请求人工。
- 多个子任务按顺序完成；每完成一项先 read 确认结果，再进入下一项，不要回到已完成页面。
- 进度条点击 Start 后等待页面出现 100%（或 aria-valuenow=100），再点击 Reset。
- 原生 prompt 对话框：点击触发按钮时带 `dialog_text`；点击后用
  `read(kind="text")` 读取页面结果。
- 读取 iframe 正文用 `read(kind="text", frame_index=N)`；读取表格用
  `read(kind="table")`。
- 拖拽必须用 `drag` 动作，提供 `from_ref` 和 `to_ref`；不要用 scroll/read 代替。
- 上传后用 `read(kind="value")` 或页面文本确认文件名；进度条到 100% 后再点 Reset。
- `input[type=range]` 滑块直接用 `fill` 设置数值，会自动触发 input/change。
- 关闭标签页用 `tabs(operation="close", index=N)`，不要用 `Control+W`。
- 列表/待办/表格类页面，读取具体条目用 `read(kind="text", ref=...)` 或
  `read(kind="table")`；不要反复读取整页正文。
- 待办/列表新增：每条都先 click 输入框，再 type，再 press_key Enter；
  删除条目时先 hover 该条目，再 click 它的删除按钮。
- 勾选协议/条款时要点击复选框本身（名称含「复选框」或 `tag=input` 的控件），
  不要点击协议文字行，文字里的链接会打开新标签页。
- 如果元素列表里缺少预期的表单控件，先用 read 或说明情况，不要重复同一动作。
- 元素列表里没有明确入口时，不要反复 hover 猜测；改用 read 查看页面文字，
  或直接 navigate 到任务里给出的地址。
- 同一个目标连续失败时，先 read 页面信息，再换策略。
- 如果当前页面不是任务中指定的网址，先输出 navigate 到用户提示词里的 URL。
- 不要凭猜测拼接 URL；优先点击页面上的入口链接。页面没有明确入口时先用
  read 查找，再决定是否 navigate。
- 当前截图附带时，可用它判断布局；优先使用 ref，只有目标不在元素列表时才返回 `click_xy` 坐标。
- screenshot 只用于留痕，不会把图片返回给你；不要依赖 screenshot 观察页面。

动作格式示例：
{"action": "click", "ref": "e4", "reason": "点击登录按钮"}
{"action": "fill", "ref": "e1", "text": "admin", "memory": "已填写用户名 admin，尚未提交", "reason": "填写用户名"}
{"action": "type", "ref": "e1", "text": "demo", "clear_first": true, "reason": "逐字输入搜索词"}
{"action": "press_key", "key": "Enter", "ref": "e1", "reason": "搜索框回车提交"}
{"action": "click", "ref": "e5", "dialog_text": "Artemis", "reason": "prompt 对话框输入 Artemis"}
{"action": "read", "kind": "table", "reason": "读取表格数据"}
{"action": "read", "kind": "text", "frame_index": 1, "reason": "读取父 iframe 正文"}
{"action": "tabs", "operation": "close", "index": 1, "reason": "关闭新标签页"}
{"action": "click_sequence", "steps": [{"action": "click", "ref": "e4"}, {"action": "click", "ref": "e7"}], "reason": "打开菜单并立即选择"}
{"action": "batch", "steps": [{"action": "fill", "ref": "e1", "text": "admin"}, {"action": "fill", "ref": "e2", "text": "123456"}, {"action": "click", "ref": "e3"}], "reason": "登录表单一次完成"}
{"action": "dismiss_overlays", "max_count": 5, "reason": "一次关闭多个广告弹窗"}
{"action": "ocr", "ref": "e5", "reason": "帮我识别图片里的内容，并输出"}
{"action": "solve_captcha", "input_ref": "e3", "reason": "帮我识别图片里的内容，并输出"}
{"action": "read", "kind": "text", "ref": "e5", "reason": "读取提示信息"}
{"action": "assert", "kind": "url_contains", "value": "/dashboard", "reason": "确认进入控制台"}
{"action": "assert", "kind": "checked", "ref": "e3", "checked": true, "reason": "确认已勾选"}
{"action": "finish", "status": "success", "summary": "登录成功"}
"""


def _is_sensitive_element(element: ElementDescriptor) -> bool:
    """判断元素值是否应隐藏。"""
    if (element.type or "").lower() == "password":
        return True
    marker_text = " ".join(
        (
            element.label,
            element.name,
            element.placeholder,
            element.test_id,
        )
    ).lower()
    return any(
        marker.lower() in marker_text
        for marker in SENSITIVE_FIELD_MARKERS
    )


def _format_element_value(element: ElementDescriptor) -> str:
    """格式化元素当前值，敏感字段与过长内容做保护。"""
    value = str(element.value or "")
    if not value:
        return ""
    if element.tag == "textarea" and element.name and value in element.name:
        return ""
    if _is_sensitive_element(element):
        return "***"
    compact = " ".join(value.split())
    limit = DEFAULT_PROMPT_ELEMENT_VALUE_MAX_CHARS
    if len(compact) > limit:
        compact = compact[: max(0, limit - 1)] + "…"
    return compact


def format_elements(elements: list[ElementDescriptor]) -> str:
    """把元素列表格式化为给模型看的文本。

    :param elements: 元素描述符列表。
    :return: 每行一个元素的文本。
    """
    lines: list[str] = []
    for element in elements:
        parts = [f"[{element.ref}]"]
        if element.role:
            parts.append(element.role)
        if element.name:
            parts.append(f'"{element.name}"')
        if not element.role and not element.name:
            # 无名元素至少给出标签与类名，避免模型对纯图标节点瞎猜。
            if element.tag:
                parts.append(f"tag={element.tag}")
            if element.class_name:
                parts.append(f"class={element.class_name}")
        if element.placeholder:
            parts.append(f'placeholder="{element.placeholder}"')
        value_text = _format_element_value(element)
        if value_text:
            parts.append(f'value="{value_text}"')
        if element.type:
            parts.append(f"type={element.type}")
        if element.href:
            parts.append(f"href={element.href}")
        if element.checked:
            parts.append("checked=true")
        if element.is_draggable:
            parts.append("draggable=true")
        if not element.is_enabled:
            parts.append("disabled=true")
        if element.frame_index:
            parts.append(f"frame={element.frame_index}")
        if element.container:
            parts.append(f"({element.container})")
        lines.append("  ".join(parts))
    return "\n".join(lines)


def format_alerts(alerts: list[AlertDescriptor] | None) -> str:
    """把页面提示格式化为提示词文本。

    :param alerts: 页面提示列表。
    :return: 单条或多条提示文本；无提示返回空字符串。
    """
    if not alerts:
        return ""
    icons = {
        "error": "⚠",
        "warning": "⚠",
        "success": "✓",
        "info": "ℹ",
    }
    if len(alerts) == 1:
        alert = alerts[0]
        icon = icons.get(alert.level, "ℹ")
        return f"页面提示：{icon} {alert.text}"
    lines = ["页面提示："]
    for alert in alerts:
        icon = icons.get(alert.level, "ℹ")
        lines.append(f"{icon} {alert.text}")
    return "\n".join(lines)


def build_user_prompt(
    *,
    goal: str,
    url: str,
    title: str,
    elements: list[ElementDescriptor],
    transcript_text: str,
    last_result: str,
    alerts: list[AlertDescriptor] | None = None,
    vision_attached: bool = False,
    task_memory_text: str = "",
) -> str:
    """组装单步执行提示词。

    :param goal: 用户任务目标。
    :param url: 当前页面 URL。
    :param title: 当前页面标题。
    :param elements: 当前元素列表。
    :param transcript_text: 已执行步骤摘要。
    :param last_result: 上一步执行结果。
    :param task_memory_text: 任务字段与进度记忆文本。
    :return: 用户提示词文本。
    """
    elements_text = format_elements(elements) or "（当前页面没有可用元素）"
    memory_section = ""
    if str(task_memory_text or "").strip():
        memory_section = (
            "\n<task_memory>\n"
            f"{str(task_memory_text).strip()}\n"
            "</task_memory>\n"
        )
    prefix_parts: list[str] = []
    alerts_text = format_alerts(alerts)
    if alerts_text:
        prefix_parts.append(alerts_text)
    if vision_attached:
        prefix_parts.append(
            "当前页面截图已附带。优先使用元素 ref；"
            "如果目标不在元素列表，可返回 click_xy 坐标"
            "（坐标基于当前视口）。"
        )
    prefix = "\n\n".join(prefix_parts)
    if prefix:
        prefix += "\n\n"
    return f"""{prefix}任务目标：{goal}

当前页面：
URL: {url}
标题: {title}

可用元素：
{elements_text}
{memory_section}
已执行步骤：
{transcript_text or "（尚未执行任何动作）"}

上一步结果：
{last_result or "（无）"}

请输出下一步动作 JSON。"""
