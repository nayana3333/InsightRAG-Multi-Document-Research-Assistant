"""Upload validation."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from fastapi import HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from pypdf import PdfReader

from settings import get_settings


@dataclass(frozen=True)
class ValidatedPdf:
    file_name: str
    contents: bytes
    sha256: str
    page_count: int


def _inspect(contents: bytes) -> int:
    reader = PdfReader(BytesIO(contents))
    if reader.is_encrypted:
        raise HTTPException(status_code=422, detail="Password-protected PDFs are not supported.")
    return len(reader.pages)


async def validate_pdf(file: UploadFile) -> ValidatedPdf:
    """Checks extension, size, magic bytes, encryption, corruption and page count."""
    settings = get_settings()
    file_name = Path(file.filename or "upload.pdf").name  # strips any client-supplied path
    if Path(file_name).suffix.lower() != ".pdf":
        raise HTTPException(status_code=415, detail="Only PDF files are supported.")
    contents = await file.read(settings.max_file_size_bytes + 1)
    if not contents:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    if len(contents) > settings.max_file_size_bytes:
        limit_mb = settings.max_file_size_bytes // (1024 * 1024)
        raise HTTPException(status_code=413, detail=f"PDF exceeds the {limit_mb} MB upload limit.")
    if not contents.startswith(b"%PDF-"):
        raise HTTPException(status_code=415, detail="The file is not a valid PDF.")
    try:
        page_count = await run_in_threadpool(_inspect, contents)
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(status_code=422, detail="The PDF is damaged or unreadable.") from error
    if page_count == 0:
        raise HTTPException(status_code=422, detail="The PDF does not contain any pages.")
    if page_count > settings.max_pdf_pages:
        raise HTTPException(status_code=413, detail=f"PDF exceeds the {settings.max_pdf_pages}-page processing limit.")
    return ValidatedPdf(file_name, contents, hashlib.sha256(contents).hexdigest(), page_count)
