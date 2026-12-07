"""Registration, login and session validation."""

from __future__ import annotations

import sqlite3
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.concurrency import run_in_threadpool

import database
from auth import create_access_token, hash_password, verify_password
from dependencies import current_user, enforce_rate_limit
from schemas import AuthResponse, LoginRequest, RegisterRequest

router = APIRouter(prefix="/auth", tags=["auth"])


@lru_cache(maxsize=1)
def _decoy_hash() -> str:
    return hash_password("decoy-password-for-constant-time-login")


def _public_user(user: dict) -> dict:
    return {key: user[key] for key in ("id", "email", "name", "created_at")}


def _session(user: dict) -> dict:
    token, expires_at = create_access_token(user["id"], user["email"])
    return {"accessToken": token, "tokenType": "bearer", "expiresAt": expires_at, "user": _public_user(user)}


@router.post("/register", status_code=status.HTTP_201_CREATED, response_model=AuthResponse)
async def register(payload: RegisterRequest, request: Request):
    enforce_rate_limit(request, "register", payload.email, 5, 900)
    password_hash = await run_in_threadpool(hash_password, payload.password)  # CPU-bound by design
    try:
        user = await run_in_threadpool(database.create_user, payload.email, payload.name.strip(), password_hash)
    except sqlite3.IntegrityError as error:
        raise HTTPException(status_code=409, detail="An account with this email already exists.") from error
    return _session(user)


@router.post("/login", response_model=AuthResponse)
async def login(payload: LoginRequest, request: Request):
    enforce_rate_limit(request, "login", payload.email, 10, 900)
    record = await run_in_threadpool(database.get_user_by_email, payload.email)
    # Always verify against *some* hash so response time doesn't reveal which emails exist.
    valid = await run_in_threadpool(
        verify_password, payload.password, record["password_hash"] if record else _decoy_hash()
    )
    if not record or not valid:
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    return _session(record)


@router.get("/me")
def me(user: dict = Depends(current_user)):
    return {"user": _public_user(user)}
