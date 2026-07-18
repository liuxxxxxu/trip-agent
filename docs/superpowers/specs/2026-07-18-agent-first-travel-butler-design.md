# Agent-First Travel Butler Sidecar Design

## Overview

The Python sidecar should be centered on a real LangChain agent entity, not on a hard-coded workflow that happens to call a few LangChain-wrapped tools.

The first Agent-first version introduces a `travel_butler_agent` created with `create_agent()`. The chat model created by `init_chat_model()` is only one dependency of that agent. The agent entity owns the travel-butler system prompt, bound tools, middleware chain, in-memory runtime state, and structured `PlanReport` output contract.

This version keeps the product scope narrow: a single request generates one structured travel plan. It does not add persistent multi-turn memory, cross-session checkpointers, conversational editing, or long-term user preference storage.

## Goals

- Make Python sidecar behavior match the architecture expectation that the backend is an intelligent travel-planning agent.
- Use Pydantic models as the structured input and output contracts.
- Create the intelligent entity with `create_agent()`, injecting model, tools, system prompt, middleware, and in-memory state.
- Bind weather, transport, Baidu Maps, RAG, and accommodation capabilities as agent tools.
- Require the agent to attempt key evidence-gathering tools before producing the final report.
- Ensure missing or failed real-time data is labeled as unavailable or downgraded instead of invented.
- Preserve the existing JSONL stdio protocol between Rust and Python.

## Non-Goals

- Persistent checkpointer storage.
- Multi-turn travel-plan editing.
- Long-term memory across app launches.
- Autonomous purchase, booking, or account actions.
- Replacing desktop history storage. History remains a Rust/Tauri responsibility.
- Rebuilding the RAG index during normal plan generation.

## Runtime Preconditions

The prepared Milvus RAG collection is a required precondition for normal travel-plan generation. Before users rely on the generator, the offline indexing command must read `ref_info/travel_guide.xlsx`, chunk and embed the source content, and write the resulting vectors and metadata to Milvus.

Normal trip generation is not responsible for preparing this database. It may only embed the current retrieval query and search the prepared Milvus collection. It must not read `ref_info/travel_guide.xlsx`, chunk source documents, upsert document vectors, expose offline indexing as an agent tool, or automatically rebuild the RAG index as a fallback.

## Architecture

The Python sidecar keeps the existing protocol boundary:

- `stdio_server` reads newline-delimited JSON requests and emits progress, result, and error events.
- `agent_orchestrator` becomes an Agent runtime adapter instead of a business workflow controller.
- `agent_factory` or an equivalent module builds the model, tools, middleware, and `travel_butler_agent`.
- `tools/` modules expose tested capability functions and thin LangChain `@tool` wrappers.
- `schemas.py` remains the shared Pydantic contract for requests, tool outputs, protocol events, and final reports.

The core runtime shape is:

```python
model = init_chat_model(...)

travel_butler_agent = create_agent(
    model=model,
    tools=travel_butler_tools,
    system_prompt=TRAVEL_BUTLER_SYSTEM_PROMPT,
    middleware=travel_butler_middleware,
    checkpointer=in_memory_checkpointer,
    response_format=PlanReport,
)
```

Exact LangChain parameter names may vary with the installed version, so implementation should follow the current environment API while preserving this design intent.

## Agent Entity

The agent is the primary intelligent runtime object.

Its injected dependencies are:

- `model`: created from local plaintext config with `init_chat_model()` or the compatible LangChain API for the installed version.
- `tools`: weather, transport, Baidu Maps, RAG retrieval, and accommodation recommendation tools.
- `system_prompt`: the travel-butler role and behavioral contract.
- `middleware`: safeguards and runtime controls for retries, tool-call limits, context handling, and structured-output repair where supported.
- `checkpointer`: in-memory only for the first version.
- `response_format`: the `PlanReport` Pydantic model or the closest supported structured-output strategy.

The agent should be named or traced as `travel_butler_agent` when the LangChain API supports naming. This improves logs, traces, and future UI attribution.

## System Prompt

The system prompt defines the agent as a professional, cautious, practical travel butler.

It must require the agent to:

- Generate a concrete, executable travel plan from the user's structured request.
- Treat tool results as evidence and prefer them over prior knowledge.
- Attempt weather, transport, map or attraction, and RAG travel-guide tools before finalizing a report.
- Use accommodation ranking when candidate data is available.
- Never fabricate train availability, ticket prices, weather, opening hours, hotel names, ratings, or POI verification.
- Mark unavailable or failed tool data clearly in the final report.
- Respect the user's dates, budget, destination, departure city, preference tags, and free-form requirements.
- Produce only a result that conforms to the `PlanReport` schema.

The prompt should avoid asking follow-up questions in the first version. The desktop flow is form-based, so the agent should generate the best plan possible from the submitted `PlanRequest`.

## Pydantic Contracts

`PlanRequest` is the structured input contract from Rust to Python.

`PlanReport` is the structured output contract from Python to Rust and Vue.

Tool argument and result models should also be Pydantic-friendly. Existing schemas such as `WeatherSection`, `Recommendation`, `TransportSection`, `BudgetItem`, and `DayPlan` should remain the normalized data boundary. Tool wrappers should return normalized data, not provider-specific raw payloads.

If the agent returns invalid structured output, the runtime should attempt one repair. If repair fails, Python returns a protocol error with a clear message instead of emitting partial invalid JSON.

## Tool Strategy

Each tool module should keep two layers:

- A deterministic capability function that can be unit-tested without LangChain.
- A thin LangChain `@tool` wrapper that delegates to the capability function.

Agent-bound tools for the first version:

- Weather context: queries real forecast when configured and within provider limits; otherwise returns unavailable or seasonal guidance.
- Transport context: queries or constructs round-trip train/high-speed rail context; unavailable data must be labeled.
- Baidu place search: retrieves or downgrades attraction and location context.
- Travel guide RAG retrieval: searches the prepared Milvus collection only; it must not read the spreadsheet or upsert vectors during generation.
- Accommodation recommendation: ranks normalized candidates or provides area-level guidance when specific candidates are insufficient.

The system prompt should require at least one attempt for weather, transport, map or attraction, and RAG context. The implementation may additionally enforce this with middleware, tool-call inspection, or validation of the final report's downgrade fields.

## Middleware

The first version should keep middleware modest and practical:

- Tool-call limit to prevent runaway loops.
- Model-call limit to cap cost and latency.
- Retry middleware for transient model or tool failures where supported.
- Optional context-editing or message-trimming middleware if the agent state grows unexpectedly.
- Structured-output repair or validation logic, either as middleware or as adapter-level retry.

No human-in-the-loop approval middleware is required because the agent does not perform purchases, bookings, file deletion, or other high-risk external actions.

## Checkpointer And State

The first version uses memory only. State exists for a single generation run and may be discarded after the request completes.

The desktop app's saved plan history remains separate from LangChain checkpointer state. History is still owned by Rust/Tauri and stores final structured reports, not raw agent execution state.

This keeps the first implementation focused while leaving a path for later persistent threads, multi-turn edits, and user preference memory.

## Runtime Flow

1. Vue submits the planner form.
2. Rust validates desktop-side configuration and sends a JSONL `generate_plan` request to Python.
3. `stdio_server` validates the protocol envelope and `PlanRequest`.
4. `agent_orchestrator.generate_plan()` loads service config and creates the Agent runtime.
5. The adapter converts `PlanRequest` into a concise human/user message plus structured context.
6. The `travel_butler_agent` runs with the system prompt, tools, middleware, and in-memory state.
7. The agent calls tools to gather evidence and produces a structured `PlanReport`.
8. The adapter validates the `PlanReport` with Pydantic.
9. If validation fails, the adapter performs one repair attempt.
10. Python emits a final result event or a clear error event through stdout.

Progress events should still be emitted for visible stages. In the first implementation, progress can be emitted around agent startup, tool-evidence collection, structured report generation, and validation. If LangChain stream events are available, the adapter can map tool-call events into more specific progress messages.

## Error Handling

Configuration errors should fail early with clear messages.

Individual tool failures should not automatically fail the whole plan. Tool wrappers should return normalized unavailable or downgrade states when possible. Unexpected exceptions should be caught by the adapter and converted into a protocol error if the agent cannot recover.

The final report must distinguish:

- Real-time verified data.
- Seasonal or general guidance.
- Unavailable provider data.
- RAG context that was retrieved from the prepared guide collection.
- User free-form requirements that were not independently verified.

## Testing Strategy

Python tests should cover:

- Model factory reads local config without exposing secrets.
- Agent factory calls `create_agent()` with model, tools, system prompt, middleware, in-memory state, and `PlanReport` response format.
- Tool wrappers delegate to deterministic capability functions and return normalized schemas.
- `agent_orchestrator.generate_plan()` invokes the agent runtime instead of hand-writing a report.
- Successful agent output is validated as `PlanReport`.
- Invalid structured output triggers one repair attempt.
- Repair failure returns a protocol error.
- Required evidence-gathering behavior is either asserted through prompt/tool policy tests or through runtime validation.
- Existing stdio protocol tests continue to pass.

Integration tests may use a fake model or fake agent runtime so the suite does not depend on live LLM credentials.

## Acceptance Criteria

- `agent_orchestrator.py` no longer manually constructs the travel report as its main behavior.
- A real LangChain agent is created with `create_agent()`.
- The created agent receives a configured model, tool list, travel-butler system prompt, middleware, in-memory state/checkpointer, and structured output schema.
- Weather, transport, map or attraction, RAG, and accommodation capabilities are available as agent tools.
- The agent returns a Pydantic-validated `PlanReport`.
- Tool failures are labeled as downgrades instead of being silently invented around.
- The stdio JSONL contract remains compatible with the desktop app.
- The first version supports one-shot plan generation only.
