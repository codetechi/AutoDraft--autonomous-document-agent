"""
main.py
-------
FastAPI entrypoint.

    POST /agent   { "request": "..." }   -> plan + reflection + docx download link
    GET  /download/{filename}            -> fetch the generated .docx
    GET  /health                         -> liveness probe
"""

from __future__ import annotations

import logging
import os

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import ValidationError

from app.agent import OUTPUT_DIR, DocumentAgent
from app.models import AgentRequest, AgentResponse

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("agent.api")

app = FastAPI(
    title="Autonomous Document Agent",
    description=(
        "Accepts a natural-language request, autonomously plans and executes "
        "the steps needed, self-reviews its own draft, and returns a polished "
        "Word document."
    ),
    version="1.0.0",
)

# Single shared agent instance - LLMClient is stateless/thread-safe per request.
agent = DocumentAgent()


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "offline_mode": agent.llm.offline}


@app.post("/agent", response_model=AgentResponse)
def run_agent(payload: AgentRequest) -> AgentResponse:
    try:
        logger.info("Received request: %.200s", payload.request)
        result = agent.run(payload.request)
        logger.info("Completed request -> %s", result.docx_filename)
        return result
    except ValidationError as exc:
        # Request validation & guardrail failures surface as 422s.
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        # Error handling & recovery: never leak stack traces to the client;
        # log full detail server-side, return a clean 500 to the caller.
        logger.exception("Agent run failed")
        raise HTTPException(status_code=500, detail=f"Agent failed: {exc}") from exc


@app.get("/download/{filename}")
def download(filename: str) -> FileResponse:
    # Basic path-traversal guardrail.
    safe_name = os.path.basename(filename)
    path = os.path.join(OUTPUT_DIR, safe_name)
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(
        path,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=safe_name,
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
