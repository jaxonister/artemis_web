"""云汐登录页验证码真实用例（同步）。

运行方式：

    /Users/jaxon/Code/Venv/artemis_web/bin/python -m pytest \
      tests/integration/test_yunxi_live.py -v -s

本用例不做结果断言，task_id、trace 与报告保留在 traces/live/ 下供人工查看。
"""

from pathlib import Path

from artemis_web.config.settings import settings
from artemis_web.llm.client import LLMClient
from artemis_web.runtime.task_registry import TaskRegistry
from artemis_web.trace.store import TraceStore

LIVE_TRACES_DIR = Path("traces/live")
LOGIN_URL = (
    "https://yunxi.cloud-stage.dtyunxi.com/"
    "dtcloud-console-web-pc/#/login"
)
LIVE_GOAL = f"""
1. 打开网址：{LOGIN_URL}
2. 等待登录页加载完成，找到验证码输入框。
3. 使用 solve_captcha 识别验证码图片并填入验证码输入框。
4. 输入完成后结束任务，不需要点击登录。
"""
LIVE_MAX_STEPS = 6


def test_yunxi_captcha_task() -> None:
    """打开云汐登录页并识别填入验证码，不做结果断言。"""
    llm = LLMClient(
        api_key=settings.OPENAI_API_KEY,
        base_url=settings.OPENAI_BASE_URL,
        model=settings.OPENAI_MODEL,
        temperature=settings.OPENAI_TEMPERATURE,
    )
    store = TraceStore(LIVE_TRACES_DIR)
    registry = TaskRegistry(store=store)

    task_id = registry.run_sync(
        goal=LIVE_GOAL,
        human_takeover=False,
        llm=llm,
        headless=True,
        max_steps=LIVE_MAX_STEPS,
    )

    status = registry.get(task_id)
    print(f"task_id={task_id}")
    print(f"status={status.get('status')}")
    print(f"summary={status.get('summary')}")
    print(f"trace_dir={store.task_dir(task_id)}")
