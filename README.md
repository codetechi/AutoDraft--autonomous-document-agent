# Autonomous Document Agent

A small autonomous agent that takes a natural-language request, **plans its
own task list**, **executes** each step, **reflects on its own draft**, and
returns a polished **.docx** business document — exposed through a FastAPI
`POST /agent` endpoint.

## Quickstart

```bash
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Optional: paste a free Groq key from https://console.groq.com/keys into .env
# If you skip this, the agent runs in OFFLINE MODE (deterministic local
# fallback) so the full pipeline still works with zero API cost.

uvicorn main:app --reload
```

Call it:

```bash
curl -X POST http://localhost:8000/agent \
  -H "Content-Type: application/json" \
  -d '{"request": "Create a project plan for migrating our customer database from MySQL to PostgreSQL"}'
```

Response contains the agent's task plan, its assumptions, the reflection
verdict, and a `docx_download_url` — fetch it with:

```bash
curl -O http://localhost:8000/download/<filename>.docx
```

Or run both required demo inputs directly (no server needed):

```bash
python test_requests.py
```

Interactive API docs: `http://localhost:8000/docs`

## Architecture

```
POST /agent
    │
    ▼
┌─────────────┐   1. plan()        JSON task list: document_type, title,
│  Planner    │ ─────────────────► assumptions, ordered sections
└─────────────┘
    │
    ▼
┌─────────────┐   2. execute()     One LLM call per section, grounded in
│  Executor   │ ─────────────────► the request + assumptions + prior sections
└─────────────┘    (repeated per step in the task list)
    │
    ▼
┌─────────────┐   3. review()      Self-critique against the ORIGINAL
│  Reflector  │ ─────────────────► request; flags weak/incomplete sections
└─────────────┘
    │  (if incomplete) → re-execute only the flagged sections (max 1 round)
    ▼
┌──────────────────┐  4. build_document()   python-docx: title page,
│  document_builder │ ─────────────────────► headings, bullets, tables, footer
└──────────────────┘
    │
    ▼
AgentResponse { task_plan, assumptions, reflection, summary, docx_download_url }
```

**Modules**
- `app/llm_client.py` — provider wrapper (Groq, OpenAI-compatible) with
  retry/backoff and an offline deterministic fallback.
- `app/planner.py` — turns the raw request into a structured task list
  (autonomous planning + JSON-repair error handling).
- `app/executor.py` — writes each section, one LLM call per task.
- `app/reflection.py` — **the mandatory engineering improvement**, see below.
- `app/document_builder.py` — python-docx rendering.
- `app/agent.py` — orchestrates the four stages above.
- `main.py` — FastAPI surface (`/agent`, `/download/{file}`, `/health`).

Each stage is a plain, independently-testable Python class — no agent
framework — so the control flow in `agent.py` is the whole story: you can
read it top to bottom and know exactly what the agent does.

## The Mandatory Engineering Improvement: Reflection / Self-Check

After the executor drafts every section, the agent does not just return the
first draft. `Reflector.review()` sends the **original user request** and
the **full assembled draft** back to the LLM with instructions to critique
it: does the document actually satisfy every explicit requirement? Is any
section generic, off-topic, or contradictory?

If the self-check comes back incomplete, the agent performs **one bounded
revision round**: it rewrites *only* the flagged sections (not the whole
document) and reports what changed in the API response
(`reflection.revised`, `reflection.issues`). The round is capped at 1 so the
agent can't loop indefinitely chasing an LLM's shifting opinion of
"perfect."

**Why this one:** multi-step planning is already required by the base spec,
so it doesn't count as the "extra" improvement. Reflection was chosen over
alternatives like plain retry/fallback (which the LLM client already does
for robustness, as a secondary concern) because it directly targets *output
quality* — the thing a reviewer actually judges when they open the .docx —
for the cost of one cheap extra LLM call over a handful of short sections.

## Two Test Inputs

1. **Standard**: *"Create a project plan for migrating our company's
   customer database from an on-premise MySQL server to a cloud-hosted
   PostgreSQL instance, for a team of 5 engineers over 6 weeks."*
   Clear scope, clear deliverable type (project plan) — a straight-line run
   through plan → execute → reflect (usually) clean → docx.

2. **Complex / ambiguous**: *"We need something for the board about our new
   AI feature — not sure if it should be a pitch or more like a status
   update, we haven't finalized the budget yet but leadership wants
   numbers, and marketing says launch is 'soon' but engineering says it's
   at least a quarter out. Just put together whatever makes sense."*
   Ambiguous document type, missing budget data, conflicting timeline
   claims, no explicit instruction to ask for clarification. The planner
   must autonomously **choose** a document type, **state its assumptions**
   explicitly (e.g. "treating this as a hybrid pitch/status update", "using
   the more conservative engineering timeline"), and the executor fills
   the budget gap with clearly-flowing plausible figures rather than
   stalling the pipeline waiting on a human.

Run both with `python test_requests.py`.

## Debugging Insight

While wiring the offline fallback path in `llm_client.py`, the JSON-mode
branch called a module-level helper (`_offline_text(user)`) that only
existed as an **instance method** (`self._offline_text`). It only surfaced
when the *non-JSON* code path was exercised for the first time in the demo
script — every earlier manual test happened to hit `json_mode=True`
branches that returned before reaching that line, so it looked fine. Root
cause: I'd refactored a standalone helper function into the class for
testability but missed one call site. Fix was a one-line change
(`_offline_text` → `self._offline_text`), but the real lesson was that a
partial refactor without a smoke test across *all* code paths (both
`json_mode=True` and `False`) can hide a `NameError` behind whichever
branch you happen to exercise first. I added `test_requests.py` as an
always-run smoke test specifically so every request touches the planner
(JSON), executor (JSON), and reflection (JSON) paths together, and ran it
before considering the client "done."

## Tradeoff Discussion: Autonomous Planning vs. Deterministic Workflows

The planner asks the LLM to freely decide the document type and section
list rather than picking from a hardcoded template per request category.

- **Chosen (autonomous planning)**: handles the "complex" test case well —
  ambiguous or conflicting requests still get a coherent plan without
  hand-written branching logic for every possible document type. It's also
  what the assignment explicitly asks the agent to demonstrate.
- **Cost**: less predictable output shape than a deterministic workflow
  (e.g. a fixed `if "meeting" in request: use_template(MINUTES_TEMPLATE)`
  state machine). A deterministic workflow would guarantee section
  consistency and be trivially unit-testable per branch, at the cost of
  failing ungracefully on any request that doesn't match a known pattern.
- **Mitigation taken**: the planner's JSON is schema-validated and repaired
  (`Planner._validate_and_repair`) so a malformed or partial LLM plan still
  degrades to a minimum-viable 3-section document instead of crashing the
  request — borrowing some of the "deterministic" safety net without
  giving up the autonomy in the common case.

Given more time, a natural next step would be a hybrid: deterministic
section templates for a few common, well-understood document types (e.g.
meeting minutes always get Attendees/Agenda/Action-Items), with the fully
autonomous planner as the fallback for anything that doesn't match — best
of both, more code to maintain.

## Notes on Offline Mode

`app/llm_client.py` auto-detects a missing `GROQ_API_KEY` and switches to a
deterministic local fallback so the entire pipeline (plan → execute →
reflect → docx) is runnable and demoable without any paid or rate-limited
API. This was primarily built for reliable grading/dev-loop speed; the
`offline_mode` flag is also surfaced in every API response so it's never
silently ambiguous which mode produced a given document. Swap in a real
`GROQ_API_KEY` (or point `_call_groq` at Ollama's OpenAI-compatible
endpoint) for genuinely LLM-authored content.
