"""Text extraction from PDF and DOCX. Images (including photos) are never read."""
from __future__ import annotations

import io
import re
from pathlib import Path

SECTION_WORDS = {
    "summary", "profile", "objective", "experience", "work experience", "employment",
    "employment history", "education", "skills", "technical skills", "projects",
    "certifications", "publications", "languages", "interests", "awards", "references",
    "personal details", "contact", "professional experience", "personal information"}


class CVParseError(ValueError):
    """The file cannot be turned into text. The message is safe to show a candidate."""


def is_section_heading(line: str) -> bool:
    return line.strip().strip(":#").strip().lower() in SECTION_WORDS


def _mark_headings(text: str) -> str:
    lines = []
    for line in text.replace("\r", "").splitlines():
        line = re.sub(r"[ \t]+", " ", line).strip()
        lines.append(f"## {line.strip(':# ')}" if is_section_heading(line) else line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _pdf_text(data: bytes) -> str:
    import pymupdf

    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass:
                raise CVParseError("This PDF is password-protected.")
            return "\n".join(page.get_text("text") for page in doc)
    except CVParseError:
        raise
    except Exception as exc:
        raise CVParseError("This PDF could not be read.") from exc


def _docx_text(data: bytes) -> str:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:
        raise CVParseError("This DOCX could not be read.") from exc
    parts: list[str] = []
    for section in document.sections:
        parts += [p.text for p in section.header.paragraphs]
    for child in document.element.body.iterchildren():
        if child.tag.endswith("}p"):
            parts.append(Paragraph(child, document).text)
        elif child.tag.endswith("}tbl"):
            for row in Table(child, document).rows:
                parts.append(" | ".join(dict.fromkeys(c.text.strip() for c in row.cells)))
    return "\n".join(parts)


def parse_cv(data: bytes, filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        text = _pdf_text(data)
    elif suffix == ".docx":
        text = _docx_text(data)
    else:
        raise CVParseError("Please upload a PDF or DOCX file.")
    text = _mark_headings(text)
    if len(text) < 50:
        raise CVParseError("No readable text was found. Scanned image CVs are not supported.")
    return text
