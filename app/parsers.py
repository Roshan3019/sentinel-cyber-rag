from __future__ import annotations

import csv
import io
import json
import mimetypes
from dataclasses import dataclass
from pathlib import Path

from bs4 import BeautifulSoup

from .chunking import TextSegment, normalize_text


class DocumentParseError(ValueError):
    pass


@dataclass(slots=True)
class ParsedDocument:
    media_type: str
    segments: list[TextSegment]
    char_count: int


_TEXT_EXTENSIONS = {
    ".txt",
    ".md",
    ".markdown",
    ".csv",
    ".json",
    ".xml",
    ".yaml",
    ".yml",
    ".log",
    ".rst",
    ".adoc",
}


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise DocumentParseError("The file could not be decoded as text")


def _parse_pdf(data: bytes) -> list[TextSegment]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise DocumentParseError("PDF support requires pypdf") from exc
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as exc:
                raise DocumentParseError("Password-protected PDFs are not supported") from exc
        segments = []
        for page_number, page in enumerate(reader.pages, start=1):
            text = normalize_text(page.extract_text() or "")
            if text:
                segments.append(TextSegment(text=text, page=page_number))
        return segments
    except DocumentParseError:
        raise
    except Exception as exc:
        raise DocumentParseError(f"Unable to parse PDF: {exc}") from exc


def _parse_docx(data: bytes) -> list[TextSegment]:
    try:
        from docx import Document
    except ImportError as exc:
        raise DocumentParseError("DOCX support requires python-docx") from exc
    try:
        document = Document(io.BytesIO(data))
    except Exception as exc:
        raise DocumentParseError(f"Unable to parse DOCX: {exc}") from exc

    segments: list[TextSegment] = []
    section = "Document"
    buffer: list[str] = []

    def flush() -> None:
        if buffer:
            text = normalize_text("\n\n".join(buffer))
            if text:
                segments.append(TextSegment(text=text, section=section))
            buffer.clear()

    for paragraph in document.paragraphs:
        text = normalize_text(paragraph.text)
        if not text:
            continue
        style = (paragraph.style.name or "").lower() if paragraph.style else ""
        if style.startswith("heading"):
            flush()
            section = text[:200]
        else:
            buffer.append(text)
    flush()

    table_lines = []
    for table in document.tables:
        for row in table.rows:
            cells = [normalize_text(cell.text) for cell in row.cells]
            table_lines.append(" | ".join(cell for cell in cells if cell))
    if table_lines:
        segments.append(TextSegment(text="\n".join(table_lines), section="Tables"))
    return segments


def _parse_html(data: bytes) -> list[TextSegment]:
    soup = BeautifulSoup(_decode(data), "html.parser")
    for element in soup(["script", "style", "noscript", "svg"]):
        element.decompose()
    title = normalize_text(soup.title.get_text(" ", strip=True)) if soup.title else None
    text = normalize_text(soup.get_text("\n", strip=True))
    return [TextSegment(text=text, section=title)] if text else []


def _parse_text(extension: str, data: bytes) -> list[TextSegment]:
    text = _decode(data)
    if extension == ".json":
        try:
            text = json.dumps(json.loads(text), ensure_ascii=False, indent=2)
        except json.JSONDecodeError:
            pass
    elif extension == ".csv":
        try:
            rows = csv.reader(io.StringIO(text))
            text = "\n".join(" | ".join(row) for row in rows)
        except csv.Error:
            pass
    text = normalize_text(text)
    return [TextSegment(text=text)] if text else []


def parse_document(filename: str, data: bytes) -> ParsedDocument:
    safe_name = Path(filename).name
    extension = Path(safe_name).suffix.lower()
    media_type = mimetypes.guess_type(safe_name)[0] or "application/octet-stream"

    if extension == ".pdf":
        segments = _parse_pdf(data)
        media_type = "application/pdf"
    elif extension == ".docx":
        segments = _parse_docx(data)
        media_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif extension in {".html", ".htm"}:
        segments = _parse_html(data)
        media_type = "text/html"
    elif extension in _TEXT_EXTENSIONS:
        segments = _parse_text(extension, data)
        if media_type == "application/octet-stream":
            media_type = "text/plain"
    else:
        supported = "PDF, DOCX, HTML, TXT, Markdown, CSV, JSON, XML, YAML, LOG, RST, and ADOC"
        raise DocumentParseError(f"Unsupported file type. Supported formats: {supported}")

    char_count = sum(len(segment.text) for segment in segments)
    if not segments or char_count == 0:
        raise DocumentParseError("No extractable text was found in this file")
    return ParsedDocument(media_type=media_type, segments=segments, char_count=char_count)
