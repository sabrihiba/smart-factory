# Smart Factory

Smart Factory coordinates agents in a simulated industrial production line.
Run the examples from the repository root with Python 3.11 and the project's
dependencies installed.

```powershell
.\.venv\Scripts\python.exe -m examples.mcp_client_demo
.\.venv\Scripts\python.exe -m examples.langgraph_demo --severity critical
```

These two demonstrations run locally without Gemini credentials. To try the
asynchronous Gemini coordinator, configure the `LLM_*` values described in
`.env.example` in your local `.env` and run:

```powershell
.\.venv\Scripts\python.exe -m examples.llm_agent_demo
```

See the [learning roadmap](docs/learning/LEARNING_ROADMAP.md) and the
[async coordinator guide](docs/learning/01_ASYNC_ARCHITECTURE.md).
