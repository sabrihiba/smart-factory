import asyncio
import sys
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from math import isfinite
from typing import TypeVar

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import McpError
from mcp.types import CONNECTION_CLOSED, CallToolResult, PaginatedRequestParams, Tool

from integrations.mcp.tool_contracts import parse_result, validate_arguments
from shared.config import BASE_DIR
from shared.enums import Severity

Result = TypeVar("Result")


class IndustrialMCPClient:
    def __init__(
        self,
        url: str | None = None,
        *,
        request_timeout: float = 10.0,
        demo_severity: Severity = Severity.CRITICAL,
    ):
        if not isfinite(request_timeout) or request_timeout <= 0:
            raise ValueError("request_timeout must be finite and positive.")
        if url is not None:
            endpoint = httpx.URL(url)
            if endpoint.scheme not in {"http", "https"} or not endpoint.host:
                raise ValueError("Provide an absolute HTTP or HTTPS MCP endpoint.")
        self.url = url
        self.request_timeout = request_timeout
        self.server_parameters = StdioServerParameters(
            command=sys.executable,
            args=["-m", "integrations.mcp.server", "--severity", demo_severity.value],
            cwd=str(BASE_DIR),
        )

    @asynccontextmanager
    async def session(self) -> AsyncIterator["IndustrialMCPSession"]:
        """Reuse one initialized session for the calling task's related operations."""
        connection = IndustrialMCPSession(self)
        try:
            yield connection
        finally:
            await connection.aclose()

    @asynccontextmanager
    async def _streams(self):
        if self.url is None:
            async with stdio_client(self.server_parameters) as streams:
                yield streams
        else:
            async with (
                httpx.AsyncClient(
                    timeout=self.request_timeout, trust_env=False
                ) as http,
                streamable_http_client(self.url, http_client=http) as (read, write, _),
            ):
                yield read, write

    async def list_tools(self) -> list[Tool]:
        async with self.session() as session:
            return await session.list_tools()

    async def call_tool(self, name: str, arguments: dict) -> CallToolResult:
        async with self.session() as session:
            return await session.call_tool(name, arguments)

    def list_tools_sync(self) -> list[Tool]:
        return asyncio.run(self.list_tools())

    def call_tool_sync(self, name: str, arguments: dict) -> CallToolResult:
        return asyncio.run(self.call_tool(name, arguments))


class IndustrialMCPSession:
    """Own SDK transport contexts on the task that opens and closes them."""

    def __init__(self, client: IndustrialMCPClient):
        self._client = client
        self._owner = asyncio.current_task()
        self._resources = AsyncExitStack()
        self._session: ClientSession | None = None
        self._closed = False

    async def list_tools(self) -> list[Tool]:
        async def list_pages(session: ClientSession) -> list[Tool]:
            tools = []
            cursor = None
            seen_cursors = set()
            while True:
                params = PaginatedRequestParams(cursor=cursor) if cursor else None
                page = await session.list_tools(params=params)
                tools.extend(page.tools)
                cursor = page.nextCursor
                if cursor is None:
                    return tools
                if cursor in seen_cursors:
                    raise RuntimeError("Repeated MCP tool discovery cursor.")
                seen_cursors.add(cursor)

        return await self._request(list_pages)

    async def call_tool(self, name: str, arguments: dict) -> CallToolResult:
        validated = validate_arguments(name, arguments)

        async def call(session: ClientSession) -> CallToolResult:
            return await session.call_tool(name, arguments=validated)

        result = await self._request(call)
        parse_result(name, result, validated)
        return result

    async def _open(self) -> ClientSession:
        if self._session is None:
            try:
                read, write = await self._resources.enter_async_context(
                    self._client._streams()
                )
                session = await self._resources.enter_async_context(
                    ClientSession(read, write)
                )
                await session.initialize()
            except BaseException:
                await self._reset()
                raise
            self._session = session
        return self._session

    async def _reset(self) -> None:
        self._session = None
        await self._resources.aclose()

    async def _request(
        self,
        operation: Callable[[ClientSession], Awaitable[Result]],
    ) -> Result:
        if self._closed or asyncio.current_task() is not self._owner:
            raise RuntimeError("Use the MCP session within its owning task and scope.")

        for attempt in range(2):
            try:
                async with asyncio.timeout(self._client.request_timeout):
                    session = await self._open()
                    return await operation(session)
            except McpError as exc:
                lost = (
                    exc.error.code == CONNECTION_CLOSED
                    and exc.error.message == "Connection closed"
                ) or (
                    exc.error.code == 32600
                    and exc.error.message == "Session terminated"
                )
                if not lost:
                    raise
                await self._reset()
                if attempt == 1:
                    raise
            except (TimeoutError, asyncio.CancelledError):
                await self._reset()
                raise
        raise AssertionError("Unreachable MCP retry state.")

    async def aclose(self) -> None:
        if asyncio.current_task() is not self._owner:
            raise RuntimeError("Close the MCP session in its owning task.")
        self._closed = True
        await self._reset()
