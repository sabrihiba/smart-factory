# Smart Factory — System Architecture

## Overview

Smart Factory is an intelligent multi-agent system designed to supervise a simulated industrial production line, detect anomalies and coordinate dynamic production decisions.

## Architecture Components

### Industrial Simulation

Responsible: Houssam Akodad.

Simulates industrial machines, production operations, orders and sensor readings using SimPy.

### Supervision Agent

Responsible: Houssam Akodad.

Processes sensor readings and uses a supervised machine learning model to classify machine conditions as Normal, Warning or Critical.

### Planning Agent

Responsible: Zakaria El Achab.

Uses optimization techniques to generate production schedules and propose dynamic replanning solutions.

### Resource Agent

Responsible: Zakaria El Achab.

Evaluates machine availability, operation compatibility, capacity and resource allocation constraints.

### Coordinator Agent

Responsible: Hiba Sabri.

Orchestrates specialized agents, manages negotiations, evaluates proposals and coordinates validated production decisions.

The coordinator will use LangGraph and structured LLM outputs.

## Communication Architecture

All agents exchange standardized data using shared Pydantic schemas and Python interfaces.

The communication contracts are defined in:

- `shared/enums.py`
- `shared/schemas/`
- `shared/interfaces.py`

Local planning and resource calls pass through a communication service. It
wraps business requests and proposals in `AgentMessage`, checks the sender,
recipient, correlation and business references, and records accepted messages
in the current LangGraph state. Local agents still receive their existing
Pydantic request and workflow context through their Python interfaces.

The workflow records the supervision alert, the coordinator's initial decision,
requests, proposals and structured errors. The history is scoped to one
execution and provides duplicate detection within that execution. See the
[inter-agent communication guide](learning/08_INTER_AGENT_COMMUNICATION.md).

## Agent Interoperability

The system will progressively integrate two standardized
protocols to improve interoperability between agents,
tools and industrial services.

### Model Context Protocol (MCP)

MCP will allow the coordinator agent to access
industrial tools and contextual information.

Implemented MCP tools:

- Retrieve machine status.
- Retrieve sensor readings.
- Retrieve the current production schedule.
- Retrieve available machines.
- Retrieve machines compatible with an operation.

The MCP server exposes read-only tools.
Production modifications will remain subject to
deterministic validation and approval policies.

### Agent-to-Agent Protocol (A2A)

A2A 0.3 JSON-RPC adapters support explicitly configured agent endpoints.
The client discovers Agent Cards and skills, validates the origin and protocol,
and reads correlated messages or completed task artifacts. Tests exercise
temporary loopback endpoints with the existing mock agents.

Coordinator-side capabilities:

- Agent Cards.
- Agent capability discovery.
- Structured message exchange.
- Remote task execution.
- Task status management.
- Exchange of proposals and results.

### Integration Strategy

LangGraph will remain responsible for workflow
orchestration, negotiation and decision-making.

MCP will provide access to tools and contextual data.

A2A will provide communication between distributed
agents.

Existing Pydantic schemas and Python interfaces
will remain the foundation of the business contracts.

Protocol adapters will be implemented progressively
without rewriting the internal logic of the agents.

## Decision Workflow

1. Collect industrial sensor readings.
2. Classify machine conditions.
3. Generate a supervision alert.
4. Analyze the situation.
5. Request proposals from specialized agents.
6. Evaluate and negotiate proposals.
7. Validate industrial constraints.
8. Request human approval when required.
9. Apply the validated decision to the simulated production system.
10. Record the results.

## Infrastructure

The planned infrastructure includes FastAPI, PostgreSQL, MLflow, Docker Compose, GitHub Actions, Prometheus, Grafana and a Linux cloud virtual machine.

## Safety Principles

LLM outputs must not override deterministic industrial constraints.

Critical decisions must follow predefined validation and approval policies.

The system operates on a simulated production environment and is not intended to control real industrial equipment directly.

## Architecture Status

Initial architecture and communication contracts.

Dataset features, machine configurations, production capacities and deployment infrastructure remain subject to team validation.

## LLM Coordinator Integration

The coordinator uses LangChain to communicate with
a configurable Large Language Model.

The initial provider is Google Gemini.

The LLM integration includes:

- Centralized model configuration.
- System prompts.
- Structured outputs using Pydantic.
- Industrial anomaly analysis.
- Deterministic decision validation.
- Rule-based fallback.
- Automated tests using mock LLM responses.

The LLM provides advisory analysis and does not
directly execute production actions.

Normal conditions are handled without LLM calls.

Tool Calling, MCP, and LangGraph orchestration are described below.
A2A communication will be introduced in a later phase.

## Coordinator Tool Calling

The coordinator uses LangChain tools to retrieve
industrial context dynamically.

Available tools:

- get_machine_status
- get_sensor_readings
- get_available_machines
- get_compatible_machines
- get_current_schedule

The tool-enabled coordinator extends the existing
LLM coordinator and preserves deterministic
decision policies.

The current implementation includes:

- Dynamic tool selection.
- Structured tool arguments.
- Tool execution and result handling.
- Bounded tool-calling iterations.
- Error handling.
- Structured final analysis.
- Rule-based fallback.

All current tools are read-only.

Industrial context is temporarily provided by
local simulated data.

The MCP server exposes these tools through protocol adapters. Real industrial
services will provide context through the same integration boundary.

## Asynchronous Coordinator

Use `await agent.ahandle_alert(alert)` from an application event loop.
`aanalyze_alert()` returns the structured advisory analysis directly.
The Gemini coordinators await LangChain `ainvoke()` for model responses and
structured outputs. The MCP coordinator awaits discovery and tool calls on
the async client. Local tool queries and the reactive policy stay synchronous
because they work on in-memory data.

The constructor options `analysis_timeout` (120 seconds by default) and
`max_concurrent_analyses` (4 by default) bound the async queue wait and
execution per coordinator instance. The Gemini provider's `LLM_TIMEOUT`
and retry setting continue to apply. An analysis failure or deadline
returns the deterministic decision from `ahandle_alert()`. Caller
cancellation propagates after coroutine cleanup.

Reuse the coordinator on one application event loop and close an
owned model there via `async with` or `aclose()`. The injection caller
manages an injected model's lifecycle. The synchronous entry points remain
available to existing scripts and synchronous graph callers. See the
[async coordinator guide](learning/01_ASYNC_ARCHITECTURE.md).

## MCP Integration

The coordinator supports industrial tool discovery
and execution through the Model Context Protocol.

The MCP integration includes:

- A dedicated MCP server.
- An MCP client.
- Dynamic tool discovery.
- Structured tool arguments.
- Read-only industrial tools.
- Tool authorization.
- Error handling.
- Integration with the Gemini coordinator.
- Automated integration tests.

The same read-only server supports local `stdio` and Streamable HTTP on
`127.0.0.1`. The asynchronous MCP coordinator reuses one session for tool
discovery and calls within an analysis. Independent analyses open independent
sessions. A closed or expired session can be initialized again once for an
eligible read. Session cleanup closes the SDK transport and its resources.

The local context provider supplies an isolated snapshot to each consumer.
The LangGraph demonstration builds its input from the same scenario as the
MCP server and pins the expected revision in the coordinator. Each MCP tool
result carries the revision and the capture time. The coordinator checks
them before it uses the result and drops the advisory analysis on stale or
inconsistent context. See the [MCP session and context guide](learning/02_MCP_REFACTORING.md).

## Mock Specialized Agents

Temporary specialized agents are implemented
to support independent coordinator development.

The mock agents include:

- MockSupervisionAgent
- MockPlanningAgent
- MockResourceAgent

All mock agents follow the shared Python interfaces
and Pydantic business contracts.

The supervision mock returns predefined classifications.

The planning mock proposes compatible alternative
machine allocations.

The resource mock proposes candidate resources
and validates basic allocation constraints.

These implementations are intended for development
and testing purposes only.

They do not provide real machine learning inference
or complete industrial scheduling optimization.

The mock agents will be replaced progressively
by the real specialized agents.

Dependency injection will facilitate this replacement. 

## LangGraph Orchestration

The system uses LangGraph to orchestrate
the specialized industrial agents.

The orchestration layer includes:

- A shared IndustrialState.
- A supervision node.
- A coordinator node.
- A planning node.
- A resource management node.
- A proposal validation node.

The workflow keeps sequential edges and supports native asynchronous runs with
`ainvoke()` and node updates with `astream()`. Existing synchronous callers can
use `invoke()`. Agents are injected through the existing business interfaces
or coordinator-side async methods, with a blocking-call adapter for synchronous
agents on the async path.

`NORMAL` returns a reactive decision without consultation. `WARNING` requests
proposals when the affected machine has a scheduled assignment. `CRITICAL`
always requests proposals after establishing the protective decision. The
workflow verifies the alert, decision and proposal identifiers, then delegates
feasibility validation to the resource agent.

The state contains typed issues for agent failures. A missing valid supervision
alert prevents a decision. A failed coordinator uses the reactive fallback.
A failed proposal or validation is excluded as other eligible operations proceed.
See the [LangGraph workflow guide](learning/07_LANGGRAPH.md).

The integrated runtime enables bounded negotiation and deterministic
arbitration. LangGraph can persist state to SQLite and interrupt for
human approval. The simulation boundary reserves an eligible approved
decision at most once per SQLite database.

The LangGraph demonstration and MCP server use the shared demonstration
context provider. A real simulator or backend can supply this provider's
snapshot later.

No production actions are executed directly.
