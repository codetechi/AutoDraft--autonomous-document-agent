"""
llm_client.py
--------------
Thin wrapper around the Groq (OpenAI-compatible, free-tier) chat completion
API, with:

  * exponential-backoff retries on transient network / rate-limit errors
  * a fully deterministic OFFLINE fallback so the agent still runs end to
    end (planning -> execution -> reflection -> docx) with zero API key,
    which makes local development and grading painless.

Swapping providers (Ollama / LM Studio / Gemini) only requires changing
`_call_groq` -> `_call_<provider>` and the base URL / auth header; every
other module talks to `LLMClient.complete()` and never touches HTTP.
"""

from __future__ import annotations

import json
import logging
import os
import time
from typing import Any

import requests

logger = logging.getLogger("agent.llm")

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


class LLMError(Exception):
    """Raised when the LLM cannot produce a usable response after retries."""


class LLMClient:
    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        max_retries: int = 3,
        timeout: float = 30.0,
    ) -> None:
        self.api_key = api_key or os.getenv("GROQ_API_KEY", "").strip()
        self.model = model or os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
        self.max_retries = max_retries
        self.timeout = timeout
        self.offline = not bool(self.api_key)
        if self.offline:
            logger.warning(
                "No GROQ_API_KEY found - LLMClient running in OFFLINE mode "
                "(deterministic local fallback). Set GROQ_API_KEY in .env "
                "for real LLM-generated content."
            )

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    def complete(
        self,
        system: str,
        user: str,
        json_mode: bool = False,
        temperature: float = 0.4,
    ) -> str:
        """Return the raw text content of the model's reply.

        Retries transient failures with exponential backoff. If every
        attempt fails (or no API key is configured) falls back to a
        deterministic offline generator so callers never crash the
        pipeline just because a network call failed.
        """
        if self.offline:
            return self._offline_fallback(system, user, json_mode)

        last_error: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                return self._call_groq(system, user, json_mode, temperature)
            except Exception as exc:  # noqa: BLE001 - we want to catch & retry broadly
                last_error = exc
                wait = min(2 ** attempt, 8)
                logger.warning(
                    "LLM call failed (attempt %s/%s): %s - retrying in %ss",
                    attempt,
                    self.max_retries,
                    exc,
                    wait,
                )
                time.sleep(wait)

        # All retries exhausted -> degrade gracefully instead of 500ing.
        logger.error("LLM call permanently failed after %s attempts: %s",
                      self.max_retries, last_error)
        return self._offline_fallback(system, user, json_mode)

    # ------------------------------------------------------------------ #
    # Provider-specific transport
    # ------------------------------------------------------------------ #
    def _call_groq(
        self, system: str, user: str, json_mode: bool, temperature: float
    ) -> str:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "model": self.model,
            "temperature": temperature,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        resp = requests.post(GROQ_URL, headers=headers, json=payload, timeout=self.timeout)
        if resp.status_code == 429:
            raise LLMError(f"rate limited: {resp.text[:200]}")
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]

    # ------------------------------------------------------------------ #
    # Offline deterministic fallback
    # ------------------------------------------------------------------ #
    def _offline_fallback(self, system: str, user: str, json_mode: bool) -> str:
        """
        Extremely lightweight heuristic generator used only when no LLM is
        reachable. It keeps the *shape* of a response valid (JSON when
        json_mode=True) so downstream parsing code does not need to know
        whether it is talking to a real model or the offline stub.
        """
        if json_mode:
            return self._offline_json(system, user)
        return self._offline_text(user)

    def _offline_json(self, system: str, user: str) -> str:
        # Route based on keywords present in the system prompt so the same
        # fallback client can serve the planner, the writer and the
        # reflection step with plausible structured output.
        sys_l = system.lower()
        if "planning agent" in sys_l:
            return json.dumps(_offline_plan(user))
        if "self-check" in sys_l or "reflection" in sys_l:
            return json.dumps({"complete": True, "issues": [], "notes": "Offline mode: skipped deep reflection."})
        return json.dumps({"content": self._offline_text(user)})

    def _offline_text(self, user: str) -> str:
        return (
            "[Offline mode content] " + user.strip().splitlines()[0][:400]
            if user.strip()
            else "[Offline mode content]"
        )


def _offline_plan(user_prompt: str) -> dict:
    """A generic, always-valid fallback plan used only without an API key."""
    return {
        "document_type": "business report",
        "title": "Generated Report",
        "assumptions": [
            "Running in offline fallback mode - generic structure used because no LLM is configured."
        ],
        "sections": [
            {"heading": "Executive Summary", "purpose": "High level overview of the request."},
            {"heading": "Background", "purpose": "Context for the request."},
            {"heading": "Details", "purpose": "Core content addressing the request."},
            {"heading": "Next Steps", "purpose": "Recommended follow-up actions."},
        ],
    }
