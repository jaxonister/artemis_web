"""把元素描述转换为 Playwright 同步代码。"""


def locator_to_code(element: dict) -> str:
    """按语义优先级生成定位表达式。

    :param element: 元素字典（来自 trace 的 target）。
    :return: Playwright 定位代码，例如 ``page.get_by_role('button', name='登录')``。
    :raises ValueError: 元素缺少可用定位信息时。
    """
    test_id = str(element.get("test_id") or "").strip()
    if test_id:
        return f"page.get_by_test_id({test_id!r})"

    role = str(element.get("role") or "").strip()
    name = str(element.get("name") or "").strip()
    if role and name:
        return f"page.get_by_role({role!r}, name={name!r})"

    label = str(element.get("label") or "").strip()
    if label:
        return f"page.get_by_label({label!r})"

    placeholder = str(element.get("placeholder") or "").strip()
    if placeholder:
        return f"page.get_by_placeholder({placeholder!r})"

    text = str(element.get("text") or name).strip()
    if text:
        return f"page.get_by_text({text!r})"

    css_path = str(element.get("css_path") or "").strip()
    if css_path:
        return f"page.locator({css_path!r})"

    xpath = str(element.get("xpath") or "").strip()
    if xpath:
        if not xpath.startswith(("/", "(", ".")):
            xpath = "/" + xpath
        return f"page.locator('xpath={xpath}')"

    raise ValueError("元素缺少可生成测试代码的定位信息")
