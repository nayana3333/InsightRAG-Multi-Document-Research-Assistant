import pytest

from rag.chunking import NoExtractableTextError, extract_chunks, split_text
from tests.helpers import HANDBOOK_PAGES, make_pdf


def test_short_text_is_one_chunk():
    assert split_text("hello world") == [(0, "hello world")]


def test_chunks_overlap_and_never_exceed_size():
    text = " ".join(f"word{index}" for index in range(600))
    chunks = split_text(text, size=300, overlap=60)
    assert len(chunks) > 3
    assert all(len(piece) <= 300 for _, piece in chunks)
    # consecutive chunks share text, so a fact on a boundary is never lost
    first, second = chunks[0][1], chunks[1][1]
    assert first[-20:].strip() in second or second[:20].strip() in first


def test_chunks_break_on_word_boundaries():
    chunks = split_text("alpha beta gamma delta " * 50, size=100, overlap=20)
    assert all(not piece.startswith(("lpha", "eta", "amma", "elta")) for _, piece in chunks[1:])


def test_unbroken_text_still_makes_progress():
    chunks = split_text("x" * 5000, size=1000, overlap=200)
    assert sum(len(piece) for _, piece in chunks) >= 5000


def test_overlap_must_be_smaller_than_size():
    with pytest.raises(ValueError):
        split_text("anything", size=100, overlap=100)


def test_extract_chunks_carries_one_based_pages_and_provenance(tmp_path):
    path = tmp_path / "handbook.pdf"
    path.write_bytes(make_pdf())
    chunks = extract_chunks(path, "doc_1", "handbook.pdf")
    assert [chunk.page for chunk in chunks] == list(range(1, len(HANDBOOK_PAGES) + 1))
    assert all(chunk.document_id == "doc_1" and chunk.file_name == "handbook.pdf" for chunk in chunks)
    assert len({chunk.chunk_id for chunk in chunks}) == len(chunks)
    assert "18 days" in chunks[1].text


def test_pdf_without_text_is_rejected(tmp_path):
    path = tmp_path / "blank.pdf"
    path.write_bytes(make_pdf([[""]]))
    with pytest.raises(NoExtractableTextError):
        extract_chunks(path, "doc_1", "blank.pdf")
