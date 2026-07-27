"""
test_requests.py
-----------------
Runs the two required demo inputs directly against the DocumentAgent
(no HTTP server needed) and prints the task plan + reflection + docx path
for each. Also works against the live API if RUN_VIA_API=1 (requires the
server to already be running on localhost:8000).

Usage:
    python test_requests.py
"""

import json
import os
from dotenv import load_dotenv

load_dotenv()

STANDARD_REQUEST = (
    "Create a project plan for migrating our company's customer database "
    "from an on-premise MySQL server to a cloud-hosted PostgreSQL instance, "
    "for a team of 5 engineers over 6 weeks."
)

COMPLEX_REQUEST = (
    "We need something for the board about our new AI feature - not sure if "
    "it should be a pitch or more like a status update, we haven't finalized "
    "the budget yet but leadership wants numbers, and marketing says launch is "
    "'soon' but engineering says it's at least a quarter out. Just put together "
    "whatever makes sense so we're not walking in empty-handed."
)


def run_locally():
    from app.agent import DocumentAgent

    agent = DocumentAgent()
    for label, req in [("STANDARD", STANDARD_REQUEST), ("COMPLEX", COMPLEX_REQUEST)]:
        print(f"\n{'=' * 80}\n{label} REQUEST\n{'=' * 80}")
        print(f"Request: {req}\n")
        result = agent.run(req)
        print("--- Agent Task Plan ---")
        for step in result.task_plan:
            print(f"  [{step.status:>10}] {step.id}. {step.heading} - {step.purpose}")
        print("\n--- Assumptions ---")
        for a in result.assumptions:
            print(f"  - {a}")
        print("\n--- Reflection / Self-check ---")
        print(
            f"  complete={result.reflection.complete} revised={result.reflection.revised}"
        )
        if result.reflection.issues:
            print(f"  issues: {result.reflection.issues}")
        print(f"  notes: {result.reflection.notes}")
        print(f"\n--- Summary ---\n  {result.summary}")
        print(
            f"\n--- Document ---\n  {os.path.abspath('app/generated/' + result.docx_filename)}"
        )


def run_via_api():
    import requests

    for label, req in [("STANDARD", STANDARD_REQUEST), ("COMPLEX", COMPLEX_REQUEST)]:
        print(f"\n{'=' * 80}\n{label} REQUEST (via API)\n{'=' * 80}")
        resp = requests.post(
            "http://localhost:8000/agent", json={"request": req}, timeout=120
        )
        resp.raise_for_status()
        print(json.dumps(resp.json(), indent=2))


if __name__ == "__main__":
    if os.getenv("RUN_VIA_API") == "1":
        run_via_api()
    else:
        run_locally()
