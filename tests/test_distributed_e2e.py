import asyncio
import socket
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import httpx
import pytest
import uvicorn
from a2a.client.errors import (
    A2AClientHTTPError,
    A2AClientJSONRPCError,
    A2AClientTimeoutError,
)
from a2a.types import DataPart, MessageSendParams
from langchain_core.messages import AIMessage
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from agents.coordinator.schemas import CoordinatorAnalysis
from agents.mocks import MockPlanningAgent, MockResourceAgent, MockSupervisionAgent
from communication import MessageFactory
from integrations.a2a.adapters import ANALYZE, PROPOSE, VALIDATE
from integrations.a2a.client import A2AAgentClient
from integrations.mcp.client import IndustrialMCPClient
from integrations.mcp.demo_context import create_demo_provider
from orchestration.approval import ApprovalPolicy, ApprovalRequest, ExecutionGate
from orchestration.persistence import (
    WorkflowConflict,
    new_thread_id,
    sqlite_checkpointer,
)
from orchestration.runtime import AgentEndpoints, open_runtime
from shared.enums import ActionType, AgentType, DecisionStatus, MessageType, Severity
from shared.schemas import (
    AgentMessage,
    Machine,
    NegotiationRequest,
    ProductionOperation,
    ProductionOrder,
    ProductionSchedule,
    Proposal,
    SensorReading,
)


@pytest.fixture
def anyio_backend():
    return "asyncio"


def json_context(context):
    return {
        "machines": [Machine.model_validate(item) for item in context["machines"]],
        "operations": [
            ProductionOperation.model_validate(item) for item in context["operations"]
        ],
        "current_schedule": ProductionSchedule.model_validate(
            context["current_schedule"]
        ),
    }


@asynccontextmanager
async def localhost_agent(
    *, latency: float = 0, bad_artifact: bool = False
) -> AsyncIterator:
    seen = set()
    tasks = {}
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"

        async def card(request):
            return JSONResponse(
                {
                    "url": origin + "/rpc",
                    "name": "Simulated test agents",
                    "description": "Loopback fixture wrapping existing mock agents",
                    "version": "1",
                    "protocolVersion": "0.3.0",
                    "preferredTransport": "JSONRPC",
                    "capabilities": {"streaming": False},
                    "defaultInputModes": ["application/json"],
                    "defaultOutputModes": ["application/json"],
                    "skills": [
                        {"id": name, "name": name, "description": name, "tags": []}
                        for name in (ANALYZE, PROPOSE, VALIDATE)
                    ],
                }
            )

        async def rpc(request):
            body = await request.json()
            base = {"jsonrpc": "2.0", "id": body["id"]}
            if latency:
                await asyncio.sleep(latency)
            if body["method"] == "tasks/get":
                return JSONResponse({**base, "result": tasks[body["params"]["id"]]})
            sent = MessageSendParams.model_validate(body["params"]).message
            if sent.message_id in seen:
                return JSONResponse(
                    {**base, "error": {"code": -32602, "message": "Duplicate ID"}}
                )
            seen.add(sent.message_id)
            part = sent.parts[0].root
            assert isinstance(part, DataPart)
            operation, context = part.data["skill"], part.data["input"]
            if operation == PROPOSE:
                message = AgentMessage.model_validate(context["message"])
                assert message.message_id == sent.message_id
                payload = NegotiationRequest.model_validate(message.payload)
                args = json_context(context["context"])
                if message.recipient == AgentType.PLANNING:
                    result = MockPlanningAgent().propose(
                        payload,
                        orders=[
                            ProductionOrder.model_validate(order)
                            for order in context["context"]["orders"]
                        ],
                        **args,
                    )
                else:
                    result = MockResourceAgent().propose(payload, **args)
                kind = (
                    MessageType.COUNTER_PROPOSAL
                    if payload.round_number > 1
                    else MessageType.PROPOSAL
                )
                output = (
                    MessageFactory()
                    .reply(message, kind, result)
                    .model_dump(mode="json")
                )
            elif operation == ANALYZE:
                reading = SensorReading.model_validate(context["reading"])
                output = (
                    MockSupervisionAgent(Severity.CRITICAL)
                    .analyze(reading)
                    .model_dump(mode="json")
                )
            else:
                assert operation == VALIDATE
                accepted = MockResourceAgent().validate_proposal(
                    Proposal.model_validate(context["proposal"]),
                    **json_context(context),
                )
                output = {"accepted": accepted}

            response = {
                "kind": "data",
                "data": {"reply_to": sent.message_id, "output": output},
            }
            if operation != PROPOSE:
                return JSONResponse(
                    {
                        **base,
                        "result": {
                            "kind": "message",
                            "messageId": str(uuid4()),
                            "role": "agent",
                            "parts": [response],
                        },
                    }
                )
            if bad_artifact and message.recipient == AgentType.PLANNING:
                response["data"]["reply_to"] = "stale-envelope"
            task = {"kind": "task", "id": str(uuid4()), "contextId": str(uuid4())}
            tasks[task["id"]] = {
                **task,
                "status": {"state": "completed"},
                "artifacts": [{"artifactId": "reply", "parts": [response]}],
            }
            return JSONResponse(
                {**base, "result": {**task, "status": {"state": "working"}}}
            )

        app = Starlette(
            routes=[
                Route("/.well-known/agent-card.json", card),
                Route("/rpc", rpc, methods=["POST"]),
            ]
        )
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", ws="none"))
        task = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            async with asyncio.timeout(5):
                while not server.started and not task.done():
                    await asyncio.sleep(0.01)
            assert server.started
            yield origin, seen
        finally:
            server.should_exit = True
            await asyncio.wait_for(task, timeout=5)


def mocked_gemini(*, fail=False):
    model = Mock()
    structured = model.with_structured_output.return_value
    structured.ainvoke = AsyncMock(
        return_value=CoordinatorAnalysis(
            summary="Critical event",
            recommended_action=ActionType.STOP_MACHINE,
            consult_planning=True,
            consult_resources=True,
            explanation="Loopback E2E advisory.",
        )
    )
    invoke = model.bind_tools.return_value
    if fail:
        invoke.ainvoke = AsyncMock(side_effect=TimeoutError)
    else:
        invoke.ainvoke = AsyncMock(
            side_effect=[
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "get_machine_status",
                            "args": {"machine_id": "M2"},
                            "id": "m2",
                        }
                    ],
                ),
                AIMessage(content="Industrial context received."),
            ]
        )
    return model


@pytest.mark.anyio
@pytest.mark.parametrize("approve", [True, False])
async def test_distributed_mock_workflow_recovers_approval(tmp_path, approve):
    provider = create_demo_provider()
    path = tmp_path / "run.sqlite3"
    policy = ApprovalPolicy(b"e" * 32, {"operator"}, provider=provider)
    thread = new_thread_id()
    async with localhost_agent() as (url, seen):
        options = dict(
            endpoints=AgentEndpoints(url, url, url),
            mcp_client=IndustrialMCPClient(),
            llm=mocked_gemini(),
            approval_policy=policy,
        )
        async with (
            sqlite_checkpointer(path) as saver,
            open_runtime(
                provider,
                "M2",
                checkpointer=saver,
                **options,
            ) as runtime,
        ):
            pending = await runtime.runner.start(thread, runtime.state)
            assert pending["decision"].status == DecisionStatus.PENDING
            assert pending["decision"].selected_proposal_id
            assert "Loopback E2E advisory" in pending["decision"].explanation
            assert (
                pending["protective_actions"][0].action_type == ActionType.STOP_MACHINE
            )
            assert pending["issues"] == []
            assert len(seen) > 5

        async with (
            sqlite_checkpointer(path) as saver,
            open_runtime(
                provider,
                "M2",
                checkpointer=saver,
                **options,
            ) as runtime,
        ):
            request = ApprovalRequest.model_validate(pending["approval_request"])
            proof = policy.attest(
                request, authenticated_actor="operator", approve=approve
            )
            decision = (await runtime.runner.resume(thread, proof))["decision"]
            gate = ExecutionGate(path, runtime.runner, policy)
            if approve:
                assert decision.status == DecisionStatus.APPROVED
                assert await gate.claim(thread) == decision
            else:
                assert decision.status == DecisionStatus.REJECTED
                with pytest.raises(WorkflowConflict):
                    await gate.claim(thread)


@pytest.mark.anyio
async def test_failed_a2a_artifact_and_gemini_keep_protective_fallback():
    provider = create_demo_provider()
    async with (
        localhost_agent(bad_artifact=True) as (url, _),
        open_runtime(
            provider,
            "M2",
            endpoints=AgentEndpoints(url, url, url),
            mcp_client=IndustrialMCPClient(),
            llm=mocked_gemini(fail=True),
        ) as runtime,
    ):
        result = await runtime.runner.start(new_thread_id(), runtime.state)
    assert result["decision"].actions[0].action_type == ActionType.STOP_MACHINE
    assert result["decision"].requires_human_approval
    assert "fallback" in result["decision"].explanation.lower()
    assert any(issue["stage"] == "planning" for issue in result["issues"])
    assert all(
        proposal.agent == AgentType.RESOURCES for proposal in result["valid_proposals"]
    )


@pytest.mark.anyio
async def test_loopback_timeout_and_unavailable_agent():
    async with localhost_agent(latency=0.2) as (url, _):
        with pytest.raises(
            (TimeoutError, httpx.TimeoutException, A2AClientTimeoutError)
        ):
            await A2AAgentClient(url, timeout=0.05).call(ANALYZE, {})
    with pytest.raises((TimeoutError, A2AClientHTTPError, httpx.ConnectError)):
        await A2AAgentClient(url, timeout=0.2).discover(ANALYZE)


@pytest.mark.anyio
async def test_loopback_rejects_a_duplicate_message_id():
    reading = create_demo_provider().snapshot().sensor_readings[0]
    async with localhost_agent() as (url, seen):
        client = A2AAgentClient(url)
        message_id = str(uuid4())
        data = {"reading": reading.model_dump(mode="json")}
        await client.call(ANALYZE, data, message_id=message_id)
        with pytest.raises(A2AClientJSONRPCError):
            await client.call(ANALYZE, data, message_id=message_id)
        assert seen == {message_id}


@pytest.mark.anyio
async def test_unavailable_mcp_keeps_simulated_protection():
    provider = create_demo_provider()
    model = mocked_gemini()
    async with localhost_agent() as (a2a, _):
        with socket.socket() as unavailable:
            unavailable.bind(("127.0.0.1", 0))
            port = unavailable.getsockname()[1]
            client = IndustrialMCPClient(
                f"http://127.0.0.1:{port}/mcp", request_timeout=0.2
            )
            async with open_runtime(
                provider,
                "M2",
                endpoints=AgentEndpoints(a2a, a2a, a2a),
                mcp_client=client,
                llm=model,
            ) as runtime:
                result = await runtime.runner.start(new_thread_id(), runtime.state)
    assert "fallback" in result["decision"].explanation.lower()
    assert result["protective_actions"][0].action_type == ActionType.STOP_MACHINE
    model.bind_tools.assert_not_called()


@pytest.mark.skip(
    reason="Team-owned real agents, endpoints and authoritative context are pending."
)
def test_real_agent_workflow_pending():
    """Reserved for the team integration with authoritative context."""
