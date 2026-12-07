import numpy as np

from rag.chunking import Chunk
from rag.embeddings import HashEmbeddings, get_embeddings
from rag.hybrid import HybridRetriever
from rag.lexical import BM25Index
from rag.vector_stores import LocalVectorStore


def chunk(index: int, text: str, document_id: str = "doc_a", page: int = 1) -> Chunk:
    return Chunk(f"c{index}", document_id, f"{document_id}.pdf", page, text)


CHUNKS = [
    chunk(1, "The annual home office stipend is 500 dollars for remote employees."),
    chunk(2, "Employees accrue 18 days of paid time off each year.", page=2),
    chunk(3, "Security incidents must be reported to the security team within 24 hours.", page=3),
    chunk(4, "The approved travel booking tool is called TripLedger.", page=4),
]


def build_store(tmp_path, chunks=CHUNKS):
    embeddings = HashEmbeddings()
    store = LocalVectorStore(tmp_path / "ws", embeddings)
    store.add(chunks, embeddings.embed_documents([c.text for c in chunks]))
    return store, embeddings


def test_hash_embeddings_are_normalised_and_deterministic():
    embeddings = HashEmbeddings()
    first, second = (
        embeddings.embed_query("remote work stipend"),
        embeddings.embed_query("remote work stipend"),
    )
    assert first == second
    assert abs(np.linalg.norm(first) - 1) < 1e-6


def test_embeddings_are_a_process_singleton():
    assert get_embeddings() is get_embeddings()


def test_bm25_ranks_exact_identifier_first():
    index = BM25Index(CHUNKS)
    assert index.search("TripLedger", 3)[0][0].chunk_id == "c4"
    assert index.search("nonexistentterm", 3) == []


def test_local_store_search_persistence_and_reload(tmp_path):
    store, embeddings = build_store(tmp_path)
    top, score = store.search(embeddings.embed_query("paid time off days"), 1)[0]
    assert top.chunk_id == "c2" and 0 < score <= 1
    reloaded = LocalVectorStore(tmp_path / "ws", embeddings)
    assert {c.chunk_id for c in reloaded.all_chunks()} == {"c1", "c2", "c3", "c4"}
    assert reloaded.search(embeddings.embed_query("paid time off days"), 1)[0][0].chunk_id == "c2"


def test_local_store_deletes_one_document_and_drops_empty_index(tmp_path):
    embeddings = HashEmbeddings()
    store = LocalVectorStore(tmp_path / "ws", embeddings)
    mixed = [chunk(1, "alpha beta", "doc_a"), chunk(2, "gamma delta", "doc_b")]
    store.add(mixed, embeddings.embed_documents([c.text for c in mixed]))
    store.delete_document("doc_a")
    assert store.document_ids() == {"doc_b"}
    store.delete_document("doc_b")
    assert store.document_ids() == set() and not (tmp_path / "ws").exists()


def test_local_store_discards_index_from_another_embedding_model(tmp_path):
    store, _ = build_store(tmp_path)
    assert store.document_ids()
    other = HashEmbeddings(dimensions=64)
    assert LocalVectorStore(tmp_path / "ws", other).all_chunks() == []


def test_hybrid_recovers_exact_term_that_dense_ranks_poorly(tmp_path):
    store, embeddings = build_store(tmp_path)
    results = HybridRetriever(store, embeddings).search("TripLedger", k=2)
    assert results[0].chunk.chunk_id == "c4"
    assert 0 <= results[0].relevance <= 1
    assert "lexical" in results[0].signals and "dense" in results[0].signals


def test_hybrid_relevance_means_the_same_for_lexical_only_hits(tmp_path):
    store, embeddings = build_store(tmp_path)
    for result in HybridRetriever(store, embeddings).search("stipend dollars", k=4):
        assert "dense" in result.signals  # backfilled even when only BM25 found it


def test_hybrid_refresh_sees_newly_added_chunks(tmp_path):
    store, embeddings = build_store(tmp_path)
    retriever = HybridRetriever(store, embeddings)
    assert retriever.search("zeppelin", k=1)[0].chunk.chunk_id != "c9"
    new = chunk(9, "The zeppelin hangar is on level nine.", "doc_b")
    store.add([new], embeddings.embed_documents([new.text]))
    retriever.refresh()
    assert retriever.search("zeppelin", k=1)[0].chunk.chunk_id == "c9"


def test_empty_workspace_returns_nothing(tmp_path):
    embeddings = HashEmbeddings()
    assert HybridRetriever(LocalVectorStore(tmp_path / "empty", embeddings), embeddings).search("anything") == []
