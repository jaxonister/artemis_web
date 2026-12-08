"""把元素描述转换为 Playwright 同步代码。

生成与运行时一致的定位：优先使用 trace 中实际命中的层级；
iframe 内元素会带上 ``page.frames[n]`` 前缀；运行时靠 CSS/XPath
消歧的元素，生成代码同样使用精确的 XPath，避免语义定位多命中。
"""


def _frame_owner(element: dict) -> str:
    """返回元素所属的页面/Frame 前缀。

    :param element: 元素字典（来自 trace 的 target）。
    :return: ``page`` 或 ``page.frames[n]``。
    """
    frame_index = int(element.get("frame_index") or 0)
    if frame_index <= 0:
        return "page"
    return f"page.frames[{frame_index}]"


def _normalized_xpath(element: dict) -> str:
    """返回规范化后的 XPath 字符串（不存在时为空串）。"""
    xpath = str(element.get("xpath") or "").strip()
    if not xpath:
        return ""
    if not xpath.startswith(("/", "(", ".")):
        xpath = "/" + xpath
    return xpath


def locator_to_code(element: dict, *, strategy: str = "") -> str:
    """按语义优先级生成定位表达式。

    已知运行时命中的 ``strategy`` 时，优先复现该策略；否则按固定优先级
    依次尝试语义定位、CSS 与 XPath。

    :param element: 元素字典（来自 trace 的 target）。
    :param strategy: 运行时实际命中的定位策略。
    :return: Playwright 定位代码，例如 ``page.get_by_role('button', name='登录')``。
    :raises ValueError: 元素缺少可用定位信息时。
    """
    owner = _frame_owner(element)
    test_id = str(element.get("test_id") or "").strip()
    role = str(element.get("role") or "").strip()
    name = str(element.get("name") or "").strip()
    label = str(element.get("label") or "").strip()
    placeholder = str(element.get("placeholder") or "").strip()
    text = str(element.get("text") or name).strip()
    css_path = str(element.get("css_path") or "").strip()
    xpath = _normalized_xpath(element)

    if strategy == "css_disambiguated":
        if xpath:
            return f"{owner}.locator('xpath={xpath}')"
        if css_path:
            return f"{owner}.locator({css_path!r})"
    if strategy == "xpath" and xpath:
        return f"{owner}.locator('xpath={xpath}')"
    if strategy == "css" and css_path:
        return f"{owner}.locator({css_path!r})"
    if strategy == "test_id" and test_id:
        return f"{owner}.get_by_test_id({test_id!r})"
    if strategy == "role_exact" and role and name:
        return (
            f"{owner}.get_by_role("
            f"{role!r}, name={name!r}, exact=True)"
        )
    if strategy == "role_partial" and role and name:
        return f"{owner}.get_by_role({role!r}, name={name!r})"
    if strategy == "label" and label:
        return f"{owner}.get_by_label({label!r})"
    if strategy == "placeholder" and placeholder:
        return f"{owner}.get_by_placeholder({placeholder!r})"
    if strategy == "text" and text:
        return f"{owner}.get_by_text({text!r})"

    if test_id:
        return f"{owner}.get_by_test_id({test_id!r})"
    if role and name:
        return f"{owner}.get_by_role({role!r}, name={name!r})"
    if label:
        return f"{owner}.get_by_label({label!r})"
    if placeholder:
        return f"{owner}.get_by_placeholder({placeholder!r})"
    if text:
        return f"{owner}.get_by_text({text!r})"
    if css_path:
        return f"{owner}.locator({css_path!r})"
    if xpath:
        return f"{owner}.locator('xpath={xpath}')"

    raise ValueError("元素缺少可生成测试代码的定位信息")
