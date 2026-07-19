# Travel Planner Agent Protocol

The desktop process writes one JSON request object per line to Python stdin.
The Python sidecar writes one JSON event object per line to stdout. Stdout must
contain protocol JSON only; logs, diagnostics, and tracebacks must be written to
stderr.

## Request

```json
{
  "id": "req_001",
  "type": "generate_plan",
  "payload": {
    "departure_city": "Shanghai",
    "destination_city": "Hangzhou",
    "departure_date": "2026-08-10",
    "return_date": "2026-08-12",
    "budget_min": 1500,
    "budget_max": 3000,
    "preference_tags": ["food", "history"],
    "freeform_requirements": "Prefer convenient lodging and a relaxed pace."
  }
}
```

## Events

Progress events may precede exactly one terminal `result` or `error` event for
each request.

```json
{"id":"req_001","type":"progress","stage":"weather","message":"Checking destination weather"}
{"id":"req_001","type":"result","payload":{"overview":{},"transport":[]}}
{"id":"req_001","type":"error","code":"GENERATION_FAILED","message":"Travel plan generation failed.","details":{}}
```
