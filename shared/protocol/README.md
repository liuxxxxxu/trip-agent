# Travel Planner Agent Protocol

Rust sends one JSON object per line to Python stdin. Python writes one JSON
object per line to stdout. Python writes logs and tracebacks to stderr.

Request envelope:

```json
{"id":"req_001","type":"generate_plan","payload":{}}
```

Event envelope:

```json
{"id":"req_001","type":"progress","stage":"weather","message":"正在查询目的地天气"}
{"id":"req_001","type":"result","payload":{}}
{"id":"req_001","type":"error","code":"WEATHER_API_FAILED","message":"天气查询失败"}
```
