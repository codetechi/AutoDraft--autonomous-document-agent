"""
agent.py
--------
Orchestrates the full autonomous loop:

    plan()  ->  execute() each step  ->  reflect()  ->  revise() if needed  ->  build docx

This is intentionally a plain Python class (not a heavyweight framework)
so the control flow is easy to read and reason about end to end - see the
README "Tradeoff Discussion" (Simplicity vs Extensibility).
"""

from __future__ import annotations

import logging

from .document_builder import build_document
from .executor import Executor
from .llm_client import LLMClient
from .models import AgentResponse, ReflectionResult, Section, TaskStep
from .planner import Planner
from .reflection import Reflector

logger = logging.getLogger("agent.core")

OUTPUT_DIR = "app/generated"
MAX_REVISION_ROUNDS = 1  # bounded self-correction - see reflection.py docstring


class DocumentAgent:
    def __init__(self, llm: LLMClient | None = None) -> None:
        self.llm = llm or LLMClient()
        self.planner = Planner(self.llm)
        self.executor = Executor(self.llm)
        self.reflector = Reflector(self.llm)

    def run(self, user_request: str) -> AgentResponse:
        # ---------- 1. PLAN --------------------------------------------------
        logger.info("Planning for request: %.120s", user_request)
        plan = self.planner.plan(user_request)
        task_steps: list[TaskStep] = self.planner.to_task_steps(plan)

        # ---------- 2. EXECUTE --------------------------------------------
        sections: list[Section] = []
        summary_so_far = ""
        for step in task_steps:
            step.status = "in_progress"
            section = self.executor.execute_section(
                user_request=user_request,
                document_type=plan["document_type"],
                assumptions=plan["assumptions"],
                heading=step.heading,
                purpose=step.purpose,
                prior_sections_summary=summary_so_far,
            )
            sections.append(section)
            summary_so_far += f"- {section.heading}: {section.content[:150]}\n"
            step.status = "done"

        # ---------- 3. REFLECT (mandatory engineering improvement) --------
        reflection, sections_to_revise = self.reflector.review(user_request, sections)
        revised = False

        if not reflection.complete and sections_to_revise and MAX_REVISION_ROUNDS > 0:
            logger.info("Reflection flagged sections for revision: %s", sections_to_revise)
            by_heading = {s.heading: s for s in sections}
            for heading in sections_to_revise:
                target = by_heading.get(heading)
                if not target:
                    continue
                for step in task_steps:
                    if step.heading == heading:
                        step.status = "revising"
                revised_section = self.executor.execute_section(
                    user_request=user_request,
                    document_type=plan["document_type"],
                    assumptions=plan["assumptions"]
                    + [f"Revision note: {'; '.join(reflection.issues)}"],
                    heading=target.heading,
                    purpose=target.purpose,
                    prior_sections_summary=summary_so_far,
                )
                by_heading[heading] = revised_section
                for i, s in enumerate(sections):
                    if s.heading == heading:
                        sections[i] = revised_section
                for step in task_steps:
                    if step.heading == heading:
                        step.status = "revised"
                revised = True

        reflection.revised = revised
        for step in task_steps:
            if step.status not in ("revised",):
                step.status = "done"

        # ---------- 4. BUILD DOCX -------------------------------------------
        docx_path = build_document(
            title=plan["title"],
            document_type=plan["document_type"],
            user_request=user_request,
            assumptions=plan["assumptions"],
            sections=sections,
            output_dir=OUTPUT_DIR,
        )
        filename = docx_path.split("/")[-1]

        summary = (
            f"Generated a {plan['document_type']} titled \u201c{plan['title']}\u201d "
            f"with {len(sections)} sections."
            + (f" Revised {len(sections_to_revise)} section(s) after self-check."
               if revised else " Self-check found no issues on first draft.")
        )

        return AgentResponse(
            request=user_request,
            document_type=plan["document_type"],
            title=plan["title"],
            assumptions=plan["assumptions"],
            task_plan=task_steps,
            reflection=reflection,
            summary=summary,
            docx_filename=filename,
            docx_download_url=f"/download/{filename}",
            offline_mode=self.llm.offline,
        )
