"""
File Management Service for processing uploaded study materials and metadata.
"""

import logging
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Optional, Dict, Tuple, List
from src.models.document_model import DocumentItem

logger = logging.getLogger(__name__)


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

    @classmethod
    def extract_pdf_pages(cls, file_path_str: str) -> List[str]:
        """
        Extracts per-page text from a PDF file using pypdf (if installed) or PySide6 QPdfDocument.
        Returns a list of page strings, or an empty list if extraction fails.
        """
        path = Path(file_path_str)
        if not path.exists() or not path.is_file():
            return []

        try:
            import pypdf  # type: ignore
            reader = pypdf.PdfReader(str(path))
            return [(page.extract_text() or "").strip() for page in reader.pages]
        except Exception:
            pass

        try:
            from PySide6.QtPdf import QPdfDocument
            pdf_doc = QPdfDocument()
            err = pdf_doc.load(str(path))
            if err != QPdfDocument.Error.None_:
                return []
            page_count = pdf_doc.pageCount()
            pages: List[str] = []
            for idx in range(page_count):
                selection = pdf_doc.getAllText(idx)
                pages.append((selection.text() or "").strip() if selection.isValid() else "")
            return pages
        except Exception as e:
            logger.debug("PDF extraction failed for %s: %s", file_path_str, e)
            return []

    @classmethod
    def extract_docx_text(cls, file_path_str: str) -> str:
        """
        Extracts readable paragraph text from a .docx archive without external dependencies.
        """
        path = Path(file_path_str)
        if not path.exists() or not path.is_file():
            return ""
        try:
            with zipfile.ZipFile(path, "r") as zf:
                if "word/document.xml" not in zf.namelist():
                    return ""
                xml_bytes = zf.read("word/document.xml")
            root = ET.fromstring(xml_bytes)
            ns_w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
            paragraphs: List[str] = []
            for p_elem in root.iter(f"{ns_w}p"):
                runs = [t.text for t in p_elem.iter(f"{ns_w}t") if t.text]
                line = "".join(runs).strip()
                if line:
                    paragraphs.append(line)
            return "\n\n".join(paragraphs)
        except (zipfile.BadZipFile, ET.ParseError, OSError) as e:
            logger.debug("DOCX extraction failed for %s: %s", file_path_str, e)
            return ""

    @classmethod
    def extract_pptx_slides(cls, file_path_str: str) -> List[str]:
        """
        Extracts slide text in slide order from a .pptx archive without external dependencies.
        """
        path = Path(file_path_str)
        if not path.exists() or not path.is_file():
            return []
        try:
            with zipfile.ZipFile(path, "r") as zf:
                slide_names = [
                    name for name in zf.namelist()
                    if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)
                ]
                slide_names.sort(
                    key=lambda n: int(re.search(r"slide(\d+)\.xml$", n).group(1))
                )
                ns_a = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
                slides: List[str] = []
                for slide_name in slide_names:
                    root = ET.fromstring(zf.read(slide_name))
                    lines: List[str] = []
                    for p_elem in root.iter(f"{ns_a}p"):
                        runs = [t.text for t in p_elem.iter(f"{ns_a}t") if t.text]
                        line = "".join(runs).strip()
                        if line:
                            lines.append(line)
                    slides.append("\n".join(lines))
                return slides
        except (zipfile.BadZipFile, ET.ParseError, OSError) as e:
            logger.debug("PPTX extraction failed for %s: %s", file_path_str, e)
            return []
