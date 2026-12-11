from mcp.server.fastmcp import FastMCP

from agents.coordinator.industrial_context import IndustrialContext
from agents.coordinator.tools import create_industrial_tools
from integrations.mcp.demo_context import create_demo_context


def create_mcp_server(
    context: IndustrialContext,
) -> FastMCP:

    mcp = FastMCP("smart-factory")

    industrial_tools = {tool.name: tool for tool in create_industrial_tools(context)}

    @mcp.tool()
    def get_machine_status(machine_id: str) -> dict:
        """Retrieve the operational status of a machine."""

        return industrial_tools["get_machine_status"].invoke({"machine_id": machine_id})

    @mcp.tool()
    def get_sensor_readings(machine_id: str) -> list[dict]:
        """Retrieve sensor readings for a machine."""

        return industrial_tools["get_sensor_readings"].invoke(
            {"machine_id": machine_id}
        )

    @mcp.tool()
    def get_available_machines() -> list[dict]:
        """Retrieve available non-critical machines."""

        return industrial_tools["get_available_machines"].invoke({})

    @mcp.tool()
    def get_compatible_machines(
        operation_type: str,
    ) -> list[dict]:
        """Retrieve available machines compatible with an operation."""

        return industrial_tools["get_compatible_machines"].invoke(
            {"operation_type": operation_type}
        )

    @mcp.tool()
    def get_current_schedule() -> dict:
        """Retrieve the current production schedule."""

        return industrial_tools["get_current_schedule"].invoke({})

    return mcp


def main():
    context = create_demo_context()

    server = create_mcp_server(context)

    server.run(transport="stdio")


if __name__ == "__main__":
    main()
