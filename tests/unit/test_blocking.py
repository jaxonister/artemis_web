"""反爬/安全验证页面识别单元测试。"""

from artemis_web.perception.blocking import detect_block_page


def test_detects_whaleguard_block_page() -> None:
    """携程 Whaleguard 拦截页应被识别。"""
    info = detect_block_page(
        title="携程旅行网",
        url="https://flights.ctrip.com/online/channel/domestic",
        text="whaleguard blockId: 35f8eec3-fe03-4bb6-b5c8-574c00f20fb8",
    )
    assert info is not None
    assert info.label == "Whaleguard 反爬"


def test_detects_baidu_security_verification() -> None:
    """百度安全验证页应被识别。"""
    info = detect_block_page(
        title="百度安全验证",
        url="https://www.baidu.com/s?wd=playwright",
        text="Baidu Security Verification Verification failed",
    )
    assert info is not None
    assert info.label == "百度安全验证"


def test_detects_slider_verification() -> None:
    """包含安全验证与滑块字样时应识别为滑块验证。"""
    info = detect_block_page(
        title="安全验证",
        url="https://example.com",
        text="请完成安全验证，拖动滑块完成拼图",
    )
    assert info is not None


def test_detects_jd_rate_limit_page() -> None:
    """京东风控/频率限制页应被识别。"""
    info = detect_block_page(
        title="京东",
        url="https://cfe.m.jd.com/privatedomain/risk_handler/03101900/",
        text="内容太火爆了，请稍后再试",
    )
    assert info is not None
    assert info.label in {"风控拦截", "访问频率限制"}


def test_detects_cloudflare_verification() -> None:
    """Cloudflare 等待验证页应被识别。"""
    info = detect_block_page(
        title="Just a moment...",
        url="https://automationexercise.com/",
        text="Please wait while your request is being verified...",
    )
    assert info is not None
    assert info.label == "Cloudflare 验证"


def test_normal_login_page_is_not_blocked() -> None:
    """普通登录页即使包含验证码字样也不应被误判。"""
    info = detect_block_page(
        title="账号登录",
        url="https://example.com/login",
        text="请输入账号、密码和验证码，然后点击登录",
    )
    assert info is None


def test_empty_page_is_not_blocked() -> None:
    """空页面不应命中。"""
    assert detect_block_page(title="", url="", text="") is None
