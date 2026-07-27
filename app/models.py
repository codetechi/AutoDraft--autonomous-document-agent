from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field, field_validator


# --------------------------------------------------------------------------- #
# API contract
# --------------------------------------------------------------------------- #
class AgentRequest(BaseModel):
    request: str = Field(..., description="Natural language request from the user")

    @field_validator("request")
    @classmethod
    def not_blank(cls, v: str) -> str:
        # Request validation / guardrail: reject empty or absurdly long input
        # before it ever reaches the LLM (saves a wasted, costly call).
        if not v or not v.strip():
            raise ValueError("request must not be empty")
        if len(v) > 4000:
            raise ValueError("request must be under 4000 characters")
        return v.strip()


class TaskStep(BaseModel):
    id: int
    heading: str
    purpose: str
    status: str = "pending"  # pending -> in_progress -> done -> revised


class ReflectionResult(BaseModel):
    complete: bool
    issues: list[str] = []
    notes: str = ""
    revised: bool = False


class AgentResponse(BaseModel):
    request: str
    document_type: str
    title: str
    assumptions: list[str]
    task_plan: list[TaskStep]
    reflection: ReflectionResult
    summary: str
    docx_filename: str
    docx_download_url: str
    offline_mode: bool


# --------------------------------------------------------------------------- #
# Internal working structures
# --------------------------------------------------------------------------- #
class Section(BaseModel):
    heading: str
    purpose: str
    content: str = ""
    bullets: list[str] = []
    table: Optional[dict] = None  # {"headers": [...], "rows": [[...], ...]}
