"""
Data Model for Todo Tasks.
"""

from dataclasses import dataclass, field, asdict
import uuid
import datetime


@dataclass
class Task:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    title: str = ""
    is_completed: bool = False
    created_at: str = field(default_factory=lambda: datetime.datetime.now().isoformat())

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Task":
        return cls(
            id=data.get("id", str(uuid.uuid4())),
            title=data.get("title", ""),
            is_completed=data.get("is_completed", False),
            created_at=data.get("created_at", datetime.datetime.now().isoformat())
        )
