# Travel Planner Agent Desktop App Design

## Overview

This project builds a desktop travel-planning agent for travelers. The first version is a form-based planner: the user enters a departure city, destination city, departure date, return date, budget range, fixed preference tags, and optional free-form requirements. The app generates a professional, concise, executable travel report.

The app uses real tools as primary information sources. The local travel guide spreadsheet is used through RAG as a supplemental knowledge source, not as the main source for real-time information.

Real API keys must never be pasted into chat or committed to the repository. The repository will provide templates and ignore rules; actual credentials stay in local plaintext configuration files managed by the desktop app.

## MVP Scope

The first version supports:

- Two-city planning: one departure city and one destination city.
- Departure date and return date.
- Round-trip train/high-speed rail ticket lookup.
- Recent real weather and far-future seasonal climate guidance.
- Baidu Maps based accommodation and attraction discovery.
- Explainable accommodation recommendations.
- Attraction recommendations.
- Daily itinerary recommendations.
- Budget range estimation.
- Local history storage.
- Markdown export.
- Settings page for local plaintext API/model configuration.

The first version does not support:

- Multi-city route optimization.
- Conversational plan editing after generation.
- Hotel booking, live hotel inventory, or OTA scraping.
- Ticket purchasing.
- Uploading or sharing real API keys in chat.

## Architecture

The app uses a Tauri + Vue + Rust + Python LangChain sidecar architecture.

Vue owns the user experience. It renders the planner form, settings page, generation progress, report view, history view, and Markdown export entry point.

Rust runs as the Tauri main process. It owns local desktop capabilities: reading and writing plaintext config, saving history, exporting Markdown, starting the Python sidecar, managing sidecar lifecycle, sending requests through stdin, and receiving events through stdout.

Python runs as an embedded sidecar process. It owns LangChain, agent orchestration, tool calls, RAG, model calls, and structured report generation. It does not open a network port. Rust and Python communicate through newline-delimited JSON messages over stdin/stdout.

Stdout is reserved for protocol messages only. Python logs, warnings, stack traces, and debugging output must go to stderr so Rust can parse stdout deterministically.

Example message flow:

```json
{"id":"req_001","type":"generate_plan","payload":{}}
{"id":"req_001","type":"progress","stage":"weather","message":"Querying destination weather"}
{"id":"req_001","type":"result","payload":{}}
{"id":"req_001","type":"error","code":"WEATHER_API_FAILED","message":"Weather lookup failed; seasonal guidance was used"}
```

The architecture principle is: Vue manages experience, Rust manages desktop and local files, and Python manages agent intelligence and tools.

## Core Components

### Vue Frontend

- `PlannerForm`: captures departure city, destination city, departure date, return date, budget range, preference tags, and optional free-form requirements.
- `SettingsPage`: saves LLM, embedding, HeWeather, Baidu Maps, and other model/tool configuration to local plaintext config through Tauri commands.
- `GenerationProgress`: displays agent stages, tool progress, and downgrade notices.
- `PlanReportView`: displays the structured report: overview, round-trip traffic, weather, accommodation, attractions, daily itinerary, budget, and reminders.
- `HistoryView`: lists saved plans, opens historical reports, and triggers Markdown export.

### Rust/Tauri Main Process

- `config_manager`: reads and writes local plaintext config, provides a safe template, and ensures real config files are ignored by Git.
- `sidecar_manager`: starts the Python sidecar, writes JSON lines to stdin, reads JSON lines from stdout, monitors health, and restarts once after an unexpected crash.
- `plan_command`: receives generation requests from Vue, assigns request ids, forwards messages to Python, and emits progress/result/error events back to the frontend.
- `history_store`: saves final structured report JSON locally and reloads saved reports.
- `markdown_exporter`: converts a structured report into Markdown.

### Python Sidecar

- `stdio_server`: reads newline-delimited JSON from stdin, dispatches requests, and writes progress/result/error events to stdout.
- `agent_orchestrator`: coordinates LangChain agent execution and final structured report generation.
- `tools/`: wraps HeWeather, 12306, Baidu Maps, accommodation recommendation, and other deterministic utilities.
- `rag/`: loads `ref_info/travel_guide.xlsx`, builds or reads a local vector store, and exposes retrieval for local guide context.
- `schemas/`: defines request, tool-result, event, and final report models.

## Tool Responsibilities

### HeWeather Tool

The weather tool returns real forecast data when the travel dates fall within the provider's available forecast window. For dates outside that window, it returns historical climate or seasonal guidance and clearly marks that the data is not a real forecast.

### 12306 Tool

The train ticket tool queries outbound and return train/high-speed rail options. It returns candidate trains, departure and arrival times, duration, seat availability, prices when available, and recommendation reasons. It does not purchase tickets.

### Baidu Maps Tool

The map tool performs city parsing, geocoding, POI search, accommodation candidate discovery, attraction candidate discovery, and distance/location convenience support.

### Accommodation Recommendation Tool

Accommodation recommendations are explainable and do not depend on OTA scraping. The tool ranks Baidu Maps POI candidates using budget fit, location convenience, preference fit, and available POI metadata. If there are too few reliable candidates, the report gives area-level recommendations instead of inventing hotel names.

### Travel Guide RAG

The RAG system uses `ref_info/travel_guide.xlsx` as supplemental local knowledge. It retrieves relevant guide snippets for destination background, attractions, food, tips, and travel notes. RAG context enriches the report but does not replace real-time tools.

## Data Flow

1. The user submits the planner form in Vue.
2. Vue calls a Tauri command with a structured `PlanRequest`.
3. Rust validates local configuration, creates a request id, sends a `generate_plan` JSON message to the Python sidecar, and subscribes to sidecar events.
4. Python validates the request and configuration, then emits progress events.
5. Python collects tool data:
   - Baidu Maps resolves cities and retrieves destination POIs.
   - 12306 retrieves outbound and return ticket candidates.
   - HeWeather retrieves real weather or seasonal guidance.
   - RAG retrieves supplemental local travel context.
6. Python performs deterministic recommendation and estimation where possible:
   - Accommodation ranking.
   - Attraction filtering.
   - Budget range estimation.
7. LangChain generates a structured `PlanReport` from tool outputs and RAG context.
8. Python emits a final result event.
9. Rust saves the structured report JSON to local history.
10. Vue renders the report and allows Markdown export.

The model may organize and explain information, but it must not invent real-time data. Missing or failed real-time data must be labeled.

## Report Structure

The final report is stored as structured JSON and rendered by the frontend. It includes:

- Overview: destination, dates, trip length, budget range, and preference fit.
- Round-trip transport: recommended outbound and return train options with reasons.
- Weather: real forecasts where available, seasonal guidance where needed, and packing/risk notes.
- Accommodation recommendations: explainable recommendations or area-level guidance.
- Attraction recommendations: recommended POIs with reasons and fit to preferences.
- Daily itinerary: morning, afternoon, and evening suggestions for each trip day, including travel and meal notes where useful.
- Budget estimate: ranges for transport, accommodation, food, tickets, local transport, and contingency.
- Practical reminders: documents, booking, weather, route, and risk notes.

The writing style is professional, concise, and executable, like a practical itinerary document.

## Configuration

The settings page stores local plaintext configuration for:

- LLM API key.
- LLM base URL.
- LLM model name.
- Embedding API key.
- Embedding base URL.
- Embedding model name.
- HeWeather API key.
- Baidu Maps API key.
- Optional provider-specific settings.

The repository should include a config template only. Actual config files must be ignored by Git. Real keys must not be uploaded into chat or source control.

## Error Handling And Downgrades

Configuration errors are caught before generation. If required model, embedding, HeWeather, or Baidu Maps config is missing, Rust asks the user to complete settings. Sensitive fields are not fully displayed.

Individual tool failures should not automatically fail the whole plan:

- If HeWeather fails, use seasonal guidance and label the downgrade.
- If 12306 fails, keep the transport section but mark real-time ticket lookup as unavailable and provide manual purchase guidance.
- If Baidu Maps fails, downgrade accommodation and attractions to RAG plus non-real-time suggestions, and label the lack of POI verification.
- If RAG fails, continue with real-time tool results without local guide enrichment.
- If accommodation candidates are insufficient, provide area-level selection advice instead of fabricated specific hotels.

Agent failures are handled with one repair attempt for structured output. If repair fails, Python returns a clear error and any available tool summary.

Rust detects sidecar startup failure, unexpected exit, and timeout. It attempts one restart after an unexpected crash. If the restart fails, the frontend shows a clear Agent service error.

## Testing Strategy

Python tests cover:

- `stdio_server` JSON input/output behavior.
- Tool parsing with mocked HeWeather, Baidu Maps, and 12306 responses.
- RAG loading and retrieval from the travel guide spreadsheet.
- Accommodation ranking behavior.
- Budget range estimation.
- Structured `PlanReport` schema validation and repair failure handling.

Rust/Tauri tests cover:

- Plaintext config read/write.
- Sidecar startup, stdin write, stdout event parsing, and abnormal exit handling.
- History save/load.
- Markdown export from structured report data.

Frontend tests cover:

- Planner form validation.
- Settings save behavior and sensitive field display.
- Progress and downgrade notice rendering.
- Report rendering for all required sections.
- History open and Markdown export flow.

## MVP Acceptance Criteria

- The user can enter model, embedding, HeWeather, and Baidu Maps configuration in the settings page.
- Real API keys are stored only in local plaintext config and are ignored by Git.
- The user can generate a travel plan from two cities, departure date, return date, budget, preference tags, and optional free-form requirements.
- The app queries outbound and return train/high-speed rail information.
- The app queries real weather when available and uses seasonal guidance for far-future dates.
- The app provides explainable accommodation recommendations based on Baidu Maps POI data.
- The app provides attraction recommendations.
- The app uses `travel_guide.xlsx` through RAG for supplemental guide context.
- The app displays a structured professional report with daily itinerary recommendations.
- The app saves plan history locally.
- The app exports Markdown.
- If any external tool fails, the report clearly marks missing real-time data or downgrade behavior instead of fabricating information.
