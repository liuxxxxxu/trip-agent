from __future__ import annotations

from collections.abc import Callable
from uuid import uuid4

from pydantic import ValidationError

from travel_planner_agent.schemas import PlanReport, PlanRequest

REQUIRED_TOOL_NAMES = {
    "weather": {"get_weather_context"},
    "transport": {"12306_query-tickets", "get_transport_context"},
    "map_or_attraction": {"search_baidu_places"},
    "rag": {"retrieve_travel_guide_context"},
}


def build_agent_user_message(request: PlanRequest) -> str:
    preferences = ", ".join(request.preference_tags) if request.preference_tags else "none"
    freeform = request.freeform_requirements.strip() or "none"
    return "\n".join(
        [
            "Generate a one-shot structured travel plan for this PlanRequest.",
            f"departure_city: {request.departure_city}",
            f"destination_city: {request.destination_city}",
            f"departure_date: {request.departure_date}",
            f"return_date: {request.return_date}",
            f"outbound_departure_time_start: {request.outbound_departure_time_start}",
            f"outbound_departure_time_end: {request.outbound_departure_time_end}",
            f"return_departure_time_start: {request.return_departure_time_start}",
            f"return_departure_time_end: {request.return_departure_time_end}",
            f"budget_min: {request.budget_min}",
            f"budget_max: {request.budget_max}",
            f"preference_tags: {preferences}",
            f"freeform_requirements: {freeform}",
        ]
    )


def extract_plan_report(agent_output: object) -> PlanReport:
    if isinstance(agent_output, PlanReport):
        return agent_output
    if isinstance(agent_output, dict) and "structured_response" in agent_output:
        return PlanReport.model_validate(agent_output["structured_response"])
    return PlanReport.model_validate(agent_output)


def _tool_call_names(tool_calls: object) -> set[str]:
    if not isinstance(tool_calls, list):
        return set()

    names = set()
    for call in tool_calls:
        if not isinstance(call, dict):
            continue
        name = call.get("name")
        if isinstance(name, str):
            names.add(name)
            continue
        function = call.get("function")
        if isinstance(function, dict) and isinstance(function.get("name"), str):
            names.add(function["name"])
    return names


def _message_tool_names(message: object) -> set[str]:
    names = set()
    if isinstance(message, dict):
        name = message.get("name")
        if isinstance(name, str):
            names.add(name)
        names.update(_tool_call_names(message.get("tool_calls")))
        additional_kwargs = message.get("additional_kwargs")
        if isinstance(additional_kwargs, dict):
            names.update(_tool_call_names(additional_kwargs.get("tool_calls")))
    name = getattr(message, "name", None)
    if isinstance(name, str):
        names.add(name)
    names.update(_tool_call_names(getattr(message, "tool_calls", None)))
    additional_kwargs = getattr(message, "additional_kwargs", None)
    if isinstance(additional_kwargs, dict):
        names.update(_tool_call_names(additional_kwargs.get("tool_calls")))
    return names


def tool_attempts_from_output(agent_output: object) -> set[str]:
    messages = agent_output.get("messages", []) if isinstance(agent_output, dict) else []
    attempts: set[str] = set()
    for message in messages:
        attempts.update(_message_tool_names(message))
    return attempts


def validate_required_evidence(agent_output: object) -> None:
    attempted = tool_attempts_from_output(agent_output)
    missing_groups = [
        group for group, names in REQUIRED_TOOL_NAMES.items() if attempted.isdisjoint(names)
    ]
    if missing_groups:
        raise RuntimeError(
            "required evidence tools were not attempted: " + ", ".join(missing_groups)
        )


def _invoke_agent(agent, message: str, thread_id: str) -> object:
    return agent.invoke(
        {"messages": [{"role": "user", "content": message}]},
        config={"configurable": {"thread_id": thread_id}},
    )


def run_agent_with_repair(
    agent,
    request: PlanRequest,
    progress: Callable[[str, str], None],
) -> PlanReport:
    progress("agent_startup", "Creating travel butler agent runtime.")
    message = build_agent_user_message(request)
    thread_id = uuid4().hex
    progress("agent_generation", "Gathering evidence and generating structured report.")
    first_output = _invoke_agent(agent, message, thread_id)

    try:
        progress("validation", "Validating structured PlanReport output.")
        validate_required_evidence(first_output)
        return extract_plan_report(first_output)
    except (RuntimeError, ValidationError, ValueError) as first_error:
        progress("repair", "Repairing invalid structured report once.")
        repair_message = (
            f"{message}\n\nThe previous output was invalid: {first_error}. "
            "Return a complete PlanReport and ensure required evidence tools are attempted."
        )
        repaired_output = _invoke_agent(agent, repair_message, thread_id)
        try:
            progress("validation", "Validating repaired PlanReport output.")
            validate_required_evidence(repaired_output)
            return extract_plan_report(repaired_output)
        except (RuntimeError, ValidationError, ValueError) as repair_error:
            raise RuntimeError(
                "Agent did not return a valid PlanReport after one repair attempt."
            ) from repair_error
