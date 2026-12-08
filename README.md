<div align="center">

# InsightRAG

### Ask questions across your PDFs — and trace every answer back to the page

[![CI](https://github.com/nayana3333/InsightRAG-Multi-Document-Research-Assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/nayana3333/InsightRAG-Multi-Document-Research-Assistant/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React 19](https://img.shields.io/badge/React-19-20232A?logo=react&logoColor=61DAFB)
![Docker](https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white)
![Render](https://img.shields.io/badge/Deploy-Render-46E3B7?logo=render&logoColor=white)
![115 tests](https://img.shields.io/badge/tests-115-2E7D32)

[Features](#features) · [Architecture](#architecture) · [Quality evaluation](#quality-evaluation) · [Run it](#run-it-locally) · [Deploy](#deploy-to-render) · [API](#api) · [What is built](#what-is-built-and-where-it-stops)

</div>

InsightRAG is a multi-user Retrieval-Augmented Generation app. Upload several PDFs into a workspace, ask questions in plain language, and get streamed answers whose `[Source N]` citations open the exact passage, file and page they came from. A built-in quality lab measures how well retrieval actually performs.

## The problem

Research PDFs, policies and reports pile up, and the answer to one question is spread over several files. A plain chatbot answers fluently, but you cannot tell which page it came from or whether it made the detail up.

InsightRAG only answers from the passages it retrieved, names them as `[Source N]`, and links each citation to the file, page and text. It says so when the documents do not contain the answer. **Who it is for:** students, analysts and teams who need answers they can check against the source.

<p align="center">
  <img src="docs/images/workspace.png" width="100%" alt="Workspace with a streamed, cited answer and the sources panel" />
</p>

## Features

| Area | What it does |
|---|---|
| **Hybrid retrieval** | Dense vectors (FastEmbed `bge-small`) and BM25 keyword search, fused with weighted Reciprocal Rank Fusion; optional cross-encoder reranking |
| **Grounded answers** | The model sees only retrieved evidence, must cite `[Source N]`, and says so when the documents don't contain the answer |
| **Clickable citations** | Each `[Source N]` is a chip that opens the evidence card: file, page, snippet, relevance and which retrievers found it |
| **Follow-up aware** | Follow-ups ("and what about its cost?") are rewritten into standalone queries using the chat history before retrieval |
| **Streaming** | Evidence arrives first, then tokens over Server-Sent Events, with a Stop button |
| **Multi-document workspaces** | Add/remove PDFs at any time; only the changed document is re-indexed. Drag-and-drop anywhere |
| **Quality lab** | Hit rate@k, MRR and top relevance for questions you define, plus an optional LLM-judged faithfulness / answer-relevancy score |
| **Accounts** | Register / sign in with signed JWTs and PBKDF2 password hashes; every workspace, document and message is scoped to its owner |
| **Operations** | Health/readiness probes, Prometheus metrics, JSON logs with request IDs, rate limits, security headers |
| **Works without a key** | Uploading and retrieval checks run without an LLM key; only answer generation is paused, with a clear in-app notice |

<p align="center">
  <img src="docs/images/workspace-upload.png" width="49%" alt="Empty state with drag-and-drop upload" />
  <img src="docs/images/landing.png" width="49%" alt="Landing page" />
</p>

## Architecture

One FastAPI process serves both the JSON API (under `/api`) and the built React app, so it deploys as a single container.

```mermaid
flowchart LR
    Browser["React SPA<br/>(served by FastAPI)"] -->|"REST + SSE · Bearer JWT"| API

    subgraph API["FastAPI · routers → services → rag"]
        direction TB
        Auth["Auth<br/>JWT · PBKDF2"]
        Ingest["PDF validation<br/>chunking"]
        Pipeline["RAG pipeline<br/>(LangGraph)"]
        Eval["Evaluation"]
    end

    API --> DB[("SQLite · WAL<br/>users, chats, messages")]
    Ingest --> Vectors{{"Vector store"}}
    Vectors --> Local[("Local numpy index")]
    Vectors --> Qdrant[("Qdrant")]
    Pipeline --> Vectors
    Pipeline -->|"retrieved context only"| LLM["OpenRouter"]
```

### How a question is answered

```mermaid
flowchart LR
    Q["Question + history"] --> R["Rewrite into a<br/>standalone query"]
    R --> D["Dense search"]
    R --> B["BM25 search"]
    D --> F["Weighted RRF fusion"]
    B --> F
    F --> X["Cross-encoder rerank<br/>(optional)"]
    X --> P["Grounded prompt<br/>top-k chunks"]
    P --> G["LLM stream"]
    G --> C["Answer + [Source N]<br/>saved with citations"]
```

1. **Ingest** – each PDF is validated (signature, size, page count, encryption, duplicate hash), split into 1000-character chunks with 200 overlap on sentence/paragraph boundaries, embedded, and added to the workspace index. Re-indexing is **incremental**: adding or removing a document touches only that document's vectors.
2. **Retrieve** – dense cosine search and a BM25 inverted index each return candidates; RRF (`k = 60`, lexical weight 1.15 to favour exact identifiers) merges them; an optional cross-encoder reranks the best 12.
3. **Generate** – a LangGraph workflow (`condense_question → retrieve → build_prompt`) prepares the prompt; the answer is streamed over SSE. The question, answer and citations are saved together in one transaction, only after a successful answer.

## Quality evaluation

The **Retrieval quality lab** (sidebar → *Open evaluation lab*) takes any number of test questions with the page(s) that should answer them and reports **hit rate@k**, **MRR** and top relevance, with per-question detail. Ticking *score answers* adds an LLM judge for faithfulness and answer relevancy (spends API credits).

A reproducible benchmark ships with the repo:

```bash
cd Backend
python scripts/run_eval.py                    # retrieval only, no API key needed
python scripts/run_eval.py --with-generation  # adds the LLM judge
```

The gold set in `Backend/eval_data/` also runs as a test, so a retrieval-quality regression fails CI.

| Gold set (`Backend/eval_data/`) | Result |
|---|---|
| 7 questions over the shipped sample corpus, top-4 | **hit rate 100%**, **MRR 1.00** with the offline embedding fallback that CI uses |
| CI gate | the test fails below 85% hit rate or 0.8 MRR |

This is a small, regression-sized set that checks the pipeline end to end; for your own documents, build your own questions in the quality lab.

## Run it locally

**Prerequisites:** Python 3.12+, Node 22+, and an [OpenRouter](https://openrouter.ai) API key (optional — only answers need it).

```bash
git clone https://github.com/nayana3333/InsightRAG-Multi-Document-Research-Assistant.git
cd InsightRAG-Multi-Document-Research-Assistant

# Backend
cd Backend
python -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                     # then set AUTH_SECRET (32+ chars) and OPENROUTER_API_KEY
uvicorn main:app --reload                                # API on http://127.0.0.1:8000  (docs: /api/docs)

# Frontend (second terminal)
cd Frontend
npm ci
npm run dev                                              # http://127.0.0.1:5173, proxies /api to :8000
```

Generate a secret with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.

**One process instead of two:** `cd Frontend && npm run build && cp -r dist ../Backend/static`, then run only `uvicorn main:app` and open `http://127.0.0.1:8000`.

### Docker

```bash
cp Backend/.env.example Backend/.env     # set AUTH_SECRET and OPENROUTER_API_KEY
docker compose up --build                # app + Qdrant → http://127.0.0.1:8000
```

or just the app, with local vector storage:

```bash
docker build -t insightrag .
docker run -p 8000:8000 -v insightrag-data:/var/data \
  -e AUTH_SECRET=<32+ random chars> -e OPENROUTER_API_KEY=<key> insightrag
```

## Deploy to Render

The repo includes a [Blueprint](render.yaml): one Docker web service (free plan by default).

1. Push the repo to GitHub.
2. In Render: **New → Blueprint**, pick the repository.
3. Enter `OPENROUTER_API_KEY` when prompted. `AUTH_SECRET` is generated for you.
4. Apply. The first build takes a few minutes (the embedding model is baked into the image). When the deploy is live, verify it:

```bash
python Backend/scripts/smoke_test.py --base-url https://<your-service>.onrender.com
```

Notes:

- **Free plan = demo storage.** The blueprint uses Render's free plan, whose filesystem is ephemeral: accounts, PDFs and chats reset when the service spins down (after 15 idle minutes) or redeploys, and the first request after a spin-down takes about a minute. To keep data, switch to a paid plan and add the persistent disk shown (commented) at the bottom of `render.yaml`; `DATA_DIR=/var/data` then lives on the disk.
- **Memory and CPU:** a 512 MB instance runs with the reranker off and tighter upload limits (`RERANKER_ENABLED=false`, `MAX_PDF_PAGES=60`, `MAX_FILE_SIZE_MB=8`). On a 2 GB plan raise them and set `RERANKER_ENABLED=true`.
- The container drops root privileges after fixing data-directory ownership, and honours Render's `$PORT` and proxy headers.

## Configuration

Everything is read from environment variables (see [`Backend/.env.example`](Backend/.env.example)).

| Variable | Default | Purpose |
|---|---|---|
| `AUTH_SECRET` | – (**required**) | Signs sessions; the app refuses to start if it is missing or under 32 characters |
| `OPENROUTER_API_KEY` | – | Needed for answers only |
| `OPENROUTER_MODEL` | `openrouter/free` | Chat model |
| `DATA_DIR` | `Backend/` | Where the database, uploads and indexes live |
| `VECTOR_BACKEND` | `local` | `local` (numpy) or `qdrant` (+ `QDRANT_URL`, `QDRANT_API_KEY`) |
| `EMBEDDING_BACKEND` | `semantic` | `semantic` (FastEmbed) or `hash` (offline fallback used by tests) |
| `RERANKER_ENABLED` | `true` | Cross-encoder reranking (needs ~150 MB extra RAM) |
| `QUERY_REWRITE_ENABLED` | `true` | Rewrite follow-ups into standalone queries |
| `MAX_FILE_SIZE_MB` / `MAX_PDF_PAGES` / `MAX_WORKSPACE_DOCUMENTS` | `15` / `300` / `20` | Upload limits |
| `RATE_LIMIT_ENABLED` | `true` | Sliding-window limits on auth, upload and generation |
| `CORS_ORIGINS` | Vite dev origins | Only needed if the UI is hosted on a different origin |

## API

All routes except `/health*` live under `/api` and need `Authorization: Bearer <token>` (except register/login/configuration). Interactive docs: `/api/docs`.

| Method & path | Purpose |
|---|---|
| `POST /auth/register` · `POST /auth/login` · `GET /auth/me` | Accounts and sessions |
| `GET /configuration` | Is the LLM provider usable? |
| `GET /chats` · `POST /chats` · `DELETE /chats/{id}` | Workspaces (creating one uploads its first PDF) |
| `GET/POST /chats/{id}/documents` · `DELETE …/{doc_id}` | List, add and remove PDFs |
| `GET /chats/{id}/messages` | Conversation history with citations |
| `POST /chats/{id}/messages` · `POST …/messages/stream` | Ask a question (JSON or SSE) |
| `POST /chats/{id}/evaluations` · `GET /evaluations` | Run and list quality evaluations |
| `GET /health` · `/health/live` · `/health/ready` · `/metrics` | Probes and Prometheus metrics (no prefix) |

The stream emits `sources`, then `token` events, then `done` (or `error`).

## Testing

```bash
cd Backend  && pytest -q && ruff check . && ruff format --check .
cd Frontend && npm run lint && npm run build && npm run test:e2e
```

- **115 backend tests** cover auth, tenant isolation, chunking, hybrid retrieval, rank fusion, the Qdrant store (against a mocked HTTP transport), the LLM client's failure modes, the pipeline, evaluation, the database, the API end to end, and SPA serving.
- A **fake OpenRouter server** (`python -m tests.fake_openrouter`) lets the whole app run and be demoed offline.
- **Playwright** tests drive the real UI (sign-up, multi-file upload, streaming, citation chips, evaluation lab, mobile layout) against a mocked API.
- CI runs lint, tests, the production build and a container smoke test on every push.

## Project layout

```text
Backend/
  main.py             app factory, middleware, SPA serving
  settings.py         every environment variable, in one place
  routers/            HTTP layer: auth, chats, system (health, metrics, config)
  services/           PDF validation, workspace lifecycle and per-workspace locking
  rag/                chunking, embeddings, vector stores, BM25, hybrid retrieval,
                      LangGraph pipeline, LLM client, evaluation
  auth.py security.py cache.py observability.py database.py schemas.py
  scripts/            run_eval, smoke_test, download_models
  eval_data/          gold question set + sample corpus
  tests/
Frontend/
  src/pages/          Landing, Auth, Workspace
  src/components/     ChatWindow, MessageBubble, SideLeft, SideRight, EvaluationLab
  src/lib/            SSE reader, uploads, hooks, safe answer renderer
  e2e/                Playwright tests
Dockerfile            multi-stage: build the UI, then the API image
render.yaml           Render Blueprint
docker-compose.yml    app + Qdrant
```

## Design decisions

- **Hybrid over dense-only.** Dense vectors miss exact identifiers and rare terms; BM25 misses paraphrases. Fusing ranks (not raw scores) avoids calibrating two incomparable scales.
- **Incremental indexing.** Vectors are stored per document, so add/remove only touches that document, and a `sync()` step repairs the index if it drifts from the database. A content hash rejects duplicate uploads.
- **Stateless LangGraph.** Retrieval and prompt-building are a small graph; generation stays outside it so streaming and the blocking path share one code path.
- **SQLite + local vectors by default.** Zero infrastructure for a single instance; the vector store is an interface, and Qdrant is a config change away.
- **One deployable.** Serving the SPA from the API removes CORS and a second service, at the cost of coupling their release cycle — a fair trade at this size.
- **Answers are rendered, not injected.** Model output is turned into React nodes (never raw HTML), so a malicious document cannot inject markup.

## What is built, and where it stops

**Built** = implemented and covered by tests or CI. **Partial** = works with a stated gap.

| Claim | Status | Evidence | Limit |
|---|---|---|---|
| Hybrid retrieval (dense + BM25, weighted RRF, optional rerank) | built | `Backend/rag/hybrid.py`; tests for fusion and retrieval; gold-set regression test | The gold set is small (7 questions); the cross-encoder is off on the 512 MB free plan |
| Answers cite their sources and refuse when the documents do not say | built | `Backend/rag/pipeline.py`; Playwright citation-chip test | Quality depends on the chat model you configure; `openrouter/free` is rate-limited |
| Each user sees only their own workspaces | built | `Backend/tests/test_api.py` tenant-isolation tests | |
| Incremental indexing; duplicates rejected by content hash | built | `Backend/services/workspaces.py`; tests | |
| Streaming answers with Stop | built | `Backend/rag/llm.py`; end-to-end test | |
| Security basics: hashed passwords, JWT, rate limits, CSP and other headers | built | `Backend/auth.py`, `security.py`; tests | Single-instance rate limiter (in memory) |
| Runs as one container; CI builds the image and smoke-tests it | built | `Dockerfile`, `.github/workflows/ci.yml` | |
| Persistent data on Render | partial | `render.yaml` | The free plan wipes data on spin-down; a paid plan plus the disk block fixes it |
| Scanned (image-only) PDFs | not built | | Needs OCR |

## Built with

| What | Used for |
|---|---|
| FastAPI, Pydantic v2, Uvicorn | API, validation, SSE streaming |
| SQLite (WAL) | Users, workspaces, messages |
| FastEmbed (`BAAI/bge-small-en-v1.5`), an in-house BM25 inverted index, NumPy | Dense and keyword retrieval |
| Qdrant (optional) | Alternative vector store |
| LangGraph | Question rewrite, retrieval and prompt-building graph |
| OpenRouter | Chat model for answers (no fine-tuning, no GPU) |
| React 19, Vite 7, Tailwind CSS | Single-page app |
| Playwright, pytest, Ruff, ESLint | End-to-end, unit and lint checks |
| Docker, GitHub Actions, Render | Image, CI and hosting |

## Limitations and roadmap

- Scanned (image-only) PDFs need OCR, which isn't included.
- A single instance with SQLite; scaling out needs a shared database and distributed rate limiting.
- Next: OCR, DOCX/Markdown ingestion, per-user quotas, and conversation export.

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).
