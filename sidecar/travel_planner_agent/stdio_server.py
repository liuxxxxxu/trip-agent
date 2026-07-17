from __future__ import annotations

import json
import sys
from collections.abc import Callable

from pydantic import ValidationError

from travel_planner_agent.schemas import (
    ErrorEvent,
    PlanReport,
    PlanRequest,
    ProgressEvent,
    ProtocolRequest,
    ResultEvent,
)

GenerateFn = Callable[[PlanRequest, Callable[[str, str], None]], PlanReport]


def encode_event(event: ProgressEvent | ResultEvent | ErrorEvent) -> str:
    return event.model_dump_json()


def handle_line(line: str, generate: GenerateFn) -> list[str]:
    emitted: list[str] = []

    try:
        raw = json.loads(line)
    except json.JSONDecodeError as exc:
        return [
            encode_event(
                ErrorEvent(
                    id="unknown",
                    code="INVALID_JSON",
                    message="Request line is not valid JSON.",
                    details={"error": str(exc)},
                )
            )
        ]

    try:
        request = ProtocolRequest.model_validate(raw)
    except ValidationError as exc:
        return [
            encode_event(
                ErrorEvent(
                    id=str(raw.get("id", "unknown")) if isinstance(raw, dict) else "unknown",
                    code="INVALID_REQUEST",
                    message="Request does not match generate_plan protocol.",
                    details={"errors": exc.errors(include_context=False)},
                )
            )
        ]

    def progress(stage: str, message: str) -> None:
        emitted.append(encode_event(ProgressEvent(id=request.id, stage=stage, message=message)))

    try:
        report = generate(request.payload, progress)
    except Exception as exc:
        print(f"generation failed: {exc}", file=sys.stderr)
        emitted.append(
            encode_event(
                ErrorEvent(
                    id=request.id,
                    code="GENERATION_FAILED",
                    message="Travel plan generation failed.",
                    details={"error": str(exc)},
                )
            )
        )
        return emitted

    emitted.append(encode_event(ResultEvent(id=request.id, payload=report)))
    return emitted


def default_generate(request: PlanRequest, progress: Callable[[str, str], None]) -> PlanReport:
    from travel_planner_agent.agent_orchestrator import generate_plan

    return generate_plan(request, progress)


def main() -> int:
    for line in sys.stdin:
        stripped = line.strip()
        if not stripped:
            continue
        for output in handle_line(stripped, default_generate):
            print(output, flush=True)
    return 0
