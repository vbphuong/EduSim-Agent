#!/usr/bin/env python3
"""
EduSim-Agent FastAPI Backend (Phase 6).

Provides:
  - Auth: /api/auth/register, /api/auth/login, /api/auth/google, /api/auth/me, /api/auth/config
  - Scenarios: /api/scenarios
  - Simulation Studio: /api/sessions, /api/sessions/{id}, /api/sessions/{id}/message, /api/sessions/{id}/evaluate
  - Streaming chat: /api/sessions/{id}/message/stream (SSE)
  - Adaptive Drills: /api/drills, /api/drills/{id}
  - On-demand Diagram Images: /api/images/{image_id}
  - Public Stats & Benchmarks: /api/public/stats
  - Contact form submission: /api/contact
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from agents.graph import build_edusim_graph
from agents.mcp_client import open_edusim_mcp
from agents.session_store import create_session
from app.auth import (
    create_access_token,
    get_current_user_payload,
    hash_password,
    verify_google_id_token,
    verify_password,
)
from app.db import (
    create_local_user,
    get_engine,
    get_scenarios_list,
    get_session_detail,
    get_user_auth_by_identifier,
    get_user_by_id,
    get_user_drills,
    get_user_sessions,
    toggle_drill_status,
    update_user_level,
    upsert_google_user,
)
from mcp_server.db import fetch_document_image

load_dotenv()

REPO_ROOT = Path(__file__).resolve().parent.parent

app = FastAPI(
    title="EduSim-Agent API",
    description="Multi-Agent System Design Interview Simulator with Custom MCP Server & Hybrid RAG",
    version="1.0.0",
)

allowed_origins = [
    o.strip()
    for o in os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
    if o.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------
class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=60)
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    display_name: str | None = None
    target_level: Literal["Junior", "Mid", "Senior"] = "Mid"


class LoginRequest(BaseModel):
    identifier: str = Field(min_length=3, description="Email or username")
    password: str = Field(min_length=1)


class GoogleAuthRequest(BaseModel):
    credential: str = Field(min_length=10, description="Google Identity Services ID token")


class UpdateProfileRequest(BaseModel):
    target_level: Literal["Junior", "Mid", "Senior"]


class StartSessionRequest(BaseModel):
    scenario_id: str
    max_turns: int = Field(default=6, ge=2, le=15)


class MessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class DrillStatusRequest(BaseModel):
    status: Literal["pending", "mastered"]


class ContactRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=255)
    subject: str = Field(min_length=2, max_length=180)
    message: str = Field(min_length=10, max_length=3000)


# In-memory LangGraph cache keyed by session_id for low-latency turns
# (full history is always persisted in PostgreSQL `messages`, `evaluations`, `adaptive_drills`)
_SESSION_STATES: dict[str, dict[str, Any]] = {}


# ---------------------------------------------------------------------------
# Public Endpoints
# ---------------------------------------------------------------------------
@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "service": "edusim-agent-api"}


@app.get("/api/auth/config")
def auth_config() -> dict[str, Any]:
    """Expose public Google Client ID so the Next.js frontend can render Sign in with Google."""
    return {
        "google_client_id": os.getenv("GOOGLE_CLIENT_ID") or None,
        "google_enabled": bool(os.getenv("GOOGLE_CLIENT_ID")),
    }


@app.get("/api/public/stats")
def public_stats() -> dict[str, Any]:
    """Return real corpus and Phase 5 benchmark metrics for the landing & about pages."""
    rag_report_path = REPO_ROOT / "evaluation" / "reports" / "rag_eval_report.json"
    eval_report_path = REPO_ROOT / "evaluation" / "reports" / "evaluator_benchmark_report.json"
    rag_report = json.loads(rag_report_path.read_text(encoding="utf-8")) if rag_report_path.exists() else None
    eval_report = json.loads(eval_report_path.read_text(encoding="utf-8")) if eval_report_path.exists() else None
    return {
        "corpus": {
            "documents": 108,
            "chunks": 2191,
            "diagrams": 344,
            "seed_scenarios": 18,
            "synthetic_samples": 1022,
            "golden_eval_samples": 60,
        },
        "rag_benchmark": (
            {
                "modes": rag_report.get("modes"),
                "ragas_llm_judge": rag_report.get("ragas_llm_judge"),
            }
            if rag_report
            else None
        ),
        "evaluator_benchmark": eval_report.get("benchmarks") if eval_report else None,
        "qlora_val_summary": {
            "base_mae": 0.977,
            "finetuned_mae": 0.133,
            "base_json_valid": 0.867,
            "finetuned_json_valid": 0.92,
            "gpu": "NVIDIA GeForce RTX 5070 Ti",
        },
    }


@app.post("/api/contact")
def submit_contact(payload: ContactRequest) -> dict[str, Any]:
    out_dir = REPO_ROOT / "data" / "contact_messages"
    out_dir.mkdir(parents=True, exist_ok=True)
    record = {
        **payload.model_dump(),
        "received_at": datetime.now(timezone.utc).isoformat(),
    }
    log_path = out_dir / "messages.jsonl"
    with log_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return {"status": "received", "message": "Thank you! Your message has been recorded."}


# ---------------------------------------------------------------------------
# Authentication Endpoints
# ---------------------------------------------------------------------------
@app.post("/api/auth/register")
def register(payload: RegisterRequest) -> dict[str, Any]:
    if "@" not in payload.email:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    pw_hash = hash_password(payload.password)
    try:
        user = create_local_user(
            username=payload.username,
            email=payload.email,
            password_hash=pw_hash,
            display_name=payload.display_name,
            target_level=payload.target_level,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    token = create_access_token(user["id"], user["username"], user.get("email"))
    return {"access_token": token, "token_type": "bearer", "user": user}


@app.post("/api/auth/login")
def login(payload: LoginRequest) -> dict[str, Any]:
    found = get_user_auth_by_identifier(payload.identifier)
    if not found:
        raise HTTPException(status_code=401, detail="Invalid email/username or password.")
    user, pw_hash = found
    if not pw_hash or not verify_password(payload.password, pw_hash):
        if user.get("auth_provider") == "google":
            raise HTTPException(status_code=401, detail="This account uses Google Sign-In.")
        raise HTTPException(status_code=401, detail="Invalid email/username or password.")
    token = create_access_token(user["id"], user["username"], user.get("email"))
    return {"access_token": token, "token_type": "bearer", "user": user}


@app.post("/api/auth/google")
def login_google(payload: GoogleAuthRequest) -> dict[str, Any]:
    idinfo = verify_google_id_token(payload.credential)
    user = upsert_google_user(
        google_sub=str(idinfo["sub"]),
        email=str(idinfo["email"]),
        display_name=idinfo.get("name"),
        avatar_url=idinfo.get("picture"),
    )
    token = create_access_token(user["id"], user["username"], user.get("email"))
    return {"access_token": token, "token_type": "bearer", "user": user}


@app.get("/api/auth/me")
def get_me(claims: dict[str, Any] = Depends(get_current_user_payload)) -> dict[str, Any]:
    user = get_user_by_id(claims["sub"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    return user


@app.patch("/api/auth/me")
def update_me(
    payload: UpdateProfileRequest,
    claims: dict[str, Any] = Depends(get_current_user_payload),
) -> dict[str, Any]:
    user = update_user_level(claims["sub"], payload.target_level)
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    return user


# ---------------------------------------------------------------------------
# Authenticated Studio Endpoints
# ---------------------------------------------------------------------------
@app.get("/api/scenarios")
def list_scenarios(
    topic: str | None = None,
    difficulty: str | None = None,
    _claims: dict[str, Any] = Depends(get_current_user_payload),
) -> dict[str, Any]:
    items = get_scenarios_list(topic=topic, difficulty=difficulty)
    return {"count": len(items), "scenarios": items}


@app.post("/api/sessions")
async def start_session(
    payload: StartSessionRequest,
    claims: dict[str, Any] = Depends(get_current_user_payload),
) -> dict[str, Any]:
    user = get_user_by_id(claims["sub"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    try:
        session_id = create_session(user["id"], payload.scenario_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    async with open_edusim_mcp() as mcp:
        graph = build_edusim_graph(mcp)
        state = await graph.ainvoke(
            {
                "user_id": user["id"],
                "username": user["username"],
                "target_level": user["target_level"],
                "session_id": session_id,
                "scenario_id": payload.scenario_id,
                "max_turns": payload.max_turns,
                "stage": "content",
            },
            config={"configurable": {"thread_id": session_id}},
        )

    _SESSION_STATES[session_id] = state
    return {
        "session_id": session_id,
        "scenario": state.get("scenario"),
        "messages": state.get("messages", []),
        "retrieved_context": state.get("retrieved_context", []),
        "mcp_tool_calls": state.get("mcp_tool_calls", []),
        "turn_count": state.get("turn_count", 0),
        "max_turns": state.get("max_turns", payload.max_turns),
        "end_session": state.get("end_session", False),
    }


@app.get("/api/sessions")
def list_history(claims: dict[str, Any] = Depends(get_current_user_payload)) -> dict[str, Any]:
    sessions = get_user_sessions(claims["sub"])
    return {"count": len(sessions), "sessions": sessions}


@app.get("/api/sessions/{session_id}")
def get_session(
    session_id: str,
    claims: dict[str, Any] = Depends(get_current_user_payload),
) -> dict[str, Any]:
    detail = get_session_detail(session_id, claims["sub"])
    if not detail:
        raise HTTPException(status_code=404, detail="Session not found.")
    cached = _SESSION_STATES.get(session_id)
    if cached:
        detail["mcp_tool_calls"] = cached.get("mcp_tool_calls", [])
        detail["retrieved_context"] = cached.get("retrieved_context", [])
        detail["adaptive_drills"] = cached.get("adaptive_drills", [])
    return detail


def _hydrate_state_from_db(session_id: str, user_id: str) -> dict[str, Any]:
    if session_id in _SESSION_STATES:
        state = _SESSION_STATES[session_id]
        if state.get("user_id") != user_id:
            raise HTTPException(status_code=403, detail="Forbidden.")
        return state
    detail = get_session_detail(session_id, user_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Session not found.")
    user = get_user_by_id(user_id)
    return {
        "user_id": user_id,
        "username": user["username"] if user else "learner",
        "target_level": user["target_level"] if user else "Mid",
        "session_id": session_id,
        "scenario_id": detail["scenario"]["scenario_id"],
        "scenario": detail["scenario"],
        "messages": [{"role": m["role"], "content": m["content"]} for m in detail["messages"]],
        "turn_count": sum(1 for m in detail["messages"] if m["role"] == "user"),
        "max_turns": 6,
        "stage": "content",
        "mcp_tool_calls": [],
    }


@app.post("/api/sessions/{session_id}/message")
async def send_message(
    session_id: str,
    payload: MessageRequest,
    claims: dict[str, Any] = Depends(get_current_user_payload),
) -> dict[str, Any]:
    prev_state = _hydrate_state_from_db(session_id, claims["sub"])
    next_input = {
        **prev_state,
        "latest_user_input": payload.message,
        "stage": "simulate" if prev_state.get("roleplay_system_prompt") else "content",
    }

    async with open_edusim_mcp() as mcp:
        graph = build_edusim_graph(mcp)
        state = await graph.ainvoke(
            next_input,
            config={"configurable": {"thread_id": session_id}},
        )

    _SESSION_STATES[session_id] = state
    return {
        "session_id": session_id,
        "reply": state["messages"][-1]["content"] if state.get("messages") else "",
        "messages": state.get("messages", []),
        "guardrail_triggered": state.get("guardrail_triggered", False),
        "turn_count": state.get("turn_count", 0),
        "max_turns": state.get("max_turns", 6),
        "end_session": state.get("end_session", False),
        "mcp_tool_calls": state.get("mcp_tool_calls", []),
        "retrieved_context": state.get("retrieved_context", []),
    }


@app.post("/api/sessions/{session_id}/message/stream")
async def send_message_stream(
    session_id: str,
    payload: MessageRequest,
    claims: dict[str, Any] = Depends(get_current_user_payload),
) -> StreamingResponse:
    """Server-Sent Events streaming endpoint for responsive chat UX."""
    result = await send_message(session_id, payload, claims)

    def event_generator():
        reply = result["reply"]
        words = reply.split(" ")
        for i in range(0, len(words), 4):
            chunk = " ".join(words[i:i + 4])
            if i + 4 < len(words):
                chunk += " "
            yield f"data: {json.dumps({'type': 'token', 'text': chunk})}\n\n"
        yield f"data: {json.dumps({'type': 'done', 'payload': result})}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.post("/api/sessions/{session_id}/evaluate")
async def evaluate_session(
    session_id: str,
    claims: dict[str, Any] = Depends(get_current_user_payload),
) -> dict[str, Any]:
    prev_state = _hydrate_state_from_db(session_id, claims["sub"])
    eval_input = {**prev_state, "end_session": True, "stage": "evaluate"}

    async with open_edusim_mcp() as mcp:
        graph = build_edusim_graph(mcp)
        state = await graph.ainvoke(
            eval_input,
            config={"configurable": {"thread_id": session_id}},
        )

    _SESSION_STATES[session_id] = state
    return {
        "session_id": session_id,
        "evaluation": state.get("evaluation"),
        "saved_evaluation_receipt": state.get("saved_evaluation_receipt"),
        "adaptive_drills": state.get("adaptive_drills", []),
        "mcp_tool_calls": state.get("mcp_tool_calls", []),
    }


@app.get("/api/drills")
def list_drills(claims: dict[str, Any] = Depends(get_current_user_payload)) -> dict[str, Any]:
    drills = get_user_drills(claims["sub"])
    return {"count": len(drills), "drills": drills}


@app.patch("/api/drills/{drill_id}")
def update_drill(
    drill_id: str,
    payload: DrillStatusRequest,
    claims: dict[str, Any] = Depends(get_current_user_payload),
) -> dict[str, Any]:
    res = toggle_drill_status(drill_id, claims["sub"], payload.status)
    if not res:
        raise HTTPException(status_code=404, detail="Drill not found.")
    return res


@app.get("/api/images/{image_id}")
def get_image(
    image_id: str,
    _claims: dict[str, Any] = Depends(get_current_user_payload),
) -> dict[str, Any]:
    img = fetch_document_image(image_id)
    if not img:
        raise HTTPException(status_code=404, detail="Image not found.")
    return img
