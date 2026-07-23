from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path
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
    for stream_name in ("stdin", "stdout", "stderr"):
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
                    details={"errors": exc.errors(include_context=False, include_input=False)},
                )
            )
        )
        return

    def progress(stage: str, message: str) -> None:
        emit(encode_event(ProgressEvent(id=request.id, stage=stage, message=message)))

    try:
        report = generate(request.payload, progress)
    except Exception as exc:
        error_code, error_message = classify_generation_error(exc)
        error_detail = sanitize_generation_error(str(exc))
        print(f"generation failed: {exc}", file=sys.stderr)
        traceback.print_exception(type(exc), exc, exc.__traceback__, file=sys.stderr)
        emit(
            encode_event(
                ErrorEvent(
                    id=request.id,
                    code=error_code,
                    message=error_message,
                    details={"error": error_detail},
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


def classify_generation_error(exc: Exception) -> tuple[str, str]:
    if _is_authentication_error(exc):
        return (
            "AUTHENTICATION_FAILED",
            "Travel plan generation failed because a provider rejected authentication.",
        )
    return "GENERATION_FAILED", "Travel plan generation failed."


def sanitize_generation_error(message: str) -> str:
    lowered = message.lower()
    if "tool name" in lowered or "tool-name" in lowered or "unsupported" in lowered:
        return "provider tool-name error"
    return message


def _is_authentication_error(exc: Exception) -> bool:
    current: BaseException | None = exc
    while current is not None:
        status_code = getattr(getattr(current, "response", None), "status_code", None)
        if status_code == 401:
            return True
        message = str(current).lower()
        if "401" in message or "unauthorized" in message or "authentication" in message:
            return True
        current = current.__cause__ or current.__context__
    return False


def prepare_travel_guide_index(resource_dir: Path | None = None) -> None:
    resource_root = resource_dir or Path(os.getenv("TRAVEL_PLANNER_RESOURCE_DIR", str(Path.cwd())))
    guide_path = resource_root / "ref_info" / "travel_guide.xlsx"
    if not guide_path.is_file():
        return

    from travel_planner_agent.config import load_service_config
    from travel_planner_agent.rag.index_travel_guide import index_travel_guide

    index_travel_guide(guide_path, load_service_config())


def main() -> int:
    from travel_planner_agent.config import load_app_config

    configure_standard_streams()
    load_app_config()
    try:
        prepare_travel_guide_index()
    except Exception as exc:
        print(f"travel guide index preparation failed: {exc}", file=sys.stderr)
        return 1
    for line in sys.stdin:
        stripped = line.strip()
        if not stripped:
            continue
        process_line(stripped, default_generate, lambda output: print(output, flush=True))
    return 0
