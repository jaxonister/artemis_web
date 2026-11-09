"""浏览器会话参数解析。"""


def resolve_browser_options(*, headless: bool, human_takeover: bool) -> dict:
    """根据是否需要人工接管决定浏览器模式。

    :param headless: 配置的无头模式。
    :param human_takeover: 是否允许人工接管。
    :return: 浏览器启动参数。
    """
    return {"headless": False if human_takeover else headless}
