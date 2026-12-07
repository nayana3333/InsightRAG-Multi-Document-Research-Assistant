"""PDF text extraction and boundary-aware chunking."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 200
# How far back from the hard limit we look for a natural place to cut.
_BOUNDARY_WINDOW = 200
_SEPARATORS = ("\n\n", "\n", ". ", "? ", "! ", "; ", ", ", " ")


class NoExtractableTextError(ValueError):
    """The PDF has no text layer (for example a scan), so there is nothing to index."""


@dataclass(frozen=True)
class Chunk:
    """A retrievable passage with enough provenance to cite it."""

    chunk_id: str
    document_id: str
    file_name: str
    page: int  # 1-based
    text: str


def split_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[tuple[int, str]]:
    """Splits text into overlapping windows, preferring paragraph/sentence/word breaks.

    Returns ``(start_offset, chunk_text)`` pairs. Offsets are stable for a given
    input, which makes chunk identifiers reproducible.
    """
    if overlap >= size:
        raise ValueError("overlap must be smaller than size")
    text = text.strip()
    chunks: list[tuple[int, str]] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            window_start = max(start + size - _BOUNDARY_WINDOW, start + 1)
            for separator in _SEPARATORS:
                cut = text.rfind(separator, window_start, end)
                if cut != -1:
                    end = cut + len(separator)
                    break
        piece = text[start:end].strip()
        if piece:
            chunks.append((start, piece))
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks


def extract_chunks(pdf_path: str | Path, document_id: str, file_name: str) -> list[Chunk]:
    """Reads a PDF and returns its chunks. Raises NoExtractableTextError if it has no text layer."""
    reader = PdfReader(str(pdf_path))
    chunks: list[Chunk] = []
    for page_number, page in enumerate(reader.pages, start=1):
        for start, piece in split_text(page.extract_text() or ""):
            chunk_id = hashlib.sha1(f"{document_id}:{page_number}:{start}".encode()).hexdigest()
            chunks.append(Chunk(chunk_id, document_id, file_name, page_number, piece))
    if not chunks:
        raise NoExtractableTextError("The PDF has no extractable text. Scanned PDFs are not supported yet.")
    return chunks
