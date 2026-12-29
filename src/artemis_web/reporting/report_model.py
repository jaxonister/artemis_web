"""报告数据模型。"""

from pydantic import BaseModel, Field


class AssertionItem(BaseModel):
    """一条断言记录。"""

    step: int
    kind: str = ""
    expected: str = ""
    actual: str = ""
    status: str = "unchecked"


class StepViewModel(BaseModel):
    """报告中的单步视图。"""

    index: int
    action_name: str = ""
    reason: str = ""
    target_summary: str = "—"
    strategy: str = ""
    status: str = ""
    display_status: str = ""
    is_finish_check: bool = False
    check_reason: str = ""
    check_missing: list[str] = Field(default_factory=list)
    message: str = ""
    display_message: str = ""
    message_preview: str = ""
    message_is_long: bool = False
    search_text: str = ""
    before_url: str = ""
    after_url: str = ""
    duration_ms: int = 0
    duration_bar_percent: int = 0
    screenshot: str = ""
    assertion: dict | None = None
    alerts: list[dict] = Field(default_factory=list)
    perception: dict = Field(default_factory=dict)
    action_json: str = ""
    sub_actions: list[dict] = Field(default_factory=list)
    timings: dict = Field(default_factory=dict)
    timings_net: dict = Field(default_factory=dict)
    assertion_failed: bool = False


class SlowStepItem(BaseModel):
    """最慢步骤条目。"""

    index: int
    action_name: str = ""
    target_summary: str = ""
    duration_ms: int = 0
    bar_percent: int = 0


class PerformanceSummary(BaseModel):
    """步骤耗时汇总。"""

    has_timings: bool = False
    snapshot_ms: int = 0
    llm_ms: int = 0
    screenshot_ms: int = 0
    action_ms: int = 0
    feedback_ms: int = 0
    other_ms: int = 0
    total_ms: int = 0
    average_step_ms: int = 0
    snapshot_percent: int = 0
    llm_percent: int = 0
    screenshot_percent: int = 0
    action_percent: int = 0
    feedback_percent: int = 0
    other_percent: int = 0
    slowest_steps: list[SlowStepItem] = Field(default_factory=list)


class TestSummary(BaseModel):
    """断言汇总。"""

    passed: int = 0
    failed: int = 0
    inconclusive: int = 0
    unchecked: int = 0


class ReportModel(BaseModel):
    """完整报告模型。"""

    task_id: str = ""
    report_title: str = ""
    status_label: str = "FAILED"
    goal: str = ""
    start_url: str = ""
    started_at: float = 0.0
    finished_at: float = 0.0
    duration_ms: int = 0
    model: str = ""
    browser_engine: str = ""
    headless: bool = False
    steps_count: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    summary: str = ""
    error: str = ""
    steps: list[StepViewModel] = Field(default_factory=list)
    assertions: list[AssertionItem] = Field(default_factory=list)
    alerts: list[dict] = Field(default_factory=list)
    test_summary: TestSummary = Field(default_factory=TestSummary)
    performance: PerformanceSummary = Field(
        default_factory=PerformanceSummary
    )
    environment: dict = Field(default_factory=dict)
    artifacts: dict = Field(default_factory=dict)
    failure_scene: dict = Field(default_factory=dict)
    generated_at: str = ""
