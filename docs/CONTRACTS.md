# Smart Factory — Communication Contracts

## Purpose

This document defines the shared communication contracts used by the Smart Factory components.

All agents must respect the agreed data structures and interfaces.

## Shared Schemas

| Schema | Description |
|---|---|
| SensorReading | Industrial sensor measurements |
| Machine | Machine configuration and operational state |
| ProductionOrder | Production order information |
| ProductionOperation | Individual production operation |
| ScheduleAssignment | Operation assignment to a machine |
| ProductionSchedule | Production scheduling information |
| AnomalyAlert | Machine condition classification and alert |
| NegotiationRequest | Request for a specialized agent proposal |
| ProposedAction | Structured production action |
| Proposal | Proposed production adaptation |
| Decision | Coordinator decision and approval status |
| AgentMessage | Standard inter-agent message envelope |

## Agent Interfaces

### Supervision Agent

Receives a SensorReading and returns an AnomalyAlert through the analyze method.

### Planning Agent

Receives a NegotiationRequest and production context.

Returns a Proposal through the propose method.

### Resource Agent

Receives a NegotiationRequest and resource context.

Returns a Proposal through the propose method.

Evaluates resource feasibility through the validate_proposal method.

### Coordinator Agent

Receives an AnomalyAlert and returns a Decision through the handle_alert method.

## Classification Labels

- normal
- warning
- critical

These labels represent the target classification categories. Their definitions and dataset mapping must be validated by the machine learning team.

## Data Conventions

- Python field names use snake_case.
- Enum values use lowercase strings.
- Message identifiers use UUIDs by default.
- Operational timestamps use UTC.
- Scheduling durations are expressed in minutes.
- Confidence values range from 0 to 1.
- Machine workload ranges from 0 to 100 percent.
- Speed factors range from 0 to 1.
- Sensor features and units remain provisional until dataset validation.

## Validation Rules

- Invalid data must be rejected before processing.
- Machine compatibility must be respected.
- Schedule end times must be later than start times.
- Required human approvals must be recorded.
- Agent proposals must be independently validated before execution.
- Message payloads must be validated against the corresponding schema.

## Local Agent Messages

Each `AgentMessage` has its own `message_id`. The messages in one workflow
share a `correlation_id`. A decision replies to the supervision alert. A
proposal or failed request replies to the original request through `reply_to`,
which contains the parent's `message_id`. The proposal payload references the
business `request_id`, `negotiation_id` and `round_number`.

The communication layer checks both the envelope and the business payload
before the workflow accepts a response. It rejects duplicate message IDs,
duplicate business IDs and a second reply to a parent message in the same
workflow. `ErrorPayload` and `ProposalDisposition` are communication-layer
payloads. Existing shared schemas and agent interfaces still carry the
business data.

## Protocol Interoperability

The shared Pydantic schemas define the business
contracts of the Smart Factory system.

The system will progressively support MCP and A2A
through dedicated protocol adapters.

### MCP Integration

MCP tools will expose validated industrial information
to the coordinator agent.

Tool inputs and outputs must respect the relevant
shared schemas.

### Implemented MCP Tools

- get_machine_status(machine_id: str)
- get_sensor_readings(machine_id: str)
- get_available_machines()
- get_compatible_machines(operation_type: str)
- get_current_schedule()

All tools are read-only.

The MCP server reuses existing industrial schemas
and tool implementations.

The local transports are `stdio` and Streamable HTTP. Tool outputs retain
their business fields. MCP results also carry `_meta.smart_factory_context`
with the snapshot's `revision` and its UTC `captured_at` time. This is
transport metadata and is separate from the shared Pydantic business schemas.
The coordinator rejects missing, stale or mismatched context metadata
before using an MCP result in an advisory analysis.

### A2A Integration

A2A messages and task artifacts carry structured business data in a JSON
DataPart. Requests identify the skill and input; replies identify the
original A2A message and the output. Proposal exchanges also preserve
the original business envelope and its identifiers.

Existing business contracts include:

- AnomalyAlert
- NegotiationRequest
- Proposal
- ProposedAction
- Decision

Business identifiers must be preserved across
protocol exchanges to ensure traceability.

### Compatibility Principles

- Agent business logic must remain independent
  of communication protocols.
- Protocol adapters must validate incoming data.
- Existing Python interfaces must remain usable
  for local development and testing.
- Communication errors and timeouts must be handled.
- Remote requests must not bypass safety constraints.
- Protocol-specific schemas will be introduced
  during the implementation of MCP and A2A.

## Contract Changes

Changes to shared schemas or agent interfaces must be communicated to all team members and reviewed through a pull request.

## Contract Version

Version 0.1.0 — Initial development contracts.
