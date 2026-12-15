# Smart Factory

Smart Factory coordinates agents in a simulated industrial production line.
Run the examples from the repository root with Python 3.11 and the project's
dependencies installed.

```powershell
.\.venv\Scripts\python.exe -m examples.mcp_client_demo
.\.venv\Scripts\python.exe -m examples.langgraph_demo --severity critical --stream
```

These two demonstrations run locally without Gemini credentials. The MCP client
uses `stdio` by default. To try Streamable HTTP, start the server in one terminal:

```powershell
.\.venv\Scripts\python.exe -m integrations.mcp.server --transport streamable-http
```

In a second terminal, run the client against the local endpoint:

```powershell
.\.venv\Scripts\python.exe -m examples.mcp_client_demo --url http://127.0.0.1:8002/mcp
```

To try the asynchronous Gemini coordinator, configure the `LLM_*` values described in
`.env.example` in your local `.env` and run:

```powershell
.\.venv\Scripts\python.exe -m examples.llm_agent_demo
```

See the [learning roadmap](docs/learning/LEARNING_ROADMAP.md), the
[async coordinator guide](docs/learning/01_ASYNC_ARCHITECTURE.md), and the
[MCP session and context guide](docs/learning/02_MCP_REFACTORING.md). The
[LangGraph guide](docs/learning/07_LANGGRAPH.md) explains the workflow and its
streaming demo. The demo also prints each workflow's message history. See the
[inter-agent communication guide](docs/learning/08_INTER_AGENT_COMMUNICATION.md).

For the integrated local workflow with mock agents, negotiation, SQLite and
human approval, run:

```powershell
.\.venv\Scripts\python.exe -m examples.agentic_demo --database demo-workflow.sqlite3 --response approve
```

See the [Agentic AI implementation report](docs/AGENTIC_AI_IMPLEMENTATION_REPORT.md)
for phase status and team integration boundaries.
