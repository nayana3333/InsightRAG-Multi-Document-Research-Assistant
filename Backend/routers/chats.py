"""Workspaces, documents, conversations and retrieval evaluation."""

from __future__ import annotations

import json
import logging
import time

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

import database
import observability
from dependencies import current_user, enforce_rate_limit, ensure_provider_ready, llm_client, llm_gateway
from rag.evaluation import evaluate_generation, evaluate_retrieval
from rag.llm import LLMError, OpenRouterClient
from schemas import (
    AnswerOut,
    DocumentList,
    EvaluationRequest,
    MessageList,
    QuestionRequest,
    UploadResult,
    WorkspaceList,
)
from services.pdf import validate_pdf
from services.workspaces import workspaces

logger = logging.getLogger("insight_rag.api")

router = APIRouter(prefix="/chats", tags=["workspaces"])
evaluations_router = APIRouter(prefix="/evaluations", tags=["evaluation"])


def _require_workspace(user: dict, chat_id: str) -> None:
    if not database.get_conversation(user["id"], chat_id):
        raise HTTPException(status_code=404, detail="Workspace not found.")


def _history(user: dict, chat_id: str) -> list[dict]:
    return [
        {"role": "user" if message["type"] == "human" else "assistant", "content": message["text"]}
        for message in database.get_messages(user["id"], chat_id)
    ]


def _record_answer(user: dict, chat_id: str, question: str, answer: str, sources: list[dict], started: float) -> float:
    database.append_messages(user["id"], chat_id, [("human", question, None), ("ai", answer, sources)])
    elapsed = time.perf_counter() - started
    if sources:
        observability.RETRIEVAL_TOP_RELEVANCE.observe(sources[0].get("relevance", 0))
    return elapsed


# ------------------------------------------------------------------- workspaces


@router.post("", status_code=status.HTTP_201_CREATED, response_model=UploadResult)
async def create_workspace(request: Request, file: UploadFile = File(...), user: dict = Depends(current_user)):
    """Creates a workspace from its first PDF."""
    enforce_rate_limit(request, "upload", user["id"], 20, 3600)
    upload = await validate_pdf(file)
    return await workspaces.create(user["id"], upload)


@router.get("", response_model=WorkspaceList)
def list_workspaces(user: dict = Depends(current_user)):
    return {"conversations": database.list_conversations(user["id"])}


@router.delete("/{chat_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workspace(chat_id: str, user: dict = Depends(current_user)):
    await workspaces.delete(user["id"], chat_id)


# --------------------------------------------------------------------- documents


@router.get("/{chat_id}/documents", response_model=DocumentList)
def list_documents(chat_id: str, user: dict = Depends(current_user)):
    _require_workspace(user, chat_id)
    return {"documents": database.list_documents(user["id"], chat_id)}


@router.post("/{chat_id}/documents", status_code=status.HTTP_201_CREATED, response_model=UploadResult)
async def add_document(
    chat_id: str, request: Request, file: UploadFile = File(...), user: dict = Depends(current_user)
):
    enforce_rate_limit(request, "upload", user["id"], 20, 3600)
    _require_workspace(user, chat_id)
    upload = await validate_pdf(file)
    return await workspaces.add_document(user["id"], chat_id, upload)


@router.delete("/{chat_id}/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_document(chat_id: str, document_id: str, user: dict = Depends(current_user)):
    _require_workspace(user, chat_id)
    await workspaces.remove_document(user["id"], chat_id, document_id)


# ---------------------------------------------------------------------- messages


@router.get("/{chat_id}/messages", response_model=MessageList)
def list_messages(chat_id: str, user: dict = Depends(current_user)):
    _require_workspace(user, chat_id)
    return {"messages": database.get_messages(user["id"], chat_id)}


@router.post("/{chat_id}/messages", response_model=AnswerOut)
async def ask(
    chat_id: str,
    payload: QuestionRequest,
    request: Request,
    user: dict = Depends(current_user),
    llm: OpenRouterClient = Depends(llm_client),
):
    """Answers a question in one response. The UI uses the streaming variant below."""
    enforce_rate_limit(request, "message", user["id"], 60, 3600)
    _require_workspace(user, chat_id)
    question = payload.question.strip()
    started = time.perf_counter()
    pipeline = await workspaces.pipeline_for(user["id"], chat_id)
    try:
        result = await run_in_threadpool(pipeline.answer, question, _history(user, chat_id), llm)
    except LLMError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    elapsed = _record_answer(user, chat_id, question, result["answer"], result["sources"], started)
    observability.RAG_ANSWER_LATENCY.labels(endpoint="messages").observe(elapsed)
    return {
        "answer": result["answer"],
        "sources": result["sources"],
        "latencyMs": round(elapsed * 1000, 2),
        "model": llm.model,
    }


@router.post("/{chat_id}/messages/stream")
async def ask_stream(
    chat_id: str,
    payload: QuestionRequest,
    request: Request,
    user: dict = Depends(current_user),
    llm: OpenRouterClient = Depends(llm_client),
):
    """Server-Sent Events: ``sources`` first, then ``token`` events, then ``done`` (or ``error``)."""
    enforce_rate_limit(request, "message", user["id"], 60, 3600)
    _require_workspace(user, chat_id)
    question = payload.question.strip()
    history = _history(user, chat_id)
    pipeline = await workspaces.pipeline_for(user["id"], chat_id)

    def events():
        started = time.perf_counter()
        parts: list[str] = []
        sources: list[dict] = []
        try:
            for event in pipeline.stream(question, history, llm):
                if event["type"] == "sources":
                    sources = event["sources"]
                else:
                    parts.append(event["token"])
                yield f"data: {json.dumps(event)}\n\n"
            answer = "".join(parts).strip()
            if not answer:
                raise LLMError("The AI provider returned an empty answer.")
            elapsed = _record_answer(user, chat_id, question, answer, sources, started)
            observability.RAG_ANSWER_LATENCY.labels(endpoint="messages_stream").observe(elapsed)
            done = {"type": "done", "latencyMs": round(elapsed * 1000, 2), "model": llm.model}
            yield f"data: {json.dumps(done)}\n\n"
        except LLMError as error:
            logger.warning("Provider error during stream chat_id=%s: %s", chat_id, error)
            yield f"data: {json.dumps({'type': 'error', 'message': str(error)})}\n\n"
        except Exception:
            logger.exception("Streaming failed chat_id=%s", chat_id)
            yield f"data: {json.dumps({'type': 'error', 'message': 'Streaming failed. Please retry.'})}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ------------------------------------------------------------------- evaluation


@router.post("/{chat_id}/evaluations", status_code=status.HTTP_201_CREATED)
async def run_evaluation(
    chat_id: str,
    payload: EvaluationRequest,
    request: Request,
    user: dict = Depends(current_user),
    gateway: OpenRouterClient = Depends(llm_gateway),
):
    enforce_rate_limit(request, "evaluation", user["id"], 30, 3600)
    _require_workspace(user, chat_id)
    if payload.includeGeneration:
        await ensure_provider_ready()  # retrieval-only runs need no API key
    pipeline = await workspaces.pipeline_for(user["id"], chat_id)
    cases = [case.model_dump() for case in payload.cases]
    result = await run_in_threadpool(evaluate_retrieval, pipeline, cases, payload.k)
    generation = None
    if payload.includeGeneration:
        generation = await run_in_threadpool(evaluate_generation, pipeline, gateway, cases, payload.k)
    result = {**result, "generation": generation}
    evaluation_id = database.save_evaluation(user["id"], chat_id, result)
    return {"id": evaluation_id, "chatId": chat_id, **result}


@evaluations_router.get("")
def list_evaluations(user: dict = Depends(current_user)):
    return {"evaluations": database.list_evaluations(user["id"])}
