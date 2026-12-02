"""
Office document -> PDF conversion pipeline for LockIn.

Converts DOC/DOCX/PPT/PPTX to PDF so they render through the same
QPdfView-based viewer already used for native PDFs (see
src/views/components/pdf_viewer.py) rather than a second, separately
-maintained rendering path.

Two independent backends are tried, in order, so the feature works whether
the user has LibreOffice or Microsoft Office installed (neither is a pip
package, both are external applications):

  1. LibreOffice headless (`soffice --headless --convert-to pdf`)
  2. Microsoft Word / PowerPoint COM automation (pywin32), if LibreOffice
     isn't found but Office is installed

Results are cached by (source path, source mtime) under the system temp
directory so the same document isn't reconverted every time it's opened.
"""

import hashlib
import shutil
import subprocess
import tempfile
import winreg
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QThread, Signal

CACHE_DIR = Path(tempfile.gettempdir()) / "lockin_office_cache"
CONVERT_TIMEOUT_SECONDS = 60

NO_CONVERTER_MESSAGE = (
    "No document converter is available.\n"
    "Install LibreOffice (free: https://www.libreoffice.org/download/) "
    "or Microsoft Office to view PPT/PPTX/DOC/DOCX files."
)

_SOFFICE_CANDIDATES = [
    "soffice",
    "soffice.exe",
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
]

_WORD_EXTENSIONS = (".doc", ".docx")
_POWERPOINT_EXTENSIONS = (".ppt", ".pptx")

# Microsoft Office format constants (avoids requiring the win32com constants
# module to be generated/cached ahead of time).
_WD_FORMAT_PDF = 17
_PP_SAVE_AS_PDF = 32


class OfficeConversionError(Exception):
    """Raised when a DOCX/PPT/PPTX file cannot be converted to PDF by any backend."""


# ---------------------------------------------------------------------------
# Backend availability
# ---------------------------------------------------------------------------
def find_soffice() -> Optional[str]:
    """Locates the LibreOffice headless executable, or None if not installed."""
    for candidate in _SOFFICE_CANDIDATES:
        resolved = shutil.which(candidate)
        if resolved:
            return resolved
        if Path(candidate).exists():
            return candidate
    return None


def _com_registered(prog_id: str) -> bool:
    """Checks the COM ProgID is registered, without launching the application."""
    try:
        winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, prog_id)
        return True
    except OSError:
        return False


def word_com_available() -> bool:
    return _com_registered("Word.Application")


def powerpoint_com_available() -> bool:
    return _com_registered("PowerPoint.Application")


# ---------------------------------------------------------------------------
# Cache key
# ---------------------------------------------------------------------------
def _cache_key(source_path: Path) -> str:
    stat = source_path.stat()
    digest = hashlib.sha1(f"{source_path.resolve()}::{stat.st_mtime_ns}".encode()).hexdigest()
    return digest


# ---------------------------------------------------------------------------
# Backend: LibreOffice headless
# ---------------------------------------------------------------------------
def _convert_via_libreoffice(soffice: str, source_path: Path, out_pdf: Path):
    try:
        result = subprocess.run(
            [
                soffice, "--headless", "--norestore", "--convert-to", "pdf",
                "--outdir", str(CACHE_DIR), str(source_path),
            ],
            capture_output=True,
            text=True,
            timeout=CONVERT_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        raise OfficeConversionError(f"timed out after {CONVERT_TIMEOUT_SECONDS}s")
    except OSError as e:
        raise OfficeConversionError(f"could not launch LibreOffice: {e}")

    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise OfficeConversionError(detail or f"exited with code {result.returncode}")

    produced_pdf = CACHE_DIR / f"{source_path.stem}.pdf"
    if not produced_pdf.exists():
        raise OfficeConversionError("reported success but no PDF was produced")

    produced_pdf.replace(out_pdf)


# ---------------------------------------------------------------------------
# Backend: Microsoft Office COM automation
# ---------------------------------------------------------------------------
def _convert_via_word_com(source_path: Path, out_pdf: Path):
    import pythoncom
    import win32com.client

    pythoncom.CoInitialize()
    try:
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = False
        try:
            doc = word.Documents.Open(str(source_path.resolve()), ReadOnly=True)
            try:
                doc.SaveAs(str(out_pdf.resolve()), FileFormat=_WD_FORMAT_PDF)
            finally:
                doc.Close(False)
        finally:
            word.Quit()
    finally:
        pythoncom.CoUninitialize()


def _convert_via_powerpoint_com(source_path: Path, out_pdf: Path):
    import pythoncom
    import win32com.client

    pythoncom.CoInitialize()
    try:
        powerpoint = win32com.client.DispatchEx("PowerPoint.Application")
        try:
            presentation = powerpoint.Presentations.Open(
                str(source_path.resolve()), WithWindow=False
            )
            try:
                presentation.SaveAs(str(out_pdf.resolve()), FileFormat=_PP_SAVE_AS_PDF)
            finally:
                presentation.Close()
        finally:
            powerpoint.Quit()
    finally:
        pythoncom.CoUninitialize()


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------
def convert_to_pdf(source_path_str: str) -> str:
    """
    Converts a DOC/DOCX/PPT/PPTX file to PDF and returns the path to the
    resulting PDF. Tries LibreOffice first, then Microsoft Office COM
    automation. Cached by source path + mtime, so an unchanged file is
    converted at most once.

    Raises OfficeConversionError if neither backend is available, the
    source file is missing, or every available backend fails.
    """
    source_path = Path(source_path_str)
    if not source_path.exists():
        raise OfficeConversionError(f"File not found: {source_path_str}")

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cached_pdf = CACHE_DIR / f"{_cache_key(source_path)}.pdf"
    if cached_pdf.exists():
        return str(cached_pdf)

    ext = source_path.suffix.lower()
    attempts = []  # (backend_name, callable) — tried in order until one succeeds

    soffice = find_soffice()
    if soffice:
        attempts.append(("LibreOffice", lambda: _convert_via_libreoffice(soffice, source_path, cached_pdf)))

    if ext in _WORD_EXTENSIONS and word_com_available():
        attempts.append(("Microsoft Word", lambda: _convert_via_word_com(source_path, cached_pdf)))
    elif ext in _POWERPOINT_EXTENSIONS and powerpoint_com_available():
        attempts.append(("Microsoft PowerPoint", lambda: _convert_via_powerpoint_com(source_path, cached_pdf)))

    if not attempts:
        raise OfficeConversionError(NO_CONVERTER_MESSAGE)

    errors = []
    for backend_name, attempt in attempts:
        try:
            attempt()
            return str(cached_pdf)
        except Exception as e:
            errors.append(f"{backend_name}: {e}")

    raise OfficeConversionError(
        f"Could not convert '{source_path.name}' to PDF.\n" + "\n".join(errors)
    )


class OfficeConvertWorker(QThread):
    """
    Runs convert_to_pdf() off the UI thread so opening a DOCX/PPTX doesn't
    freeze the app for the several seconds LibreOffice/Office can take to
    start up.
    """
    converted = Signal(str, str)   # (source_path, pdf_path)
    failed = Signal(str, str)      # (source_path, error_message)

    def __init__(self, source_path: str):
        super().__init__()
        self.source_path = source_path

    def run(self):
        try:
            pdf_path = convert_to_pdf(self.source_path)
            self.converted.emit(self.source_path, pdf_path)
        except OfficeConversionError as e:
            self.failed.emit(self.source_path, str(e))
        except Exception as e:
            self.failed.emit(self.source_path, f"Unexpected conversion error: {e}")
