import argparse

from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolResult, ToolAnnotations

from agents.coordinator.industrial_context import (
    IndustrialContext,
    IndustrialContextProvider,
    IndustrialSnapshot,
    InMemoryContextProvider,
)
from agents.coordinator.tools import create_industrial_tools
from integrations.mcp.demo_context import create_demo_provider
from integrations.mcp.tool_contracts import (
    TOOL_CONTRACTS,
    ToolArgument,
    make_result,
    validate_arguments,
)
from shared.enums import Severity


def create_mcp_server(
    context: IndustrialContextProvider | IndustrialContext,
    *,
    port: int = 8002,
) -> FastMCP:
    provider = context
    if isinstance(context, IndustrialContext):
        provider = InMemoryContextProvider(
            IndustrialSnapshot(
                machines=context.machines,
                sensor_readings=context.sensor_readings,
                current_schedule=context.current_schedule,
                orders=[],
                operations=[],
            )
        )

    mcp = FastMCP("smart-factory", host="127.0.0.1", port=port, json_response=True)
    read_only = ToolAnnotations(
        readOnlyHint=True, destructiveHint=False, openWorldHint=False
    )

    def execute(name: str, arguments: dict) -> CallToolResult:
        validated = validate_arguments(name, arguments)
        snapshot = provider.snapshot()
        tools = create_industrial_tools(snapshot.tool_context())
        tool = next(tool for tool in tools if tool.name == name)
        return make_result(name, tool.invoke(validated), snapshot.stamp)

    @mcp.tool(
        description=TOOL_CONTRACTS["get_machine_status"].description,
        annotations=read_only,
    )
    def get_machine_status(machine_id: ToolArgument) -> CallToolResult:
        return execute("get_machine_status", {"machine_id": machine_id})

    @mcp.tool(
        description=TOOL_CONTRACTS["get_sensor_readings"].description,
        annotations=read_only,
    )
    def get_sensor_readings(machine_id: ToolArgument) -> CallToolResult:
        return execute("get_sensor_readings", {"machine_id": machine_id})

    @mcp.tool(
        description=TOOL_CONTRACTS["get_available_machines"].description,
        annotations=read_only,
    )
    def get_available_machines() -> CallToolResult:
        return execute("get_available_machines", {})

    @mcp.tool(
        description=TOOL_CONTRACTS["get_compatible_machines"].description,
        annotations=read_only,
    )
    def get_compatible_machines(operation_type: ToolArgument) -> CallToolResult:
        return execute("get_compatible_machines", {"operation_type": operation_type})

    @mcp.tool(
        description=TOOL_CONTRACTS["get_current_schedule"].description,
        annotations=read_only,
    )
    def get_current_schedule() -> CallToolResult:
        return execute("get_current_schedule", {})

    return mcp


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Smart Factory MCP server.")
    parser.add_argument(
        "--transport", choices=("stdio", "streamable-http"), default="stdio"
    )
    parser.add_argument(
        "--port", type=int, default=8002, help="Local Streamable HTTP port."
    )
    parser.add_argument(
        "--severity",
        choices=[severity.value for severity in Severity],
        default="critical",
    )
    args = parser.parse_args()
    provider = create_demo_provider(Severity(args.severity))
    create_mcp_server(provider, port=args.port).run(transport=args.transport)


if __name__ == "__main__":
    main()
