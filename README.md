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
npm install
```

Install the Python sidecar dependencies in the required environment:

```powershell
D:\\anaconda\\envs\\langchain1.2\\python.exe -m pip install -e .\\sidecar[test]
```

## Run and verify

Run all Python, Rust, and frontend tests:

```powershell
npm run test
```

Start the desktop application:

```powershell
npm run dev
```

Build the frontend bundle:

```powershell
npm --prefix apps/desktop run build
```

## Credentials and protocol

Keep real API keys only in local plaintext configuration files. Never commit
credentials, local configuration files containing them, or keys copied into
chat logs.

The desktop process sends one JSON request per line to the Python sidecar's
stdin. The sidecar writes only JSON protocol event lines to stdout; diagnostics,
logs, and tracebacks belong on stderr. A valid smoke-test request is available
at `sidecar/tests/fixtures/generate_plan.request.json`.
