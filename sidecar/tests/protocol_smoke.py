from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


FAKE_SIDECAR = """
from travel_planner_agent.schemas import PlanReport
import travel_planner_agent.stdio_server as stdio_server


def fake_generate(request, progress):
    progress("tool_validation", "get_weather_context available for agent mounting.")
    progress("agent_generation", "Generated a deterministic smoke-test report.")
    return PlanReport.model_validate(
        {
            "overview": {
                "destination": request.destination_city,
                "date_range": f"{request.departure_date} to {request.return_date}",
                "trip_days": (request.return_date - request.departure_date).days + 1,
                "budget_range": f"{request.budget_min}-{request.budget_max} CNY",
                "preference_fit": "deterministic protocol smoke test",
            },
            "transport": [],
            "weather": {"mode": "unavailable", "summary": "unavailable", "packing_notes": []},
            "accommodations": [],
            "attractions": [],
            "daily_itinerary": [],
            "budget_estimate": [],
            "practical_reminders": [],
        }
    )


stdio_server.default_generate = fake_generate
raise SystemExit(stdio_server.main())
"""


def main() -> int:
    sidecar_directory = Path(__file__).resolve().parents[1]
    fixture = (sidecar_directory / "tests" / "fixtures" / "generate_plan.request.json").read_text(
        encoding="utf-8"
    )
    with tempfile.TemporaryDirectory() as resource_dir:
        completed = subprocess.run(
            [sys.executable, "-c", FAKE_SIDECAR],
            cwd=sidecar_directory,
            env={**os.environ, "TRAVEL_PLANNER_RESOURCE_DIR": resource_dir},
            input=(fixture + "\n").encode("utf-8"),
            capture_output=True,
            timeout=30,
            check=False,
        )
    stdout = completed.stdout.decode("utf-8")
    stderr = completed.stderr.decode("utf-8", errors="replace")
    lines = [line for line in stdout.splitlines() if line.strip()]
    events = [json.loads(line) for line in lines]
    if completed.returncode != 0:
        raise RuntimeError(f"sidecar exited with {completed.returncode}: {stderr}")
    validation_indices = [
        index
        for index, event in enumerate(events)
        if event.get("type") == "progress" and event.get("stage") == "tool_validation"
    ]
    if not validation_indices:
        raise RuntimeError("sidecar stdout did not include tool_validation progress")
    validation_index = validation_indices[0]
    terminal_indices = [
        index for index, event in enumerate(events) if event.get("type") in {"result", "error"}
    ]
    if any(index < validation_index for index in terminal_indices):
        raise RuntimeError("sidecar emitted a terminal event before tool_validation progress")
    if not events or events[-1].get("type") != "result":
        raise RuntimeError("sidecar stdout did not end with a result event")
    if validation_index >= len(events) - 1:
        raise RuntimeError("tool_validation progress did not precede the final result event")
    print(f"protocol smoke passed: {len(events)} JSON events; final=result")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
