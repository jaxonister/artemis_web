"""Moodle 自然语言业务测试：多角色建课、出题、提交与批阅闭环。"""

from __future__ import annotations

import pytest

from helpers import describe_outcome, run_natural_task

pytestmark = pytest.mark.business

# 多角色 50+ 步长流程，任务预算高于默认 840 秒。
_LONG_TASK_BUDGET_SECONDS = 1800


def test_moodle_manager_teacher_student_course_workflow(
    unique_suffix: str,
) -> None:
    """manager 建课选课，teacher 添加资源与测验，student 学习提交，teacher 批阅。

    场景覆盖：manager 登录创建课程与选课 → teacher 添加 Page / Assignment /
    Quiz（3 道题）→ student 阅读并完成作业与测验 → teacher 批改作业并核对成绩。
    """
    goal = f"""打开 https://school.moodledemo.net/login/index.php，使用 manager / moodle26 登录。
进入 Courses / Manage courses and categories，在 Faculty of Education 分类下创建课程：
- 全名 Auto Flow 101 {unique_suffix}，简称 AF{unique_suffix}，简介 Automated business verification course {unique_suffix}；
- 课程格式选择站点提供的主题/自定义小节选项（如 Custom sections）；
- 其余保持默认，保存并确认课程创建成功。
进入该课程的 Participants 页面，通过 Enrol users 手动选课：
1. 搜索并选择 Jeffrey Sanders，角色 Teacher，提交并确认其出现在参与者列表；
2. 再次打开 Enrol users，搜索并选择 Barbara Gardner，角色 Student，提交并确认两人都在参与者列表。
退出登录，使用 teacher / moodle26 登录，打开课程 Auto Flow 101 {unique_suffix} 并开启编辑模式，依次添加：
1. Page：Add an activity or resource → Page，标题 Course Guide {unique_suffix}，正文 Welcome to Auto Flow 101 {unique_suffix}. Read this guide, submit the assignment, and finish the quiz.，保存并显示；
2. Assignment：Add an activity or resource → Assignment，标题 Practice Assignment {unique_suffix}，说明 Submit a short summary of the course guide.，将 Maximum grade 改为 100，保存并显示；
3. Quiz：Add an activity or resource → Quiz，标题 Practice Quiz {unique_suffix}，保存并显示，进入测验编辑页。
在测验编辑页依次添加 3 道题：
1. 点击 Add question，选择题型 Multiple choice：题干 What is 2 + 2?，选项填 3、4、5，将 4 设为正确答案（100%），分值 1，保存并返回测验页；
2. 再次点击 Add question，选择题型 True/False：题干 The sky is blue.，正确答案 True，分值 1，保存；不依赖默认值，明确把 Correct answer 设置为 True，保存前读取确认正确答案为 True；
3. 再次点击 Add question，选择题型 Short answer：题干 Type the word Artemis，答案 Artemis（100%），分值 1，保存；
读取测验页确认 3 道题都已加入，再返回课程页确认 Page、Assignment、Quiz 三项都可见。
退出登录，使用 student / moodle26 登录，打开课程：
1. 打开 Course Guide {unique_suffix} 确认正文；
2. 打开 Practice Assignment {unique_suffix}，在线文本填写 My assignment submission {unique_suffix}，提交并确认页面显示已提交/等待评分；
3. 打开 Practice Quiz {unique_suffix} 开始答题，依次作答第一题 4、第二题 True、第三题 Artemis，提交并确认显示完成或成绩。
退出登录，使用 teacher / moodle26 登录，进入课程：
1. 打开 Practice Assignment {unique_suffix} 提交记录，给学生评分 90，反馈填写 Good work {unique_suffix}，保存并确认保存成功；
2. 打开 Practice Quiz {unique_suffix} 作答结果确认 3 题均为正确；
3. 打开 Gradebook / Grades 确认学生作业成绩 90 和测验成绩已记录。
确认 Practice Quiz 作答结果中 3 道题均为正确及对应分数；若之前修改过已作答题目导致成绩未更新且页面没有可用的重评入口，如实记录当前成绩，不要反复在线找入口，继续完成 Gradebook 核对并以 finish 结束。
完成后以 success 结束，总结 manager、teacher、student 三个角色页面差异及作业/测验/成绩结果。不要删除课程或用户，不要修改站点管理设置。"""

    outcome = run_natural_task(
        goal,
        task_timeout_seconds=_LONG_TASK_BUDGET_SECONDS,
    )
    assert outcome.exit_code == 0, describe_outcome(outcome)
    assert outcome.status == "success", describe_outcome(outcome)
    assert outcome.report_html.exists(), describe_outcome(outcome)
