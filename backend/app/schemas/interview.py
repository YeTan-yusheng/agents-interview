from datetime import datetime

from pydantic import BaseModel, Field, model_validator

from app.core.scenes import normalize_difficulty, normalize_scene, session_rounds


class InterviewCreate(BaseModel):
    topic: str = Field(default="", max_length=200, examples=["Python 后端开发"])
    scene: str = Field(default="job", max_length=32)
    company: str = Field(default="", max_length=120, examples=["字节跳动"])
    position: str = Field(default="", max_length=120, examples=["Python 后端工程师"])
    jd_text: str = Field(default="", max_length=20000)
    resume_text: str = Field(default="", max_length=20000)
    difficulty: str = Field(default="standard", max_length=16)
    rounds: list[str] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def _normalize(self) -> "InterviewCreate":
        self.scene = normalize_scene(self.scene)
        self.difficulty = normalize_difficulty(self.difficulty)
        self.company = (self.company or "").strip()
        self.position = (self.position or "").strip()
        self.topic = (self.topic or "").strip()
        if not self.topic and self.company:
            self.topic = f"{self.company} · {self.position}" if self.position else self.company
        if len(self.topic) < 2:
            raise ValueError("请填写目标单位或应聘方向（至少 2 个字）")
        if self.rounds:
            self.rounds = session_rounds(self.scene, self.rounds)
        return self


class MessageOut(BaseModel):
    id: int
    role: str
    content: str
    round: str = ""
    is_followup: bool = False
    probe_focus: str = ""
    created_at: datetime

    model_config = {"from_attributes": True}


class ScoreDimensionOut(BaseModel):
    dimension: str
    score: float
    comment: str


class QuestionScoreOut(BaseModel):
    index: int
    round: str
    question: str
    answer: str
    summary: str
    dimensions: list[ScoreDimensionOut] = []

    model_config = {"from_attributes": True}


class RoundScoreOut(BaseModel):
    round: str
    dimensions: list[ScoreDimensionOut] = []
    summary: str = ""


class ReviewReportOut(BaseModel):
    total_score: float = 0.0
    radar: dict[str, float] = {}
    round_summaries: list[RoundScoreOut] = []
    improvement_plan: list[str] = []
    markdown: str = ""
    company: str = ""
    position: str = ""
    scene: str = "job"
    difficulty: str = "standard"
    rounds_done: list[str] = []
    is_early_exit: bool = False
    generated_at: str = ""
    answer_count: int = 0
    highlights: list[str] = []
    weaknesses: list[str] = []
    question_scores: list[QuestionScoreOut] = []


class InterviewSummaryOut(BaseModel):
    id: int
    topic: str
    scene: str = "job"
    company: str = ""
    position: str = ""
    difficulty: str = "standard"
    rounds: list[str] = []
    current_round: str = "hr"
    status: str
    created_at: datetime
    evaluation: str | None = None
    has_report: bool = False

    model_config = {"from_attributes": True}


class InterviewOut(InterviewSummaryOut):
    messages: list[MessageOut] = []
    question_scores: list[QuestionScoreOut] = []
    report: ReviewReportOut | None = None


class AnswerCreate(BaseModel):
    content: str = Field(min_length=1,max_length=2000,examples=["索引是把查询从全表扫描优化为树查找"])