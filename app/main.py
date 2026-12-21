"""HTTP API around the agent, served by uvicorn on Cloud Run."""

import logging
import time
import uuid
from dataclasses import dataclass, field

from fastapi import FastAPI, HTTPException
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from pydantic import BaseModel, Field

from app.agent import root_agent
from app.config import get_settings
from app.logging_config import setup_logging

APP_NAME = "metrics_agent"
USER_ID = "api"

setup_logging()
logger = logging.getLogger(__name__)

# In-memory sessions are per instance and vanish on restart. Fine for a demo;
# swap for VertexAiSessionService or DatabaseSessionService for real multi-turn use.
session_service = InMemorySessionService()
runner = Runner(agent=root_agent, app_name=APP_NAME, session_service=session_service)

app = FastAPI(title="Metrics Agent", version="1.0.0")


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    session_id: str | None = None


class AskResponse(BaseModel):
    answer: str
    session_id: str
    agents: list[str]
    tools: list[str]
    latency_ms: int


@dataclass
class AgentResult:
    """What happened during one agent run."""

    answer: str = ""
    agents: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)


async def _get_or_create_session(session_id: str | None) -> str:
    if session_id:
        existing = await session_service.get_session(
            app_name=APP_NAME, user_id=USER_ID, session_id=session_id
        )
        if existing:
            return existing.id
    session = await session_service.create_session(app_name=APP_NAME, user_id=USER_ID)
    return session.id


async def run_agent(question: str, session_id: str) -> AgentResult:
    """Run one turn and record which agents and tools took part."""
    result = AgentResult()
    message = types.Content(role="user", parts=[types.Part(text=question)])
    async for event in runner.run_async(
        user_id=USER_ID, session_id=session_id, new_message=message
    ):
        if event.author and event.author != "user" and event.author not in result.agents:
            result.agents.append(event.author)
        result.tools.extend(call.name for call in event.get_function_calls())
        if event.is_final_response() and event.content and event.content.parts:
            result.answer = "".join(p.text for p in event.content.parts if p.text)
    return result


@app.get("/healthz")
def healthz() -> dict:
    """Liveness check used by smoke tests."""
    settings = get_settings()
    return {"status": "ok", "env": settings.environment, "model": settings.model}


@app.post("/ask", response_model=AskResponse)
async def ask(request: AskRequest) -> AskResponse:
    """Answer a metrics question."""
    request_id = uuid.uuid4().hex[:12]
    started = time.perf_counter()
    session_id = await _get_or_create_session(request.session_id)

    try:
        result = await run_agent(request.question, session_id)
    except Exception as exc:
        logger.exception("agent run failed", extra={
            "event": "agent_error", "request_id": request_id, "session_id": session_id,
        })
        raise HTTPException(status_code=502, detail=f"Agent error (request {request_id})") from exc

    latency_ms = int((time.perf_counter() - started) * 1000)
    logger.info("question answered", extra={
        "event": "ask",
        "request_id": request_id,
        "session_id": session_id,
        "agents": result.agents,
        "tools": result.tools,
        "latency_ms": latency_ms,
        "empty_answer": not result.answer,
    })
    return AskResponse(
        answer=result.answer or "Sorry, I could not produce an answer.",
        session_id=session_id,
        agents=result.agents,
        tools=result.tools,
        latency_ms=latency_ms,
    )
