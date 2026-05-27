"""Modelos de banco de dados do RadTask (SQLAlchemy)."""

import json
from datetime import datetime, date as date_type
from typing import Optional

from sqlalchemy import (
    Column, Integer, String, Float, Date, DateTime,
    ForeignKey, Text, event
)
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


class Task(Base):
    """Tarefa principal."""
    __tablename__ = "tasks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    status = Column(String(20), nullable=False, default="pending")
    # pending | in_progress | done | cancelled

    priority = Column(String(20), nullable=True)
    # low | medium | high | urgent

    category = Column(String(100), nullable=True)
    due_date = Column(Date, nullable=True)
    estimated_hours = Column(Float, nullable=True)
    alert_minutes_before = Column(Integer, nullable=True)
    gcal_event_id = Column(Text, nullable=True)  # IDs separados por vírgula

    created_at = Column(DateTime, nullable=False, default=datetime.now)
    updated_at = Column(DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)

    schedules = relationship(
        "Schedule",
        back_populates="task",
        cascade="all, delete-orphan",
        lazy="joined"
    )
    tags = relationship(
        "Tag",
        back_populates="task",
        cascade="all, delete-orphan",
        lazy="joined"
    )

    # --- helpers ---

    @property
    def tag_names(self) -> list[str]:
        return [t.name for t in self.tags]

    @property
    def status_label(self) -> str:
        labels = {
            "pending": "pendente",
            "in_progress": "em andamento",
            "done": "concluida",
            "cancelled": "cancelada",
        }
        return labels.get(self.status, self.status)

    @property
    def priority_label(self) -> str:
        labels = {
            "low": "baixa",
            "medium": "media",
            "high": "alta",
            "urgent": "urgente",
        }
        return labels.get(self.priority, self.priority or "-")

    def __repr__(self) -> str:
        return f"<Task id={self.id} title='{self.title}' status={self.status}>"


class Schedule(Base):
    """Janela de trabalho agendada para uma tarefa."""
    __tablename__ = "schedules"

    id = Column(Integer, primary_key=True, autoincrement=True)
    task_id = Column(Integer, ForeignKey("tasks.id"), nullable=False)

    # JSON: ["monday", "friday"] — null = sem recorrência semanal
    weekdays = Column(Text, nullable=True)

    start_time = Column(String(5), nullable=True)   # "09:00"
    end_time = Column(String(5), nullable=True)     # "10:00"
    repeat_until = Column(Date, nullable=True)
    specific_date = Column(Date, nullable=True)

    task = relationship("Task", back_populates="schedules")

    # --- helpers ---

    def get_weekdays(self) -> list[str]:
        if self.weekdays:
            return json.loads(self.weekdays)
        return []

    def set_weekdays(self, days: list[str] | None) -> None:
        self.weekdays = json.dumps(days) if days else None

    def weekdays_display(self) -> str:
        """Retorna dias da semana formatados em PT-BR abreviado."""
        day_map = {
            "monday": "Seg", "tuesday": "Ter", "wednesday": "Qua",
            "thursday": "Qui", "friday": "Sex", "saturday": "Sab", "sunday": "Dom",
        }
        days = self.get_weekdays()
        if not days:
            return "-"
        return "/".join(day_map.get(d, d) for d in days)

    def __repr__(self) -> str:
        return (
            f"<Schedule task_id={self.task_id} "
            f"days={self.weekdays} {self.start_time}-{self.end_time}>"
        )


class Tag(Base):
    """Tag livre associada a uma tarefa."""
    __tablename__ = "tags"

    id = Column(Integer, primary_key=True, autoincrement=True)
    task_id = Column(Integer, ForeignKey("tasks.id"), nullable=False)
    name = Column(String(100), nullable=False)

    task = relationship("Task", back_populates="tags")

    def __repr__(self) -> str:
        return f"<Tag task_id={self.task_id} name='{self.name}'>"
