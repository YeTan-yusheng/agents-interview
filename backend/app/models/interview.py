import json
from datetime import datetime
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.scenes import session_rounds
from app.models.base import Base

STATUS_ONGOING = "ongoing"
STATUS_COMPLETED = "completed"


class Interview(Base):
    __tablename__ = "interviews"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    topic: Mapped[str] = mapped_column(String(200))
    scene: Mapped[str] = mapped_column(String(32), default="job", server_default="job")
    company: Mapped[str] = mapped_column(String(120), default="", server_default="")
    position: Mapped[str] = mapped_column(String(120), default="", server_default="")
    difficulty: Mapped[str] = mapped_column(String(16), default="standard", server_default="standard")
    selected_rounds: Mapped[str] = mapped_column(String(200), default="", server_default="")
    current_round: Mapped[str] = mapped_column(String(32), default="hr", server_default="hr")
    status: Mapped[str] = mapped_column(String(16), default=STATUS_ONGOING)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    evaluation: Mapped[str | None] = mapped_column(Text)
    report_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    messages: Mapped[list["Message"]] = relationship(
        back_populates="interview", order_by="Message.id", cascade="all, delete-orphan"
    )
    question_scores: Mapped[list["QuestionScore"]] = relationship(
        back_populates="interview",
        order_by="QuestionScore.question_index",
        cascade="all, delete-orphan",
    )

    @property
    def rounds(self) -> list[str]:
        picked = [r for r in (self.selected_rounds or "").split(",") if r]
        return session_rounds(self.scene, picked)

    @property
    def has_report(self) -> bool:
        return bool(self.report_json)


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    interview_id: Mapped[int] = mapped_column(ForeignKey("interviews.id"), index=True)
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    round: Mapped[str] = mapped_column(String(32), default="", server_default="")
    is_followup: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    probe_focus: Mapped[str] = mapped_column(String(64), default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    interview: Mapped["Interview"] = relationship(back_populates="messages")


class QuestionScore(Base):
    __tablename__ = "question_scores"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    interview_id: Mapped[int] = mapped_column(ForeignKey("interviews.id"), index=True)
    question_index: Mapped[int] = mapped_column(Integer)
    round: Mapped[str] = mapped_column(String(32), default="", server_default="")
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(String(255), default="", server_default="")
    dimensions_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    interview: Mapped["Interview"] = relationship(back_populates="question_scores")

    @property
    def index(self) -> int:
        return self.question_index

    @property
    def dimensions(self) -> list[dict]:
        try:
            data = json.loads(self.dimensions_json or "[]")
            return data if isinstance(data, list) else []
        except Exception:
            return []
