from integrations.mcp.client import IndustrialMCPClient


def main():
    client = IndustrialMCPClient()

    print("=== MCP AVAILABLE TOOLS ===")

    tools = client.list_tools_sync()

    for tool in tools:
        print(f"- {tool.name}")
        print(f"  Description: {tool.description}")

    print("\n=== MACHINE STATUS ===")

    result = client.call_tool_sync(
        "get_machine_status",
        {"machine_id": "M2"},
    )

    print(result.model_dump_json(indent=2))

    print("\n=== COMPATIBLE MACHINES ===")

    result = client.call_tool_sync(
        "get_compatible_machines",
        {"operation_type": "machining"},
    )

    print(result.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
