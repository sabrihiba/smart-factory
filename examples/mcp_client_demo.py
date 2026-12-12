import argparse
import asyncio

from integrations.mcp.client import IndustrialMCPClient, IndustrialMCPSession


async def main():
    parser = argparse.ArgumentParser(description="Read industrial data over MCP.")
    parser.add_argument(
        "--url", help="Connect to a running Streamable HTTP MCP endpoint."
    )
    parser.add_argument("--timeout", type=float, default=10.0)
    args = parser.parse_args()
    client = IndustrialMCPClient(url=args.url, request_timeout=args.timeout)
    async with client.session() as session:
        await show_context(session)


async def show_context(session: IndustrialMCPSession) -> None:

    print("=== MCP AVAILABLE TOOLS ===")

    tools = await session.list_tools()

    for tool in tools:
        print(f"- {tool.name}")
        print(f"  Description: {tool.description}")

    print("\n=== MACHINE STATUS ===")

    result = await session.call_tool(
        "get_machine_status",
        {"machine_id": "M2"},
    )

    print(result.model_dump_json(indent=2))

    print("\n=== COMPATIBLE MACHINES ===")

    result = await session.call_tool(
        "get_compatible_machines",
        {"operation_type": "machining"},
    )

    print(result.model_dump_json(indent=2))


if __name__ == "__main__":
    asyncio.run(main())
