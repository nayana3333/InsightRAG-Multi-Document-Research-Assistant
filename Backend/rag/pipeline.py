"""The per-workspace RAG pipeline: ingestion, retrieval and grounded generation.

Conversational retrieval is a small LangGraph workflow::

    condense_question -> retrieve -> build_prompt

The graph is stateless (no checkpointer): the database is the single source of
truth for conversation history, and it is passed in on every call. Generation is
deliberately outside the graph so the same prepared prompt can be answered in
one shot or streamed token by token.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Iterator
from pathlib import Path
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from rag.chunking import extract_chunks
from rag.embeddings import Embeddings, get_embeddings
from rag.hybrid import HybridRetriever, Retrieved
from rag.llm import OpenRouterClient
from rag.vector_stores import VectorStore, open_store
from settings import get_settings

logger = logging.getLogger("insight_rag.pipeline")

TOP_K = 4
SNIPPET_CHARS = 280
EMBED_BATCH = 64

ANSWER_SYSTEM_PROMPT = (
    "You are InsightRAG, a careful research assistant. Answer using ONLY the numbered "
    "evidence below. Cite every factual claim with [Source N]. If the evidence does not "
    "contain the answer, say so plainly instead of guessing. Never invent a citation. "
    "Keep answers concise and well organised."
)

CONDENSE_SYSTEM_PROMPT = (
    "Rewrite the user's latest question as one standalone search query that makes sense "
    "without the earlier conversation (resolve pronouns and references). Reply with the "
    "query only, no quotes or explanation. If it is already standalone, repeat it unchanged."
)


class RagState(TypedDict, total=False):
    question: str
    history: list[dict]
    standalone_question: str
    context: list[Retrieved]
    messages: list[dict]


def sources_payload(context: list[Retrieved]) -> list[dict]:
    """The citation objects returned to the client and persisted with each answer."""
    return [
        {
            "id": index,
            "documentId": item.chunk.document_id,
            "fileName": item.chunk.file_name,
            "page": item.chunk.page,
            "relevance": item.relevance,
            "retrievalSignals": item.signals,
            "snippet": item.chunk.text[:SNIPPET_CHARS].strip(),
        }
        for index, item in enumerate(context, start=1)
    ]


def build_messages(context: list[Retrieved], history: list[dict], question: str) -> list[dict]:
    evidence = (
        "\n\n".join(
            f"[Source {index} | {item.chunk.file_name} | Page {item.chunk.page}]\n{item.chunk.text}"
            for index, item in enumerate(context, start=1)
        )
        or "No evidence was retrieved."
    )
    return [
        {"role": "system", "content": f"{ANSWER_SYSTEM_PROMPT}\n\nEvidence:\n{evidence}"},
        *history,
        {"role": "user", "content": question},
    ]


class RAGPipeline:
    def __init__(self, workspace_id: str, store: VectorStore, embeddings: Embeddings):
        self.workspace_id = workspace_id
        self.store = store
        self.embeddings = embeddings
        self.retriever = HybridRetriever(store, embeddings)
        self._graph = self._build_graph()

    @classmethod
    def open(cls, workspace_id: str) -> RAGPipeline:
        embeddings = get_embeddings()
        return cls(workspace_id, open_store(workspace_id, embeddings), embeddings)

    # ------------------------------------------------------------------ ingestion

    def add_document(self, document_id: str, path: str | Path, file_name: str) -> int:
        """Chunk, embed and index one PDF. Returns the number of chunks stored."""
        chunks = extract_chunks(path, document_id, file_name)
        vectors: list[list[float]] = []
        for start in range(0, len(chunks), EMBED_BATCH):
            batch = chunks[start : start + EMBED_BATCH]
            vectors.extend(self.embeddings.embed_documents([chunk.text for chunk in batch]))
        self.store.add(chunks, vectors)
        self.retriever.refresh()
        logger.info("Indexed document=%s chunks=%d workspace=%s", document_id, len(chunks), self.workspace_id)
        return len(chunks)

    def remove_document(self, document_id: str) -> None:
        self.store.delete_document(document_id)
        self.retriever.refresh()

    def sync(self, documents: list[dict]) -> None:
        """Makes the index match the database: indexes missing documents, drops stale ones.

        This heals every partial failure (crash mid-upload, wiped volume, changed
        embedding model) on the next request instead of needing manual repair.
        """
        wanted = {document["id"]: document for document in documents}
        present = self.store.document_ids()
        stale = present - wanted.keys()
        for document_id in stale:
            self.store.delete_document(document_id)
        if stale:
            self.retriever.refresh()
        for document_id in wanted.keys() - present:
            document = wanted[document_id]
            if not os.path.exists(document["filePath"]):
                logger.error("Source file missing for document=%s; skipping", document_id)
                continue
            self.add_document(document_id, document["filePath"], document["fileName"])

    def drop(self) -> None:
        self.store.drop()

    # ------------------------------------------------------------------ retrieval

    def retrieve(self, question: str, k: int = TOP_K) -> list[Retrieved]:
        return self.retriever.search(question, k)

    def _build_graph(self):
        def condense_question(state: RagState, config) -> dict:
            question = state["question"]
            history = state.get("history", [])
            settings = get_settings()
            if not settings.query_rewrite_enabled or not any(m["role"] == "user" for m in history):
                return {"standalone_question": question}
            transcript = "\n".join(f"{m['role']}: {m['content'][:500]}" for m in history[-6:])
            try:
                rewritten = config["configurable"]["llm"].complete(
                    [
                        {"role": "system", "content": CONDENSE_SYSTEM_PROMPT},
                        {
                            "role": "user",
                            "content": f"Conversation:\n{transcript}\n\nLatest question: {question}",
                        },
                    ],
                    max_tokens=120,
                )
                rewritten = rewritten.strip().strip('"').splitlines()[0].strip()
                return {"standalone_question": rewritten or question}
            except Exception as error:  # a failed rewrite must never block an answer
                logger.warning("Query rewrite failed; using the original question: %s", error)
                return {"standalone_question": question}

        def retrieve(state: RagState) -> dict:
            return {"context": self.retrieve(state["standalone_question"])}

        def build_prompt(state: RagState) -> dict:
            return {"messages": build_messages(state["context"], state.get("history", []), state["question"])}

        graph = StateGraph(RagState)
        graph.add_node("condense_question", condense_question)
        graph.add_node("retrieve", retrieve)
        graph.add_node("build_prompt", build_prompt)
        graph.add_edge(START, "condense_question")
        graph.add_edge("condense_question", "retrieve")
        graph.add_edge("retrieve", "build_prompt")
        graph.add_edge("build_prompt", END)
        return graph.compile()

    def prepare(self, question: str, history: list[dict], llm: OpenRouterClient) -> RagState:
        """Runs the retrieval workflow. Returns the state holding context and prompt."""
        trimmed = history[-get_settings().max_history_messages :]
        return self._graph.invoke({"question": question, "history": trimmed}, config={"configurable": {"llm": llm}})

    # ------------------------------------------------------------------ generation

    def answer(self, question: str, history: list[dict], llm: OpenRouterClient) -> dict:
        state = self.prepare(question, history, llm)
        return {
            "answer": llm.complete(state["messages"]),
            "sources": sources_payload(state["context"]),
            "standaloneQuestion": state["standalone_question"],
        }

    def stream(self, question: str, history: list[dict], llm: OpenRouterClient) -> Iterator[dict]:
        state = self.prepare(question, history, llm)
        yield {"type": "sources", "sources": sources_payload(state["context"])}
        for token in llm.stream(state["messages"]):
            yield {"type": "token", "token": token}
