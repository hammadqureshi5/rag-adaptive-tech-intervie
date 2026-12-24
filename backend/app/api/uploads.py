"""Upload validation: size, extension, file signature and unpacked size."""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

from fastapi import HTTPException, UploadFile

MAX_UNPACKED_BYTES = 100 * 1024 * 1024


def read_upload(file: UploadFile, max_mb: float, allowed: set[str]) -> bytes:
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in allowed:
        raise HTTPException(415, f"Please upload one of: {', '.join(sorted(allowed))}.")
    limit = int(max_mb * 1024 * 1024)
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"The file is larger than {max_mb:g} MB.")
    if not data:
        raise HTTPException(422, "The file is empty.")
    if suffix == ".pdf" and b"%PDF-" not in data[:1024]:
        raise HTTPException(415, "This is not a valid PDF file.")
    if suffix == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                size = sum(i.file_size for i in archive.infolist())
                valid = "word/document.xml" in archive.namelist() and size <= MAX_UNPACKED_BYTES
        except zipfile.BadZipFile:
            valid = False
        if not valid:
            raise HTTPException(415, "This is not a valid DOCX file.")
    return data
