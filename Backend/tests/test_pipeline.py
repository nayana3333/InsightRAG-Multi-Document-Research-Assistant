import pytest

from rag.pipeline import RAGPipeline, build_messages, sources_payload
from tests.helpers import HANDBOOK_PAGES, TRAVEL_PAGES, FakeLLM, make_pdf


@pytest.fixture
def pipeline(tmp_path):
    handbook = tmp_path / "handbook.pdf"
    handbook.write_bytes(make_pdf())
    instance = RAGPipeline.open("chat_test")
    instance.add_document("doc_handbook", handbook, "handbook.pdf")
    return instance


def test_retrieval_cites_the_right_page(pipeline):
    top = pipeline.retrieve("How many days of paid time off?")[0]
    assert top.chunk.page == 2 and top.chunk.file_name == "handbook.pdf"


def test_answer_returns_text_and_inspectable_sources(pipeline):
    result = pipeline.answer("How many days of paid time off?", [], FakeLLM("18 days. [Source 1]"))
    assert result["answer"] == "18 days. [Source 1]"
    source = result["sources"][0]
    assert source["id"] == 1 and source["page"] == 2 and source["fileName"] == "handbook.pdf"
    assert "18 days" in source["snippet"] and 0 <= source["relevance"] <= 1
    assert set(source) >= {"documentId", "retrievalSignals"}


def test_prompt_carries_numbered_evidence_and_history(pipeline):
    llm = FakeLLM()
    history = [{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello"}]
    pipeline.answer("How many days of paid time off?", history, llm)
    final = llm.calls[-1]
    assert final[0]["role"] == "system" and "[Source 1 | handbook.pdf | Page" in final[0]["content"]
    assert [m["content"] for m in final[1:]] == ["Hi", "Hello", "How many days of paid time off?"]


def test_follow_up_is_rewritten_into_a_standalone_query(pipeline):
    llm = FakeLLM(rewrite="paid time off days per year")
    history = [{"role": "user", "content": "Tell me about leave"}, {"role": "assistant", "content": "Sure."}]
    result = pipeline.answer("and how many per year?", history, llm)
    assert result["standaloneQuestion"] == "paid time off days per year"
    assert "standalone search query" in llm.calls[0][0]["content"]  # rewrite ran before generation


def test_first_question_skips_the_rewrite_call(pipeline):
    llm = FakeLLM()
    pipeline.answer("How many days of paid time off?", [], llm)
    assert len(llm.calls) == 1


def test_failed_rewrite_falls_back_to_the_original_question(pipeline):
    llm = FakeLLM(fail_rewrite=True)
    history = [{"role": "user", "content": "earlier"}]
    result = pipeline.answer("password rotation", history, llm)
    assert result["standaloneQuestion"] == "password rotation"
    assert result["answer"]


def test_rewrite_can_be_disabled(pipeline, monkeypatch):
    monkeypatch.setenv("QUERY_REWRITE_ENABLED", "false")
    llm = FakeLLM()
    pipeline.answer("q", [{"role": "user", "content": "earlier"}], llm)
    assert len(llm.calls) == 1


def test_history_is_capped(pipeline, monkeypatch):
    monkeypatch.setenv("MAX_HISTORY_MESSAGES", "2")
    monkeypatch.setenv("QUERY_REWRITE_ENABLED", "false")
    llm = FakeLLM()
    history = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"m{i}"} for i in range(8)]
    pipeline.answer("latest", history, llm)
    assert [m["content"] for m in llm.calls[-1][1:]] == ["m6", "m7", "latest"]


def test_stream_emits_sources_first_then_tokens(pipeline):
    events = list(pipeline.stream("paid time off", [], FakeLLM("Eighteen days [Source 1]")))
    assert events[0]["type"] == "sources" and events[0]["sources"]
    assert "".join(e["token"] for e in events[1:]).strip() == "Eighteen days [Source 1]"


def test_conversations_do_not_leak_into_each_other(pipeline):
    """Regression: a checkpointer used to accumulate duplicated history across calls."""
    llm = FakeLLM()
    for _ in range(3):
        pipeline.answer("paid time off", [], llm)
    assert all(len(call) == 2 for call in llm.calls)


def test_sync_indexes_missing_and_removes_stale_documents(pipeline, tmp_path):
    travel = tmp_path / "travel.pdf"
    travel.write_bytes(make_pdf(TRAVEL_PAGES))
    pipeline.sync([{"id": "doc_travel", "fileName": "travel.pdf", "filePath": str(travel)}])
    assert pipeline.store.document_ids() == {"doc_travel"}
    assert pipeline.retrieve("TripLedger")[0].chunk.document_id == "doc_travel"


def test_sync_skips_documents_whose_file_vanished(pipeline, tmp_path):
    pipeline.sync([{"id": "doc_ghost", "fileName": "ghost.pdf", "filePath": str(tmp_path / "ghost.pdf")}])
    assert pipeline.store.document_ids() == set()


def test_remove_document_stops_it_being_retrieved(pipeline):
    pipeline.remove_document("doc_handbook")
    assert pipeline.retrieve("paid time off") == []


def test_build_messages_without_evidence_says_so():
    messages = build_messages([], [], "anything")
    assert "No evidence was retrieved." in messages[0]["content"]
    assert sources_payload([]) == []
    assert len(HANDBOOK_PAGES) == 3
