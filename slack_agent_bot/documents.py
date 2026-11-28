"""Extract plain text from uploaded PDF, DOCX, XLSX, and text files."""

from __future__ import annotations

import csv
import io
from pathlib import Path

from docx import Document
from openpyxl import load_workbook
from pypdf import PdfReader

TEXT_EXTENSIONS = {".txt", ".md", ".csv", ".json", ".log"}
SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".xlsx"} | TEXT_EXTENSIONS


class UnsupportedFileType(ValueError):
    pass


def extract_text(filename: str, data: bytes, max_chars: int = 200_000) -> str:
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        text = _pdf_text(data)
    elif ext == ".docx":
        text = _docx_text(data)
    elif ext == ".xlsx":
        text = _xlsx_text(data)
    elif ext in TEXT_EXTENSIONS:
        text = data.decode("utf-8", errors="replace")
    else:
        raise UnsupportedFileType(
            f"Unsupported file type '{ext or filename}'. Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )
    text = text.strip()
    if len(text) > max_chars:
        text = text[:max_chars] + "\n[truncated]"
    return text


def _pdf_text(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    pages = []
    for i, page in enumerate(reader.pages, start=1):
        pages.append(f"[Page {i}]\n{page.extract_text() or ''}")
    return "\n\n".join(pages)


def _docx_text(data: bytes) -> str:
    doc = Document(io.BytesIO(data))
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text.strip() for cell in row.cells))
    return "\n".join(parts)


def _xlsx_text(data: bytes) -> str:
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    parts = []
    for ws in wb.worksheets:
        parts.append(f"[Sheet: {ws.title}]")
        for row in ws.iter_rows(values_only=True):
            if any(c is not None for c in row):
                buf = io.StringIO()
                csv.writer(buf).writerow(["" if c is None else c for c in row])
                parts.append(buf.getvalue().rstrip("\r\n"))
    return "\n".join(parts)
