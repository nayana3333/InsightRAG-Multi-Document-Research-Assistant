"""Request and response models (they also drive the OpenAPI docs)."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field, field_validator

_EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not _EMAIL.fullmatch(normalized):
            raise ValueError("Enter a valid email address.")
        return normalized


class RegisterRequest(LoginRequest):
    name: str = Field(min_length=2, max_length=80)


class UserOut(BaseModel):
    id: str
    email: str
    name: str
    created_at: str


class AuthResponse(BaseModel):
    accessToken: str
    tokenType: str = "bearer"
    expiresAt: int
    user: UserOut


class QuestionRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)


class EvaluationCase(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    relevantPages: list[int] = Field(min_length=1, max_length=20)
    relevantFiles: list[str] = Field(default_factory=list, max_length=20)
    expectedAnswer: str | None = Field(default=None, max_length=2000)

    @field_validator("relevantPages")
    @classmethod
    def positive_pages(cls, pages: list[int]) -> list[int]:
        if any(page < 1 for page in pages):
            raise ValueError("Page numbers start at 1.")
        return sorted(set(pages))


class EvaluationRequest(BaseModel):
    cases: list[EvaluationCase] = Field(min_length=1, max_length=50)
    k: int = Field(default=4, ge=1, le=10)
    includeGeneration: bool = False


class DocumentOut(BaseModel):
    id: str
    fileName: str
    createdAt: str
    status: str
    byteSize: int
    pageCount: int


class WorkspaceOut(BaseModel):
    id: str
    fileName: str
    timestamp: str
    updatedAt: str
    lastMessage: str
    messageCount: int
    documentCount: int


class MessageOut(BaseModel):
    id: int
    type: str
    text: str
    sources: list[dict]
    createdAt: str


class UploadResult(BaseModel):
    message: str
    chatId: str
    documentId: str
    fileName: str
    byteSize: int
    pageCount: int
    status: str


class DocumentList(BaseModel):
    documents: list[DocumentOut]


class WorkspaceList(BaseModel):
    conversations: list[WorkspaceOut]


class MessageList(BaseModel):
    messages: list[MessageOut]


class AnswerOut(BaseModel):
    answer: str
    sources: list[dict]
    latencyMs: float
    model: str
