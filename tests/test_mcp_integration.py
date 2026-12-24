import json

from integrations.mcp.client import IndustrialMCPClient


def test_mcp_tool_discovery():

    client = IndustrialMCPClient()

    tools = client.list_tools_sync()

    names = {tool.name for tool in tools}

    assert names == {
        "get_machine_status",
        "get_sensor_readings",
        "get_available_machines",
        "get_compatible_machines",
        "get_current_schedule",
    }


def test_mcp_machine_status():

    client = IndustrialMCPClient()

    result = client.call_tool_sync(
        "get_machine_status",
        {"machine_id": "M2"},
    )

    assert not result.isError

    data = result.structuredContent

    if data is None:
        data = json.loads(result.content[0].text)

    assert data["machine_id"] == "M2"
    assert data["severity"] == "critical"


def test_mcp_compatible_machines():

    client = IndustrialMCPClient()

    result = client.call_tool_sync(
        "get_compatible_machines",
        {"operation_type": "machining"},
    )

    assert not result.isError

    content = result.model_dump_json()

    assert "M3" in content
    assert "M2" not in content


def test_mcp_unknown_machine():

    client = IndustrialMCPClient()

    result = client.call_tool_sync(
        "get_machine_status",
        {"machine_id": "UNKNOWN"},
    )

    assert "Machine not found" in result.model_dump_json()
