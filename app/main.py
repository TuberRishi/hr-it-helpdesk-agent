"""FastAPI application and web chat UI for the HR & IT Helpdesk Agent."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.agent import HelpdeskAgent
from app.config import Settings, get_settings
from mcp_server.client import list_mcp_tools
from mcp_server.db import query_department_summary

STATIC_DIR = Path(__file__).resolve().parent / "static"

_agent_instance: HelpdeskAgent | None = None


def get_agent() -> HelpdeskAgent:
    global _agent_instance
    if _agent_instance is None:
        _agent_instance = HelpdeskAgent()
    return _agent_instance


def set_agent(agent: HelpdeskAgent | None) -> None:
    """Allow tests to inject a configured HelpdeskAgent instance."""
    global _agent_instance
    _agent_instance = agent


@asynccontextmanager
async def lifespan(_: FastAPI):
    get_agent()
    yield


app = FastAPI(
    title="HR & IT Helpdesk Agent",
    description="LangGraph + ChromaDB RAG + PostgreSQL MCP + Security Guardrails",
    version="1.0.0",
    lifespan=lifespan,
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    requester_role: str = Field(default="employee")


class ChatResponse(BaseModel):
    question: str
    answer: str
    status: str
    intent: str
    citations: list[str]
    mcp_tools_used: list[str]
    guardrails: dict[str, Any]
    model_used: str


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health() -> dict[str, Any]:
    settings: Settings = get_settings()
    agent = get_agent()
    pg_ok = False
    pg_error: str | None = None
    try:
        query_department_summary()
        pg_ok = True
    except Exception as exc:
        pg_error = str(exc)

    return {
        "status": "ok",
        "vector_store_chunks": agent.vector_store.count(),
        "postgresql_connected": pg_ok,
        "postgresql_error": pg_error,
        "gemini_configured": settings.has_gemini_key,
        "gemini_model": settings.gemini_model,
        "strict_guardrails": settings.strict_guardrails,
    }


@app.post("/api/chat", response_model=ChatResponse)
def chat(payload: ChatRequest) -> ChatResponse:
    agent = get_agent()
    # Role is strictly validated against known server-side roles; default is standard employee.
    safe_role = (
        payload.requester_role
        if payload.requester_role in {"employee", "hr_helpdesk_operator"}
        else "employee"
    )
    res = agent.ask(payload.question, requester_role=safe_role)
    return ChatResponse(**res.to_dict())


@app.get("/api/policies")
def list_policies() -> dict[str, Any]:
    settings = get_settings()
    agent = get_agent()
    files = (
        sorted(p.name for p in settings.policy_docs_dir.iterdir() if p.is_file())
        if settings.policy_docs_dir.exists()
        else []
    )
    return {
        "policy_files": files,
        "indexed_chunks": agent.vector_store.count(),
        "collection": settings.chroma_collection,
    }


@app.get("/api/mcp/tools")
async def get_mcp_tools() -> dict[str, Any]:
    tools = await list_mcp_tools()
    return {"tools": tools}
