import asyncio
import json
from math import isfinite
from uuid import uuid4

import httpx
from a2a.client import A2ACardResolver
from a2a.client.transports.jsonrpc import JsonRpcTransport
from a2a.types import (
    AgentCard,
    DataPart,
    Message,
    MessageSendConfiguration,
    MessageSendParams,
    Part,
    Role,
    Task,
    TaskQueryParams,
    TaskState,
)

LOOPBACK = {"localhost", "127.0.0.1", "::1"}


def _origin(url: httpx.URL) -> tuple:
    return url.scheme, url.host, url.port


class RemoteAgentError(ValueError):
    """Remote agent failed to provide the expected business result."""


async def _check_rpc_reply(response: httpx.Response) -> None:
    if response.request.method != "POST" or not response.is_success:
        return
    await response.aread()
    sent = json.loads(response.request.content)
    reply = response.json()
    if not isinstance(reply, dict) or reply.get("id") != sent["id"]:
        raise RemoteAgentError("JSON-RPC reply identifier does not match the request.")


class A2AAgentClient:
    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = 15,
        poll_interval: float = 0.1,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        origin = httpx.URL(base_url)
        if (
            not origin.host
            or origin.userinfo
            or origin.query
            or origin.fragment
            or origin.scheme not in {"http", "https"}
            or origin.scheme == "http"
            and origin.host not in LOOPBACK
        ):
            raise ValueError("Use an explicit HTTPS or local HTTP agent URL.")
        if not all(isfinite(item) and item > 0 for item in (timeout, poll_interval)):
            raise ValueError("A2A timeouts and intervals must be positive and finite.")
        self.base_url = origin
        self.timeout = timeout
        self.poll_interval = poll_interval
        self.transport = transport

    async def _discover(self, http: httpx.AsyncClient, skill: str) -> AgentCard:
        card = await A2ACardResolver(http, str(self.base_url)).get_agent_card()
        endpoint = httpx.URL(card.url)
        selected = next((item for item in card.skills if item.id == skill), None)
        if (
            _origin(endpoint) != _origin(self.base_url)
            or endpoint.userinfo
            or endpoint.fragment
            or card.preferred_transport != "JSONRPC"
            or not card.protocol_version.startswith("0.3.")
            or selected is None
        ):
            raise RemoteAgentError("Unexpected agent endpoint, protocol, or skill.")
        if "application/json" not in (
            selected.input_modes or card.default_input_modes
        ) or "application/json" not in (
            selected.output_modes or card.default_output_modes
        ):
            raise RemoteAgentError(
                "A2A skill does not advertise structured JSON modes."
            )
        return card

    async def discover(self, skill: str) -> AgentCard:
        async with (
            asyncio.timeout(self.timeout),
            httpx.AsyncClient(
                timeout=self.timeout,
                trust_env=False,
                transport=self.transport,
                event_hooks={"response": [_check_rpc_reply]},
            ) as http,
        ):
            return await self._discover(http, skill)

    async def call(
        self, skill: str, data: dict, *, message_id: str | None = None
    ) -> dict:
        identifier = message_id or str(uuid4())
        async with (
            asyncio.timeout(self.timeout),
            httpx.AsyncClient(
                timeout=self.timeout,
                trust_env=False,
                transport=self.transport,
                event_hooks={"response": [_check_rpc_reply]},
            ) as http,
        ):
            card = await self._discover(http, skill)
            client = JsonRpcTransport(httpx_client=http, agent_card=card)
            result = await client.send_message(
                MessageSendParams(
                    message=Message(
                        message_id=identifier,
                        role=Role.user,
                        parts=[
                            Part(root=DataPart(data={"skill": skill, "input": data}))
                        ],
                    ),
                    configuration=MessageSendConfiguration(
                        blocking=False, accepted_output_modes=["application/json"]
                    ),
                )
            )
            if isinstance(result, Task):
                task_id, context_id = result.id, result.context_id
                while result.status.state in {TaskState.submitted, TaskState.working}:
                    await asyncio.sleep(self.poll_interval)
                    result = await client.get_task(TaskQueryParams(id=task_id))
                    if result.id != task_id or result.context_id != context_id:
                        raise RemoteAgentError("A2A task identity changed.")
                if result.status.state != TaskState.completed:
                    raise RemoteAgentError(
                        f"A2A task ended in {result.status.state.value}."
                    )
                parts = [
                    part
                    for artifact in result.artifacts or []
                    for part in artifact.parts
                ]
            else:
                if result.role != Role.agent:
                    raise RemoteAgentError("Expected an agent reply.")
                parts = result.parts
            if len(parts) != 1 or not isinstance(parts[0].root, DataPart):
                raise RemoteAgentError("Expected one structured A2A response.")
            response = parts[0].root.data
            if response.get("reply_to") != identifier or not isinstance(
                response.get("output"), dict
            ):
                raise RemoteAgentError("Uncorrelated or invalid A2A output.")
            return response["output"]
