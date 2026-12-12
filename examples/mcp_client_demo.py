import asyncio

from integrations.mcp.client import IndustrialMCPClient


async def main():
    client = IndustrialMCPClient()

    print("=== MCP AVAILABLE TOOLS ===")

    tools = await client.list_tools()

    for tool in tools:
        print(f"- {tool.name}")
        print(f"  Description: {tool.description}")

    print("\n=== MACHINE STATUS ===")

    result = await client.call_tool(
        "get_machine_status",
        {"machine_id": "M2"},
    )

    print(result.model_dump_json(indent=2))

    print("\n=== COMPATIBLE MACHINES ===")

    result = await client.call_tool(
        "get_compatible_machines",
        {"operation_type": "machining"},
    )

    print(result.model_dump_json(indent=2))


if __name__ == "__main__":
    asyncio.run(main())
