"""执行步骤记录。"""

from pydantic import BaseModel, Field


class StepRecord(BaseModel):
    """单步执行记录。"""

    index: int
    action: dict
    status: str
    message: str = ""
    memory: str = ""
    before_url: str = ""
    after_url: str = ""
    target: dict = Field(default_factory=dict)
    screenshot_base64: str = ""
    strategy: str = ""
    perception: dict = Field(default_factory=dict)
    elements: list[dict] = Field(default_factory=list)
    assertion: dict | None = None
    targets: list[dict] = Field(default_factory=list)
    alerts: list[dict] = Field(default_factory=list)
    started_at: float = 0.0
    duration_ms: int = 0
    timings: dict = Field(default_factory=dict)


class Transcript:
    """按顺序保存执行步骤，并提供历史压缩。"""

    def __init__(self) -> None:
        self.steps: list[StepRecord] = []

    def add_step(self, *, record: StepRecord) -> None:
        """追加一条步骤记录。"""
        self.steps.append(record)

    def recent(self, count: int) -> list[StepRecord]:
        """返回最近若干条步骤。"""
        if count <= 0:
            return []
        return self.steps[-count:]

    def compact(self) -> str:
        """返回压缩后的历史文本。"""
        from artemis_web.memory.compaction import compact_transcript

        return compact_transcript(self.steps)
