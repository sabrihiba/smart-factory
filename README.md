# Smart Factory

Smart Factory coordinates agents in a simulated industrial production line. The system combines anomaly detection, multi-agent coordination, production planning and resource allocation to propose intelligent responses to industrial incidents.

The project runs locally with Python 3.11 and the project's dependencies installed.

## General demonstrations

Run the examples from the repository root:

```powershell
.\.venv\Scripts\python.exe -m examples.mcp_client_demo
.\.venv\Scripts\python.exe -m examples.langgraph_demo --severity critical --stream
```

These demonstrations run locally without Gemini credentials. The MCP client uses `stdio` by default.

To try Streamable HTTP, start the server in one terminal:

```powershell
.\.venv\Scripts\python.exe -m integrations.mcp.server --transport streamable-http
```

In a second terminal:

```powershell
.\.venv\Scripts\python.exe -m examples.mcp_client_demo --url http://127.0.0.1:8002/mcp
```

To try the asynchronous Gemini coordinator, configure the `LLM_*` values described in `.env.example` in your local `.env`, then run:

```powershell
.\.venv\Scripts\python.exe -m examples.llm_agent_demo
```

For the integrated local workflow with mock agents, negotiation, SQLite and human approval:

```powershell
.\.venv\Scripts\python.exe -m examples.agentic_demo --database demo-workflow.sqlite3 --response approve
```

## Zakaria's optimization scope

The optimization workspace includes:

- Production scheduling with Google OR-Tools CP-SAT.
- Planning Agent for production scheduling proposals.
- Resource Agent for machine availability and compatibility validation.
- Dynamic replanning following simulated industrial incidents.
- Scheduling constraints, including operation precedence and machine conflicts.

All optimization features operate on simulated environments and fictitious data. No physical industrial actions are executed.

## Python setup and tests

Install the project and development dependencies:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

Run the Python tests:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Check code quality:

```powershell
.\.venv\Scripts\python.exe -m ruff check .
```

## Backend local setup

Start the FastAPI backend from the repository root:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app:app --reload --port 8000
```

Useful endpoints include:

- `/health`
- `/metrics`
- `/api/machines`
- `/api/orders`
- `/api/operations`
- `/api/schedules`
- `/api/anomalies`
- `/api/proposals`
- `/api/decisions`

## Frontend local setup

From the repository root:

```powershell
cd frontend
npm install
npm run dev
```

## Docker Compose

From the repository root:

```powershell
docker compose config
docker compose up --build
```

## Documentation

Project learning resources:

- [Learning roadmap](docs/learning/LEARNING_ROADMAP.md)
- [Async coordinator guide](docs/learning/01_ASYNC_ARCHITECTURE.md)
- [MCP session and context guide](docs/learning/02_MCP_REFACTORING.md)
- [LangGraph guide](docs/learning/07_LANGGRAPH.md)
- [Inter-agent communication guide](docs/learning/08_INTER_AGENT_COMMUNICATION.md)
- [Agentic AI implementation report](docs/AGENTIC_AI_IMPLEMENTATION_REPORT.md)

Zakaria's implementation documentation:

- [Zakaria guide](docs/ZAKARIA_GUIDE.md)
- [Zakaria progress](docs/ZAKARIA_PROGRESS.md)
- [Zakaria integration](docs/ZAKARIA_INTEGRATION.md)

The documentation distinguishes implemented local functionality from planned integrations with the other team components.