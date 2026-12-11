import asyncio
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from shared.config import BASE_DIR


class IndustrialMCPClient:
    def __init__(self):
        self.server_parameters = StdioServerParameters(
            command=sys.executable,
            args=[
                "-m",
                "integrations.mcp.server",
            ],
            cwd=str(BASE_DIR),
        )

    async def list_tools(self):

        async with stdio_client(self.server_parameters) as (read, write):
            async with ClientSession(
                read,
                write,
            ) as session:
                await session.initialize()

                result = await session.list_tools()

                return result.tools

    async def call_tool(
        self,
        name: str,
        arguments: dict,
    ):

        async with stdio_client(self.server_parameters) as (read, write):
            async with ClientSession(
                read,
                write,
            ) as session:
                await session.initialize()

                result = await session.call_tool(
                    name,
                    arguments=arguments,
                )

                if result.isError:
                    raise RuntimeError(f"MCP tool failed: {name}")

                return result

    def list_tools_sync(self):
        return asyncio.run(self.list_tools())

    def call_tool_sync(
        self,
        name: str,
        arguments: dict,
    ):
        return asyncio.run(self.call_tool(name, arguments))
