"""ceshiren.com 真实站点冒烟用例（同步）。

运行方式：

    /Users/jaxon/Code/Venv/artemis_web/bin/python -m pytest \
      tests/integration/test_ceshiren_live.py -v -s

需要先在 .env 中配置 OPENAI_API_KEY / OPENAI_BASE_URL / OPENAI_MODEL。
本用例不做结果断言，任务状态、trace 与报告保留在 traces/live/ 下供人工查看。
"""

from pathlib import Path

from artemis_web.config.settings import settings
from artemis_web.llm.client import LLMClient
from artemis_web.runtime.task_registry import TaskRegistry
from artemis_web.trace.store import TraceStore

LIVE_TRACES_DIR = Path("traces/live")
# LIVE_GOAL = "打开 ceshiren.com 首页，点击登录,输入用户名demo,密码 demo,检查页面是否登录成功，然后结束任务"
LIVE_GOAL = """
1.访问网址：https://www.youlu.com，依次关闭页面自动弹出的选择类弹窗、广告弹窗。
2.点击页面右上角【登录 / 注册】按钮，等待登录弹窗加载完成。
3. 在登录弹窗区域，点击右上角【账号登录】切换选项。
4.切换至【密码登录】标签页： 
      点击手机号输入框，输入内容：18937260805
      点击密码输入框，输入内容：Cl118855@
      勾选《用户服务协议》复选框
      点击【立即登录】按钮提交
5.校验页面返回登录成功提示，确认正常进入首页。
6.点击顶部主导航栏【直播】，跳转至直播列表页面。
7.筛选条件设置： 
分类类别：选择「建筑学院」
项目筛选：选择「全部」
8.直播状态筛选：选择「即将开始」，加载对应列表数据。
9.数据分支判断： 
分支 1：列表无任何直播数据 → 终止本次测试流程。
分支 2：列表存在可预约直播数据 → 继续执行第 10 步。
10.点击任意课程的【立即预约】按钮，校验页面展示预约成功提示，流程结束。
分支3：列表内所有课程状态均为已预约。
11.随机点击任意一门课程，进入直播课程详情页，核对详情页预约状态为「已预约」；
对当前详情页面进行截图留存；
终止本次测试流程。
"""
# 0 表示不限制步数，任务执行到 finish 或触发超时/无进展保护
LIVE_MAX_STEPS = 0


def test_ceshiren_homepage_task() -> None:
    """执行一次真实任务，不做结果断言。"""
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
        headless=False,
        max_steps=LIVE_MAX_STEPS,
    )

    status = registry.get(task_id)
    print(f"task_id={task_id}")
    print(f"status={status.get('status')}")
    print(f"summary={status.get('summary')}")
    print(f"trace_dir={store.task_dir(task_id)}")
