import json

import httpx
import pytest

from agents.coordinator.reactive_agent import ReactiveCoordinatorAgent
from agents.mocks import MockPlanningAgent, MockResourceAgent, MockSupervisionAgent
from communication import MessageFactory
from examples.langgraph_demo import create_initial_state
from integrations.a2a.adapters import PROPOSE, RemotePlanningAgent
from integrations.a2a.client import A2AAgentClient, RemoteAgentError
from orchestration.graph import create_industrial_graph
from shared.enums import AgentType, MessageType, Severity
from shared.schemas import AgentMessage, NegotiationRequest

BASE = "http://127.0.0.1:8070"


@pytest.fixture
def anyio_backend():
    return "asyncio"


def card(url=BASE, skill=PROPOSE):
    return {
        "url": url,
        "name": "Mock planning",
        "description": "Local test agent",
        "version": "1",
        "protocolVersion": "0.3.0",
        "preferredTransport": "JSONRPC",
        "capabilities": {"streaming": False},
        "defaultInputModes": ["application/json"],
        "defaultOutputModes": ["application/json"],
        "skills": [{"id": skill, "name": skill, "description": skill, "tags": []}],
    }


@pytest.mark.anyio
async def test_a2a_task_and_artifact_in_langgraph():
    methods = []
    artifacts = []

    async def server(request):
        if request.method == "GET":
            assert request.url.path == "/.well-known/agent-card.json"
            return httpx.Response(200, json=card())
        body = json.loads(request.content)
        methods.append(body["method"])
        if body["method"] == "message/send":
            wire = body["params"]["message"]
            data = wire["parts"][0]["data"]["input"]
            envelope = AgentMessage.model_validate(data["message"])
            assert wire["messageId"] == envelope.message_id
            state = create_initial_state()
            proposal = MockPlanningAgent().propose(
                NegotiationRequest.model_validate(envelope.payload),
                state["orders"],
                state["operations"],
                state["machines"],
                state["current_schedule"],
            )
            reply = MessageFactory().reply(envelope, MessageType.PROPOSAL, proposal)
            artifacts.append(
                {
                    "artifactId": "result",
                    "parts": [
                        {
                            "kind": "data",
                            "data": {
                                "reply_to": wire["messageId"],
                                "output": reply.model_dump(mode="json"),
                            },
                        }
                    ],
                }
            )
            result = {
                "kind": "task",
                "id": "task-1",
                "contextId": "ctx-1",
                "status": {"state": "working"},
            }
        else:
            assert body["params"]["id"] == "task-1"
            result = {
                "kind": "task",
                "id": "task-1",
                "contextId": "ctx-1",
                "status": {"state": "completed"},
                "artifacts": artifacts,
            }
        return httpx.Response(
            200, json={"jsonrpc": "2.0", "id": body["id"], "result": result}
        )

    graph = create_industrial_graph(
        MockSupervisionAgent(Severity.CRITICAL),
        ReactiveCoordinatorAgent(),
        RemotePlanningAgent(
            A2AAgentClient(BASE, transport=httpx.MockTransport(server))
        ),
        MockResourceAgent(),
    )
    output = await graph.ainvoke(create_initial_state())
    assert methods == ["message/send", "tasks/get"]
    assert output["issues"] == []
    assert output["valid_proposals"][0].agent == AgentType.PLANNING


@pytest.mark.anyio
@pytest.mark.parametrize(
    "wrong_card", [card(url="https://example.com"), card(skill="other")]
)
async def test_reject_unexpected_endpoint_and_skill(wrong_card):
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json=wrong_card))
    with pytest.raises(RemoteAgentError):
        await A2AAgentClient(BASE, transport=transport).discover(PROPOSE)


@pytest.mark.anyio
async def test_reject_wrong_json_rpc_response_id():
    def server(request):
        if request.method == "GET":
            return httpx.Response(200, json=card())
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": "unrelated"})

    client = A2AAgentClient(BASE, transport=httpx.MockTransport(server))
    with pytest.raises(RemoteAgentError, match="JSON-RPC reply identifier"):
        await client.call(PROPOSE, {})
