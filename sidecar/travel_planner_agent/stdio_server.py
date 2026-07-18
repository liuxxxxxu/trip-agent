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
EmitFn = Callable[[str], None]


def configure_standard_streams() -> None:
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name)
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8")


def encode_event(event: ProgressEvent | ResultEvent | ErrorEvent) -> str:
    return event.model_dump_json()


def process_line(line: str, generate: GenerateFn, emit: EmitFn) -> None:
    try:
        raw = json.loads(line)
    except json.JSONDecodeError as exc:
        emit(
            encode_event(
                ErrorEvent(
                    id="unknown",
                    code="INVALID_JSON",
                    message="Request line is not valid JSON.",
                    details={"error": str(exc)},
                )
            )
        )
        return

    try:
        request = ProtocolRequest.model_validate(raw)
    except ValidationError as exc:
        emit(
            encode_event(
                ErrorEvent(
                    id=str(raw.get("id", "unknown")) if isinstance(raw, dict) else "unknown",
                    code="INVALID_REQUEST",
                    message="Request does not match generate_plan protocol.",
                    details={"errors": exc.errors(include_context=False)},
                )
            )
        )
        return

    def progress(stage: str, message: str) -> None:
        emit(encode_event(ProgressEvent(id=request.id, stage=stage, message=message)))

    try:
        report = generate(request.payload, progress)
    except Exception as exc:
        print(f"generation failed: {exc}", file=sys.stderr)
        emit(
            encode_event(
                ErrorEvent(
                    id=request.id,
                    code="GENERATION_FAILED",
                    message="Travel plan generation failed.",
                    details={"error": str(exc)},
                )
            )
        )
        return

    emit(encode_event(ResultEvent(id=request.id, payload=report)))


def handle_line(line: str, generate: GenerateFn) -> list[str]:
    emitted: list[str] = []
    process_line(line, generate, emitted.append)
    return emitted


def default_generate(request: PlanRequest, progress: Callable[[str, str], None]) -> PlanReport:
    from travel_planner_agent.agent_orchestrator import generate_plan
    from travel_planner_agent.config import has_real_api_configuration

    if has_real_api_configuration():
        progress("config", "Loaded local service configuration for the travel butler agent.")

    return generate_plan(request, progress)


def main() -> int:
    from travel_planner_agent.config import load_app_config

    configure_standard_streams()
    load_app_config()
    for line in sys.stdin:
        stripped = line.strip()
        if not stripped:
            continue
        process_line(stripped, default_generate, lambda output: print(output, flush=True))
    return 0
