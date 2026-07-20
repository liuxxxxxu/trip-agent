# Travel Planner Agent

Travel Planner Agent is a local Tauri desktop application with a Python
sidecar that generates structured travel plans and exports them as Markdown.

## Local setup

Install the following prerequisites:

- Node.js and npm
- Rust and the platform prerequisites required by Tauri
- The existing Python environment at
  `D:\\anaconda\\envs\\langchain1.2\\python.exe`

Install the JavaScript dependencies from the repository root:

```powershell
npm.cmd install
```

Install the Python sidecar dependencies in the required environment:

```powershell
D:\\anaconda\\envs\\langchain1.2\\python.exe -m pip install -e .\\sidecar[test]
```

## Run and verify

Run all Python, Rust, and frontend tests:

```powershell
npm.cmd run test
```

Start the desktop application:

```powershell
npm.cmd run dev
```

Build the frontend bundle:

```powershell
npm.cmd --prefix apps/desktop run build
```

## Runtime prerequisites

Before generating travel plans, prepare the Milvus RAG collection from the local
travel guide spreadsheet:

```powershell
D:\\anaconda\\envs\\langchain1.2\\python.exe -m travel_planner_agent.rag.index_travel_guide
```

This RAG database generation step is a required precondition for normal plan
generation. Runtime trip generation may query only the prepared Milvus
collection. It must not read `ref_info/travel_guide.xlsx`, chunk source
documents, upsert document vectors, or automatically rebuild the RAG index.

## Live 12306 ticket candidates

The planner can query live 12306 ticket candidates through the local MCP
server. Pull and run the server before generating a plan that needs live ticket
data:

```powershell
docker pull drfccv/mcp-server-12306:latest
docker run -d --name mcp-server-12306 -p 8000:8000 drfccv/mcp-server-12306:latest
```

The default MCP endpoint is `http://127.0.0.1:8000/mcp`. To use another
non-secret endpoint, set `MCP_12306_URL` in the environment or `.env`, or set
`mcp_12306_url` in the desktop configuration. For example:

```text
MCP_12306_URL=http://127.0.0.1:8000/mcp
```

If the container is stopped or the MCP transport cannot be reached, the planner
continues with honest non-real-time transport guidance; it does not claim live
ticket availability or prices.

## Credentials and protocol

Keep real API keys only in the plaintext configuration file under the operating
system's Tauri app-config directory. The UI receives redacted values after load
and save; unchanged redacted placeholders preserve the existing local secret.
Never commit credentials or keys copied into chat logs.

桌面端 API 密钥仍仅保存在本机 Tauri 应用配置目录的 `config.json` 中。项目根目录
或可执行文件同目录可选放置 `.env`，但其中只能包含 `EMBED_DIMENSION=4096` 等非敏感
运行配置；项目已忽略 `.env`，请勿在其中保存任何 API 密钥。

The desktop process sends one JSON request per line to the Python sidecar's
stdin. The sidecar writes only JSON protocol event lines to stdout; diagnostics,
logs, and tracebacks belong on stderr. A valid smoke-test request is available
at `sidecar/tests/fixtures/generate_plan.request.json`.

The Python sidecar creates a LangChain `travel_butler_agent` for one-shot plan
generation. The agent receives the configured model, weather, transport, Baidu
Maps, accommodation, and prepared Milvus RAG tools, then returns a structured
`PlanReport` validated by Pydantic before Rust receives the result event.

RAG indexing remains an offline preparation step. Runtime trip generation only
queries the prepared Milvus collection and never reads `ref_info/travel_guide.xlsx`
or upserts vectors.
