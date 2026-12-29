"""按键名归一化单元测试。"""

from artemis_web.drivers.playwright_driver import normalize_key_name


def test_normalize_page_and_arrow_aliases() -> None:
    """Page/Arrow 常见别名应归一化为 Playwright 键名。"""
    assert normalize_key_name("Page_Down") == "PageDown"
    assert normalize_key_name("page_down") == "PageDown"
    assert normalize_key_name("pagedown") == "PageDown"
    assert normalize_key_name("PGDN") == "PageDown"
    assert normalize_key_name("Page_Up") == "PageUp"
    assert normalize_key_name("pageup") == "PageUp"
    assert normalize_key_name("PGUP") == "PageUp"
    assert normalize_key_name("Arrow_Down") == "ArrowDown"
    assert normalize_key_name("arrow_up") == "ArrowUp"
    assert normalize_key_name("arrowleft") == "ArrowLeft"
    assert normalize_key_name("Arrow_Right") == "ArrowRight"


def test_normalize_common_key_aliases() -> None:
    """常见按键别名应统一，组合键逐段归一化。"""
    assert normalize_key_name("Esc") == "Escape"
    assert normalize_key_name("escape") == "Escape"
    assert normalize_key_name("Spacebar") == "Space"
    assert normalize_key_name("space") == "Space"
    assert normalize_key_name("Return") == "Enter"
    assert normalize_key_name("Ctrl") == "Control"
    assert normalize_key_name("Control+Page_Down") == "Control+PageDown"
    assert normalize_key_name("Shift+Arrow_Down") == "Shift+ArrowDown"


def test_normalize_unknown_and_special_keys_unchanged() -> None:
    """未知按键与单字符按键保持原样，不吞错也不改写。"""
    assert normalize_key_name("NotAKey") == "NotAKey"
    assert normalize_key_name("A") == "A"
    assert normalize_key_name("F5") == "F5"
    assert normalize_key_name("+") == "+"
