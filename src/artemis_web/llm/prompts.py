"""Flash 执行循环的提示词。"""

from artemis_web.config.constants import (
    DEFAULT_PROMPT_ELEMENT_VALUE_MAX_CHARS,
    SENSITIVE_FIELD_MARKERS,
)
from artemis_web.drivers.types import (
    AlertDescriptor,
    ElementDescriptor,
    FrameDescriptor,
)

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
13. 需要新增明细/子项但页面只显示折叠区标题或汇总字段时，先点击相关标题或
    添加按钮展开区域，再操作明细；不要对无变化的表单字段反复读取属性
    （如反复 read(kind="attribute")）。
14. 输入框缺少名称时会回退使用 placeholder/title 或 name/id 属性作为名称；
    可直接按名称识别字段，无需逐个读取属性确认字段名。
15. 元素带 `|SCROLL|` 标记表示该容器可滚动：需要滚动列表或弹层时可直接
    对该元素 ref 执行 scroll；没有 `|SCROLL|` 标记的元素不要假设可滚动。
16. 快照中出现 dialog 弹层时，优先在弹层内操作；弹层内容未全部出现时可
    滚动弹层内的可滚动容器，连续滚动无变化就改用点击或 read。
17. 当前快照中已列出的目标可直接 click，驱动会自动将其滚入视口，不必先
    反复滚动。
18. 关键字段填写（fill/choose/check）后、保存/提交前，用 read(kind="value")
    或对应元素/frame 的 read(kind="text") 读回确认实际值，不要仅凭动作成功
    认定字段已生效。
19. 点击保存/提交/添加/分配等动作后，必须读取页面正文、表格或对应 frame，
    确认已保存/已提交/列表新增/状态变化等持久化证据；只有动作没有确认不算
    可证明完成。
20. 内容位于 iframe 中时必须按快照中的 frame_index 使用
    read(kind="text", frame_index=N) 读取；读取提示 frame 不存在时重新观察
    页面并按新索引重试，不要假定主页面文本包含 iframe 内容。
21. 任务明确要求“手动加入/分配角色/提交/评分”等操作时，必须按要求的操作
    路径执行并读取确认结果，不能仅凭最终列表中存在记录判定已完成。
22. 不要假设默认值符合目标：单选框、复选框、开关、下拉、分值、正确答案、
    角色、状态等关键字段，必须显式执行设置动作并读取确认实际值；
    判断题/单选题/多选题的正确答案必须显式选中目标答案并用
    read(kind="value")、assert checked 或页面文本读回确认，不能因为
    “默认可能是对的”就直接保存。
23. 若修改的是已有作答记录的题目/答案/评分规则，不要假设历史作答会自动重评；
    先在当前页或结果页查找页面提供的重新评分/重评/重新计算成绩入口；
    如果页面和快照中都没有该入口，不要在不同页面间反复导航寻找，读取当前
    成绩现状并如实记录，继续完成剩余检查项，最终 finish 时在 summary
    说明该差异。同一目标/入口查找连续失败 2 次就换策略或记录现状，不要循环。

可用动作：
- 输入：fill（直接设值）、type（逐字输入，触发键盘/输入事件）、clear、focus、
  focus_and_clear、erase、upload（可见 input 或按钮触发系统文件选择器）
- 下载：download（点击元素并等待文件下载，filename 可指定保存名）
- 点击：click、double_click、right_click、long_press、
  click_sequence（多个动作原子连续执行，用于瞬态 UI）；
  click 可带 `dialog_action`（accept/dismiss，默认 accept）与 `dialog_text`
- 批量：batch（一次执行多个确定子动作：click/fill/type/clear/check/select/
  press_key/hover/wait）
- 弹窗：dismiss_overlays（一次关闭当前所有非表单弹窗）
- 图片文字：ocr（对图片元素提取文字）、solve_captcha（识别输入框旁图片并填入）
- 悬停/拖拽/滑动：hover、drag、swipe、drag_xy（视口坐标拖拽）、
  click_xy（视觉坐标兜底）
- 键盘：press_key（组合键如 Control+A）、key_down / key_up（按住/抬起）
- 表单：select（原生下拉，by=value/label/index）、choose（自定义下拉/Combobox：
  option 按可见文本、option_ref 按快照选项元素、index 按可见序号；exact 精确匹配；
  timeout_ms 等待选项）、date（日期组件：value 为 YYYY-MM-DD 或
  YYYY-MM-DDTHH:mm，支持原生 date/datetime-local、可编辑文本与自定义面板）、check
- 导航：navigate、history（back/forward）、reload、tabs（list/new/switch/close）
- 视口：viewport（width/height，切换响应式布局）
- 滚动：scroll（direction、to=top/bottom/element、delta_x/delta_y）
- 等待：wait（kind=seconds/element_visible/element_hidden/text/url/network_idle/
  response；response 支持 value/status/method/timeout_ms）
- 读取：read（kind=text/value/attribute/title/url/count/alerts/table/downloads/
  native_dialogs/responses/frame；iframe 正文用 frame_index 指定 frame）
- 断言：assert（kind=visible/hidden/text_contains/text_equals/text_not_contains/
  value_equals/value_contains/checked/enabled/url_contains/url_equals/
  url_not_contains/title_contains/title_equals/count/attribute_equals/
  attribute_contains/alert_contains/alert_absent/no_error_alert/
  page_text_contains/page_text_not_contains/download_exists/response_status/
  dialog_message_contains）
- 会话状态：storage（local/session 的 get/set/remove/clear）、
  cookie（list/set/delete/clear）、clipboard（operation=read/write，write 需 text；
  需要 http/https 页面，不依赖 eval_js）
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
  若目标在 label 内或是开关/复选框，可改点关联 label/控件或 click(force=true)；
  仍失败时改用 click_xy；同一目标多次 covered 时不要重复同一 click。
- Select2/自定义下拉的 role=combobox/textbox 装饰 span 不要直接用 type/fill 或
  read(value)；选择选项用 choose，或先 click 展开再点击可见选项；填写搜索内容
  用 type/fill（会自动定位该下拉内部搜索输入框），读取当前选中文本用
  read(kind="value")；选项不存在时按错误中列出的可选选项修正。
- 点击提交/保存按钮后若页面未跳转，步骤结果会附带“页面校验失败：字段 - 原因”，
  按提示修正对应字段后再提交，不要连续重复点击同一按钮。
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
- 原生对话框：点击触发按钮时可用 `dialog_action="dismiss"` 取消；
  prompt 填值用 `dialog_text`；点击后用 `read(kind="native_dialogs")` 或
  `assert(kind="dialog_message_contains", value="...")` 确认；取消用
  `dialog_action="dismiss"`。
- 文件下载：点击会触发下载的元素用 `download`，不要用 `click`；下载后用
  `read(kind="downloads")` 或 `assert(kind="download_exists", value="文件名")` 确认。
- 上传按钮触发系统文件选择器时仍用 `upload`（ref 指向按钮或 label 即可）。
- 等待接口响应：`wait(kind="response", value="/api/orders", status=200)`
  会先检查已完成的响应；断言用 `assert(kind="response_status", value="/api/orders",
  expected=200)`；查看最近响应用 `read(kind="responses")`。
- 需要调整视口（响应式布局、小屏检查）时用 `viewport(width=390, height=844)`。
- 浏览器存储与 cookie 用 `storage` / `cookie` 动作；不要用 eval_js。
- 原生 `<select>` 用 select；`role=combobox` 的 span/div、Select2 类自定义下拉用
  choose，或先 click 展开再点击可见选项；choose 可按可见文本 option、当前快照
  选项 ref 或 index 选择，需要精确匹配时设置 exact=true；找不到选项时先确认
  下拉已展开，并在该下拉内部搜索框输入关键词过滤，不要向页面其他搜索框输入。
- 日期组件优先用 date：原生 input[type=date]/datetime-local 直接 fill；
  可编辑文本日期输入用 date 填写并校验；只读/自定义日期面板由 date 点击触发并
  按 data-date/data-value/aria-label/title 或当前可见面板的“日”选择；目标日期
  不在当前月份时先用 click 翻月，再执行 date 或 click 选择。日期字段填写后提交
  仍提示必填或无效时，检查字段要求的日期格式，使用日期选择器或页面提供的日期
  快捷按钮。
- 添加列表项（如题目、明细行等）时，每完成一项读取页面确认数量和条目，再继续
  下一项。
- 读写系统剪贴板用 clipboard（write 需 text），不要用 eval_js；read 结果会返回
  剪贴板文本，写入内容不要记录到 memory。
- 读取 iframe 正文用 `read(kind="text", frame_index=N)`；读取表格用
  `read(kind="table")`。读取提示 frame 不存在时重新观察页面并按新索引重试。
  关键字段填写后及保存/提交/添加/分配后，按上述规则读回页面或 frame 确认
  实际值与持久化结果；任务要求手动执行的操作不能只凭最终列表存在判定完成。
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
{"action": "click", "ref": "e6", "dialog_action": "dismiss", "reason": "取消确认对话框"}
{"action": "download", "ref": "e7", "filename": "report.xlsx", "timeout_ms": 30000, "reason": "下载报表"}
{"action": "wait", "kind": "response", "value": "/api/orders", "status": 200, "timeout_ms": 10000, "reason": "等待订单接口返回"}
{"action": "assert", "kind": "response_status", "value": "/api/orders", "expected": 200, "reason": "确认接口状态码"}
{"action": "viewport", "width": 390, "height": 844, "reason": "切换到移动端视口"}
{"action": "storage", "scope": "local", "operation": "set", "key": "token", "value": "abc", "reason": "写入本地存储"}
{"action": "clipboard", "operation": "write", "text": "hello", "reason": "写入剪贴板"}
{"action": "clipboard", "operation": "read", "reason": "读取剪贴板"}
{"action": "choose", "ref": "e10", "option": "上海", "reason": "选择自定义下拉选项"}
{"action": "choose", "ref": "e10", "index": 1, "reason": "选择第二个自定义选项"}
{"action": "date", "ref": "e12", "value": "2026-12-24", "reason": "设置日期"}
{"action": "cookie", "operation": "set", "name": "sid", "value": "123", "reason": "写入 cookie"}
{"action": "drag_xy", "from_x": 100, "from_y": 200, "to_x": 300, "to_y": 200, "reason": "坐标拖拽滑块"}
{"action": "key_down", "key": "Control", "reason": "按住 Control"}
{"action": "key_up", "key": "Control", "reason": "抬起 Control"}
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
        if element.is_scrollable:
            parts.append("|SCROLL|")
            if element.scroll_info:
                parts.append(f"scroll={element.scroll_info}")
        if not element.is_enabled:
            parts.append("disabled=true")
        if element.frame_index:
            parts.append(f"(frame={element.frame_index})")
        if element.container:
            parts.append(f"({element.container})")
        lines.append("  ".join(parts))
    return "\n".join(lines)


def _compact_frame_text(value: str, *, limit: int = 160) -> str:
    """把 frame 文本压缩为单行并截断。"""
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)] + "…"


def has_child_frames(frames: list[FrameDescriptor] | None) -> bool:
    """判断快照是否包含主页面之外的子 frame。"""
    if not frames:
        return False
    return any(
        frame.frame_index != 0 or frame.parent_frame_index is not None
        for frame in frames
    )


def format_frames(frames: list[FrameDescriptor] | None) -> str:
    """格式化 iframe 元数据摘要；仅存在子 frame 时返回非空文本。"""
    if not has_child_frames(frames):
        return ""
    lines = ["iframe 信息（可用 read(kind=\"frame\") 查看完整元数据）："]
    for frame in frames or []:
        if frame.frame_index == 0 and frame.parent_frame_index is None:
            continue
        parts = [f"[frame={frame.frame_index}]"]
        if frame.parent_frame_index is not None:
            parts.append(f"parent={frame.parent_frame_index}")
        if frame.depth:
            parts.append(f"depth={frame.depth}")
        if frame.name:
            parts.append(f'name="{_compact_frame_text(frame.name, limit=60)}"')
        if frame.id:
            parts.append(f'id="{_compact_frame_text(frame.id, limit=60)}"')
        if frame.src:
            parts.append(f'src="{_compact_frame_text(frame.src)}"')
        if frame.srcdoc:
            parts.append(
                f'srcdoc="{_compact_frame_text(frame.srcdoc)}"'
            )
        if frame.url and frame.url != "about:blank":
            parts.append(f'url="{_compact_frame_text(frame.url)}"')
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
    frames: list[FrameDescriptor] | None = None,
) -> str:
    """组装单步执行提示词。

    :param goal: 用户任务目标。
    :param url: 当前页面 URL。
    :param title: 当前页面标题。
    :param elements: 当前元素列表。
    :param transcript_text: 已执行步骤摘要。
    :param last_result: 上一步执行结果。
    :param task_memory_text: 任务字段与进度记忆文本。
    :param frames: 当前页面 frame 元数据；仅存在子 frame 时展示。
    :return: 用户提示词文本。
    """
    elements_text = format_elements(elements) or "（当前页面没有可用元素）"
    frames_text = format_frames(frames)
    frames_section = f"\n{frames_text}\n" if frames_text else ""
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
{frames_section}
可用元素：
{elements_text}
{memory_section}
已执行步骤：
{transcript_text or "（尚未执行任何动作）"}

上一步结果：
{last_result or "（无）"}

请输出下一步动作 JSON。"""
