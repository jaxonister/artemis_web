"""报告展示用的中文标签映射。"""

ACTION_LABELS = {
    "navigate": "导航",
    "click": "点击",
    "fill": "填写",
    "type": "输入",
    "clear": "清空",
    "focus": "聚焦",
    "focus_and_clear": "聚焦并清空",
    "erase": "删除字符",
    "upload": "上传",
    "download": "下载",
    "double_click": "双击",
    "right_click": "右键点击",
    "long_press": "长按",
    "click_sequence": "连续点击",
    "batch": "批量操作",
    "dismiss_overlays": "关闭弹窗",
    "block_page": "反爬拦截",
    "finish_check": "完成校验",
    "ocr": "图片文字识别",
    "solve_captcha": "识别并填入",
    "hover": "悬停",
    "drag": "拖拽",
    "drag_xy": "坐标拖拽",
    "swipe": "滑动",
    "click_xy": "坐标点击",
    "viewport": "设置视口",
    "storage": "存储操作",
    "cookie": "Cookie 操作",
    "clipboard": "剪贴板操作",
    "press_key": "按键",
    "key_down": "按下按键",
    "key_up": "抬起按键",
    "select": "下拉选择",
    "choose": "自定义下拉选择",
    "date": "日期选择",
    "check": "勾选",
    "uncheck": "取消勾选",
    "history": "前进/后退",
    "reload": "刷新",
    "tabs": "标签页",
    "scroll": "滚动",
    "wait": "等待",
    "read": "读取",
    "assert": "断言",
    "screenshot": "截图",
    "eval_js": "执行 JS",
    "finish": "结束",
    "request_human": "请求人工",
}

STATUS_LABELS = {
    "ok": "成功",
    "error": "失败",
    "intercepted": "校验拦截",
    "waiting": "等待人工",
    "SUCCESS": "成功",
    "FAILED": "失败",
    "PARTIAL": "部分完成",
}

STRATEGY_LABELS = {
    "test_id": "Test ID",
    "role_exact": "角色精确",
    "role_partial": "角色模糊",
    "label": "Label",
    "placeholder": "Placeholder",
    "text": "文本",
    "css": "CSS",
    "xpath": "XPath",
    "css_disambiguated": "CSS/XPath 消歧",
    "coordinate": "坐标",
}

ASSERTION_STATUS_LABELS = {
    "passed": "通过",
    "failed": "失败",
    "unchecked": "未判定",
    "inconclusive": "未判定",
}

ALERT_LEVEL_LABELS = {
    "error": "错误",
    "warning": "警告",
    "success": "成功",
    "info": "信息",
}


def _translate(mapping: dict[str, str], value: str) -> str:
    """按映射翻译，未知值原样返回。"""
    if not value:
        return "—"
    return mapping.get(value, value)


def action_label(value: str) -> str:
    """动作中文名。"""
    return _translate(ACTION_LABELS, value)


def status_label(value: str) -> str:
    """状态中文名。"""
    return _translate(STATUS_LABELS, value)


def strategy_label(value: str) -> str:
    """定位策略中文名。"""
    return _translate(STRATEGY_LABELS, value)


def assertion_label(value: str) -> str:
    """断言状态中文名。"""
    return _translate(ASSERTION_STATUS_LABELS, value)


def alert_level_label(value: str) -> str:
    """提示级别中文名。"""
    return _translate(ALERT_LEVEL_LABELS, value)
