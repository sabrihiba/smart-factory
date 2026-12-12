import asyncio
import socket
from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import ListToolsResult
from pydantic import ValidationError

from examples.langgraph_demo import create_initial_state
from integrations.mcp import client as client_module
from integrations.mcp.client import IndustrialMCPClient
from integrations.mcp.demo_context import create_demo_provider
from integrations.mcp.server import create_mcp_server
from integrations.mcp.tool_contracts import result_stamp
from shared.enums import Severity


@dataclass
class Endpoint:
    url: str
    requests: list[tuple[str, str | None]]


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def provider():
    return create_demo_provider(Severity.WARNING)


@pytest.fixture
async def endpoint(provider, anyio_backend):
    requests = []
    app = create_mcp_server(provider).streamable_http_app()

    async def observed_app(scope, receive, send):
        if scope["type"] == "http":
            session_id = dict(scope["headers"]).get(b"mcp-session-id")
            requests.append(
                (scope["method"], session_id.decode() if session_id else None)
            )
        await app(scope, receive, send)

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(observed_app, log_level="error", lifespan="on", ws="none")
        )
        task = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            async with asyncio.timeout(5):
                while not server.started and not task.done():
                    await asyncio.sleep(0.01)
            assert server.started
            yield Endpoint(f"http://127.0.0.1:{port}/mcp", requests)
        finally:
            server.should_exit = True
            await asyncio.wait_for(task, timeout=5)


@pytest.mark.anyio
async def test_http_session_reuses_connection_and_matches_graph_context(
    endpoint, provider
):
    snapshot = provider.snapshot()
    state = create_initial_state(snapshot=snapshot)
    client = IndustrialMCPClient(endpoint.url)
    async with client.session() as session:
        tools = await session.list_tools()
        status = await session.call_tool("get_machine_status", {"machine_id": "M2"})
        readings = await session.call_tool("get_sensor_readings", {"machine_id": "M2"})
        schedule = await session.call_tool("get_current_schedule", {})

        assert len(tools) == 5
        assert all(tool.annotations.readOnlyHint for tool in tools)
        assert status.structuredContent == state["machines"][1].model_dump(mode="json")
        assert readings.structuredContent == {
            "result": [state["sensor_reading"].model_dump(mode="json")],
        }
        assert schedule.structuredContent == state["current_schedule"].model_dump(
            mode="json"
        )
        assert all(
            result_stamp(item) == snapshot.stamp
            for item in (status, readings, schedule)
        )
        posts = [
            session_id for method, session_id in endpoint.requests if method == "POST"
        ]
        assert posts.count(None) == 1
        assert len(set(posts[1:])) == 1

    assert ("DELETE", posts[1]) in endpoint.requests
    with pytest.raises(RuntimeError, match="owning task and scope"):
        await session.list_tools()


@pytest.mark.anyio
async def test_expired_http_session_reinitializes_once(endpoint):
    async with IndustrialMCPClient(endpoint.url).session() as session:
        await session.list_tools()
        expired_id = next(
            key for method, key in endpoint.requests if method == "POST" and key
        )
        async with httpx.AsyncClient(trust_env=False) as http:
            response = await http.delete(
                endpoint.url, headers={"MCP-Session-Id": expired_id}
            )
            response.raise_for_status()

        result = await session.call_tool("get_current_schedule", {})
        assert result.structuredContent["schedule_id"] == "SCH-001"

    posts = [key for method, key in endpoint.requests if method == "POST"]
    assert posts.count(None) == 2
    assert len(set(posts) - {None}) == 2


@pytest.mark.anyio
async def test_http_session_closes_on_cancellation(endpoint):
    initialized = asyncio.Event()

    async def operation():
        async with IndustrialMCPClient(endpoint.url).session() as session:
            await session.list_tools()
            initialized.set()
            await asyncio.Future()

    task = asyncio.create_task(operation())
    try:
        await asyncio.wait_for(initialized.wait(), timeout=5)
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    assert any(method == "DELETE" and key for method, key in endpoint.requests)


@pytest.mark.anyio
async def test_stdio_reuses_one_server_process(monkeypatch):
    stdio_client = client_module.stdio_client
    started = []

    def record_spawn(parameters):
        started.append(parameters)
        return stdio_client(parameters)

    monkeypatch.setattr(client_module, "stdio_client", record_spawn)

    async with IndustrialMCPClient().session() as session:
        await session.list_tools()
        await session.call_tool("get_current_schedule", {})
        await session.call_tool("get_available_machines", {})

    assert len(started) == 1


@pytest.mark.anyio
async def test_client_rejects_unauthorized_tools_and_invalid_arguments(endpoint):
    async with IndustrialMCPClient(endpoint.url).session() as session:
        with pytest.raises(ValueError, match="not allowed"):
            await session.call_tool("delete_machine", {"machine_id": "M2"})
        with pytest.raises(ValidationError):
            await session.call_tool("get_machine_status", {"machine_id": 2})
        with pytest.raises(ValidationError):
            await session.call_tool("get_current_schedule", {"ignored": True})

    assert endpoint.requests == []


@pytest.mark.anyio
async def test_server_rejects_invalid_arguments_from_an_external_client(endpoint):
    async with streamable_http_client(endpoint.url) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            missing = await session.call_tool("get_machine_status", {})
            blank = await session.call_tool("get_machine_status", {"machine_id": " "})
            unauthorized = await session.call_tool(
                "delete_machine", {"machine_id": "M2"}
            )
    assert missing.isError and blank.isError and unauthorized.isError


@pytest.mark.anyio
async def test_timeout_closes_connection_and_next_request_opens_another(monkeypatch):
    closed = []

    @asynccontextmanager
    async def streams(client):
        try:
            yield None, None
        finally:
            closed.append(True)

    class TestSession:
        def __init__(self, read, write):
            self.should_stall = not closed

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc_info):
            pass

        async def initialize(self):
            if self.should_stall:
                await asyncio.Future()

        async def list_tools(self, *, params):
            return ListToolsResult(tools=[])

    monkeypatch.setattr(IndustrialMCPClient, "_streams", streams)
    monkeypatch.setattr(client_module, "ClientSession", TestSession)

    async with IndustrialMCPClient(request_timeout=0.05).session() as session:
        with pytest.raises(TimeoutError):
            await session.list_tools()
        assert closed == [True]
        assert await session.list_tools() == []
    assert closed == [True, True]


@pytest.mark.anyio
async def test_unavailable_server_fails_within_configured_budget():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        client = IndustrialMCPClient(
            f"http://127.0.0.1:{port}/mcp", request_timeout=0.2
        )
        async with asyncio.timeout(5):
            with pytest.raises((TimeoutError, ConnectionError)):
                await client.list_tools()
