"""
Data Model for Document metadata and file attachments.
"""

from dataclasses import dataclass, field, asdict
import uuid
import datetime


@dataclass
class DocumentItem:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    name: str = ""
    file_path: str = ""
    file_type: str = "PDF"           # "PDF", "Presentation", "Image", "Text", "Video", "Other"
    file_size_bytes: int = 0
    upload_date: str = field(default_factory=lambda: datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))
    tags: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "DocumentItem":
        return cls(
            id=data.get("id", str(uuid.uuid4())),
            name=data.get("name", ""),
            file_path=data.get("file_path", ""),
            file_type=data.get("file_type", "PDF"),
            file_size_bytes=data.get("file_size_bytes", 0),
            upload_date=data.get("upload_date", datetime.datetime.now().strftime("%Y-%m-%d %H:%M")),
            tags=data.get("tags", [])
        )
