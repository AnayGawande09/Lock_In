"""
File Management Service for processing uploaded study materials and metadata.
"""

from pathlib import Path
from typing import Optional, Dict, Tuple
from src.models.document_model import DocumentItem


class FileService:
    """
    Manages document file validation, type classification, formatting, and reading contents.
    """

    FILE_TYPES: Dict[str, str] = {
        # PDF
        ".pdf": "PDF",
        # Presentations
        ".ppt": "Presentation",
        ".pptx": "Presentation",
        # Word Documents
        ".doc": "Document",
        ".docx": "Document",
        # Images
        ".png": "Image",
        ".jpg": "Image",
        ".jpeg": "Image",
        ".webp": "Image",
        ".gif": "Image",
        # Text & Notes
        ".txt": "Text",
        ".md": "Text",
        ".py": "Text",
        ".json": "Text",
        # Videos
        ".mp4": "Video",
        ".mkv": "Video",
        ".avi": "Video",
        ".mov": "Video",
    }

    FILE_ICONS: Dict[str, str] = {
        "PDF": "📑",
        "Presentation": "📊",
        "Document": "📘",
        "Image": "🖼️",
        "Text": "📄",
        "Video": "🎬",
        "Other": "📁",
    }

    @classmethod
    def get_file_type(cls, file_path: Path) -> str:
        ext = file_path.suffix.lower()
        return cls.FILE_TYPES.get(ext, "Other")

    @classmethod
    def get_file_icon(cls, file_type: str) -> str:
        return cls.FILE_ICONS.get(file_type, "📁")

    @classmethod
    def format_file_size(cls, bytes_size: int) -> str:
        if bytes_size < 1024:
            return f"{bytes_size} B"
        elif bytes_size < 1024 * 1024:
            return f"{bytes_size / 1024:.1f} KB"
        elif bytes_size < 1024 * 1024 * 1024:
            return f"{bytes_size / (1024 * 1024):.1f} MB"
        else:
            return f"{bytes_size / (1024 * 1024 * 1024):.1f} GB"

    @classmethod
    def create_document_item(cls, file_path_str: str) -> Optional[DocumentItem]:
        path = Path(file_path_str)
        if not path.exists() or not path.is_file():
            return None

        file_type = cls.get_file_type(path)
        file_size = path.stat().st_size

        return DocumentItem(
            name=path.name,
            file_path=str(path),
            file_type=file_type,
            file_size_bytes=file_size,
        )

    @classmethod
    def read_document_content(cls, file_path_str: str) -> Tuple[str, str]:
        """
        Reads document file content.
        Returns: (content_type, text_or_image_path)
        content_type: 'text', 'markdown', 'image', 'pdf_text'
        """
        path = Path(file_path_str)
        if not path.exists():
            return ("text", f"File path does not exist: {file_path_str}")

        ext = path.suffix.lower()

        if ext in [".png", ".jpg", ".jpeg", ".webp", ".gif"]:
            return ("image", str(path))

        if ext == ".md":
            try:
                content = path.read_text(encoding="utf-8", errors="replace")
                return ("markdown", content)
            except Exception as e:
                return ("text", f"Error reading Markdown: {e}")

        if ext == ".pdf":
            try:
                import pypdf
                reader = pypdf.PdfReader(str(path))
                pages = []
                for idx, page in enumerate(reader.pages):
                    pages.append(f"--- Page {idx + 1} ---\n" + page.extract_text())
                full = "\n\n".join(pages)
                if not full.strip():
                    full = f"[PDF Document: {path.name}]\nNo extractable text in PDF."
                return ("pdf_text", full)
            except Exception:
                return ("pdf_text", f"--- PDF Document: {path.name} ---\n\n(View document details: {path})")

        # Default text files (.txt, .py, .json, etc.)
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
            return ("text", content)
        except Exception as e:
            return ("text", f"Error reading text file: {e}")
