from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from langchain.agents import create_agent

from travel_planner_agent.schemas import PlanReport


@dataclass(frozen=True)
class ToolValidationResult:
    name: str
    available: bool
    reason: str


def tool_name(tool: object) -> str:
    name = getattr(tool, "name", None)
    return name if isinstance(name, str) and name else type(tool).__name__


def filter_mountable_tools(
    model: object,
    tools: list[object],
    *,
    create_agent_fn=create_agent,
    progress: Callable[[str, str], None] | None = None,
) -> tuple[list[object], list[ToolValidationResult]]:
    kept: list[object] = []
    results: list[ToolValidationResult] = []
    for tool in tools:
        name = tool_name(tool)
        try:
            create_agent_fn(
                model=model,
                tools=[tool],
                system_prompt="Validate that this tool can be mounted.",
                response_format=PlanReport,
                name=f"tool_mount_probe_{name}",
            )
        except Exception as exc:
            reason = f"{type(exc).__name__}: {exc}"
            results.append(ToolValidationResult(name=name, available=False, reason=reason))
            if progress is not None:
                progress("tool_validation", f"{name} unavailable for agent mounting: {reason}")
            continue
        kept.append(tool)
        results.append(ToolValidationResult(name=name, available=True, reason="mountable"))
        if progress is not None:
            progress("tool_validation", f"{name} available for agent mounting.")
    return kept, results
