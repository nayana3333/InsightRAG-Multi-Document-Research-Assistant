"""Exercises the Qdrant adapter against an in-memory fake of the REST endpoints it uses."""

import json

import httpx
import pytest

from rag.chunking import Chunk
from rag.embeddings import HashEmbeddings
from rag.vector_stores import QdrantVectorStore, delete_vector_index, open_store


class FakeQdrant:
    def __init__(self):
        self.collections: dict[str, dict] = {}

    def handler(self, request: httpx.Request) -> httpx.Response:
        parts = request.url.path.strip("/").split("/")
        body = json.loads(request.content) if request.content else {}
        name = parts[1] if len(parts) > 1 else None
        tail = "/".join(parts[2:])
        if request.method == "GET" and not tail:
            if name not in self.collections:
                return httpx.Response(404)
            return httpx.Response(200, json={"result": {"config": self.collections[name]["config"]}})
        if request.method == "PUT" and not tail:
            self.collections[name] = {
                "config": {
                    "params": {"vectors": {"size": body["vectors"]["size"]}},
                    "metadata": body["metadata"],
                },
                "points": {},
            }
        elif request.method == "DELETE" and not tail:
            self.collections.pop(name, None)
        elif tail == "index":
            pass
        elif tail == "points" and request.method == "PUT":
            for point in body["points"]:
                self.collections[name]["points"][point["id"]] = point
        elif tail == "points/delete":
            wanted = body["filter"]["must"][0]["match"]["value"]
            points = self.collections[name]["points"]
            for key in [k for k, p in points.items() if p["payload"]["document_id"] == wanted]:
                del points[key]
        elif tail == "points/query":
            query = body["query"]
            scored = sorted(
                (
                    (sum(a * b for a, b in zip(query, p["vector"])), p)
                    for p in self.collections[name]["points"].values()
                ),
                key=lambda item: -item[0],
            )[: body["limit"]]
            return httpx.Response(
                200,
                json={"result": {"points": [{"id": p["id"], "score": s, "payload": p["payload"]} for s, p in scored]}},
            )
        elif tail == "points" and request.method == "POST":
            found = [self.collections[name]["points"][i] for i in body["ids"] if i in self.collections[name]["points"]]
            return httpx.Response(200, json={"result": [{"id": p["id"], "vector": p["vector"]} for p in found]})
        elif tail == "points/scroll":
            points = [{"id": p["id"], "payload": p["payload"]} for p in self.collections[name]["points"].values()]
            return httpx.Response(200, json={"result": {"points": points, "next_page_offset": None}})
        else:
            return httpx.Response(500, json={"error": f"unhandled {request.method} {request.url.path}"})
        return httpx.Response(200, json={"result": True})


REAL_CLIENT = httpx.Client


@pytest.fixture
def qdrant(monkeypatch):
    fake = FakeQdrant()
    monkeypatch.setenv("VECTOR_BACKEND", "qdrant")
    monkeypatch.setattr(
        "rag.vector_stores.httpx.Client",
        lambda **kwargs: REAL_CLIENT(transport=httpx.MockTransport(fake.handler), **kwargs),
    )
    return fake


def chunk(i, text, document_id="doc_a"):
    return Chunk(f"c{i}", document_id, "f.pdf", 1, text)


def test_adapter_round_trip(qdrant):
    embeddings = HashEmbeddings()
    store = open_store("chat_1", embeddings)
    assert isinstance(store, QdrantVectorStore)
    chunks = [chunk(1, "paid time off policy"), chunk(2, "travel booking tool", "doc_b")]
    store.add(chunks, embeddings.embed_documents([c.text for c in chunks]))

    assert store.document_ids() == {"doc_a", "doc_b"}
    assert store.search(embeddings.embed_query("travel booking"), 1)[0][0].chunk_id == "c2"
    assert set(store.similarities(embeddings.embed_query("travel"), ["c1", "c2"])) == {"c1", "c2"}
    assert {c.chunk_id for c in store.all_chunks()} == {"c1", "c2"}

    store.delete_document("doc_a")
    assert store.document_ids() == {"doc_b"}


def test_collection_is_recreated_for_a_different_embedding_model(qdrant):
    first = open_store("chat_1", HashEmbeddings(dimensions=32))
    first.add([chunk(1, "hello")], [HashEmbeddings(dimensions=32).embed_query("hello")])
    second = open_store("chat_1", HashEmbeddings(dimensions=64))
    assert second.document_ids() == set()


def test_delete_vector_index_drops_the_collection(qdrant, monkeypatch):
    open_store("chat_1", HashEmbeddings())
    assert "chat_1" in qdrant.collections

    def routed(url, **kwargs):
        with REAL_CLIENT(transport=httpx.MockTransport(qdrant.handler)) as client:
            return client.delete(url, headers=kwargs.get("headers"))

    monkeypatch.setattr("rag.vector_stores.httpx.delete", routed)
    delete_vector_index("chat_1")
    assert "chat_1" not in qdrant.collections
