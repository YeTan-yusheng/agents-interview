from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, String, Text, func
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

    messages: Mapped[list["Message"]] = relationship(
        back_populates="interview", order_by="Message.id"
    )

    @property
    def rounds(self) -> list[str]:
        picked = [r for r in (self.selected_rounds or "").split(",") if r]
        return session_rounds(self.scene, picked)


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    interview_id: Mapped[int] = mapped_column(ForeignKey("interviews.id"), index=True)
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    interview: Mapped["Interview"] = relationship(back_populates="messages")
