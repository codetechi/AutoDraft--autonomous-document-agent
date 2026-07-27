"""
executor.py
-----------
Executes the plan produced by `planner.py` one step (section) at a time.
Each step is an independent "tool call" in the loose sense: the agent asks
the LLM to draft one section, grounded in the original request, the chosen
document type, the agent's stated assumptions, and a running summary of the
sections written so far (so the document stays coherent instead of each
section being generated in isolation).
"""

from __future__ import annotations

import json
import logging

from .llm_client import LLMClient
from .models import Section

logger = logging.getLogger("agent.executor")

WRITER_SYSTEM_PROMPT = """You are the writing module of an autonomous document agent.
Write the content for ONE section of a business document.

Rules:
- Stay strictly relevant to the section's purpose and the overall user request.
- Write in clear, professional business prose. Use mock/plausible data where the
  user did not supply real numbers (label nothing as fake - just make it read
  naturally, e.g. plausible dates, budget figures, names, or metrics).
- Prefer concrete specifics over generic filler.
- Respond with ONLY valid JSON matching exactly:
{
  "content": "1-4 short paragraphs of prose for this section, use \\n\\n between paragraphs",
  "bullets": ["optional bullet points, [] if none needed"],
  "table": {"headers": ["..."], "rows": [["...", "..."]]}  // omit or null if a table doesn't fit
}
"""


class Executor:
    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm

    def execute_section(
        self,
        user_request: str,
        document_type: str,
        assumptions: list[str],
        heading: str,
        purpose: str,
        prior_sections_summary: str,
    ) -> Section:
        user_prompt = (
            f"Original user request:\n\"\"\"{user_request}\"\"\"\n\n"
            f"Document type: {document_type}\n"
            f"Assumptions the agent already made: {assumptions}\n"
            f"Sections already written so far (for coherence, do not repeat them):\n"
            f"{prior_sections_summary or '(none yet - this is the first section)'}\n\n"
            f"Now write ONLY this section:\n"
            f"Heading: {heading}\n"
            f"Purpose: {purpose}\n"
        )
        raw = self.llm.complete(
            system=WRITER_SYSTEM_PROMPT,
            user=user_prompt,
            json_mode=True,
            temperature=0.5,
        )
        data = self._parse(raw, heading)
        return Section(
            heading=heading,
            purpose=purpose,
            content=data.get("content", ""),
            bullets=data.get("bullets") or [],
            table=data.get("table") or None,
        )

    @staticmethod
    def _parse(raw: str, heading: str) -> dict:
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            logger.warning("Executor: falling back to raw text for section '%s'", heading)
            # Error handling & recovery: never let one malformed section
            # response take down the whole document generation.
            return {"content": raw.strip()[:2000], "bullets": [], "table": None}
