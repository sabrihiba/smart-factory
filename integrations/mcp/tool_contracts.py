import json
from dataclasses import dataclass
from typing import Annotated, Any, Literal

from mcp.types import CallToolResult, TextContent
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from agents.coordinator.industrial_context import ContextConsistencyError, ContextStamp
from shared.schemas import Machine, ProductionSchedule, SensorReading

CONTEXT_METADATA_KEY = "smart_factory_context"
ToolArgument = Annotated[str, Field(strict=True, min_length=1, pattern=r"\S")]


class NoArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MachineArguments(NoArguments):
    machine_id: ToolArgument


class OperationArguments(NoArguments):
    operation_type: ToolArgument


class MachineNotFound(BaseModel):
    error: Literal["Machine not found."]
    machine_id: ToolArgument


@dataclass(frozen=True)
class ToolContract:
    description: str
    arguments: type[NoArguments]
    result: TypeAdapter[Any]
    returns_list: bool = False


TOOL_CONTRACTS = {
    "get_machine_status": ToolContract(
        "Retrieve the operational status of a machine.",
        MachineArguments,
        TypeAdapter(Machine | MachineNotFound),
    ),
    "get_sensor_readings": ToolContract(
        "Retrieve sensor readings for a machine.",
        MachineArguments,
        TypeAdapter(list[SensorReading]),
        returns_list=True,
    ),
    "get_available_machines": ToolContract(
        "Retrieve available non-critical machines.",
        NoArguments,
        TypeAdapter(list[Machine]),
        returns_list=True,
    ),
    "get_compatible_machines": ToolContract(
        "Retrieve available machines compatible with an operation.",
        OperationArguments,
        TypeAdapter(list[Machine]),
        returns_list=True,
    ),
    "get_current_schedule": ToolContract(
        "Retrieve the current production schedule.",
        NoArguments,
        TypeAdapter(ProductionSchedule),
    ),
}


def _contract(name: str) -> ToolContract:
    if name not in TOOL_CONTRACTS:
        raise ValueError("Tool is not allowed.")
    return TOOL_CONTRACTS[name]


def tool_definition(name: str) -> dict:
    """Provide trusted metadata to Gemini for a tool advertised by MCP."""
    contract = _contract(name)
    return {
        "name": name,
        "description": contract.description,
        "parameters": contract.arguments.model_json_schema(),
    }


def validate_arguments(name: str, arguments: dict) -> dict:
    return _contract(name).arguments.model_validate(arguments).model_dump()


def _validate_data(name: str, data: object) -> dict | list:
    adapter = _contract(name).result
    parsed = adapter.validate_json(json.dumps(data, allow_nan=False), strict=True)
    return adapter.dump_python(parsed, mode="json")


def make_result(name: str, data: object, stamp: ContextStamp) -> CallToolResult:
    payload = _validate_data(name, data)
    return CallToolResult(
        content=[TextContent(type="text", text=json.dumps(payload))],
        structuredContent={"result": payload} if isinstance(payload, list) else payload,
        _meta={CONTEXT_METADATA_KEY: stamp.model_dump(mode="json")},
    )


def parse_result(
    name: str,
    result: CallToolResult,
    arguments: dict,
) -> dict | list:
    contract = _contract(name)
    if result.isError:
        raise RuntimeError(f"MCP tool failed: {name}")
    data = result.structuredContent
    if data is not None and contract.returns_list:
        data = data.get("result")
    elif data is None and len(result.content) == 1:
        block = result.content[0]
        if isinstance(block, TextContent):
            data = json.loads(block.text)

    payload = _validate_data(name, data)
    if (
        name == "get_machine_status"
        and payload["machine_id"] != arguments["machine_id"]
    ):
        raise ValueError("Unexpected machine in MCP tool result.")
    if name == "get_sensor_readings" and any(
        reading["machine_id"] != arguments["machine_id"] for reading in payload
    ):
        raise ValueError("Unexpected machine in MCP sensor readings.")
    return payload


def result_stamp(result: CallToolResult) -> ContextStamp:
    try:
        return ContextStamp.model_validate(
            (result.meta or {}).get(CONTEXT_METADATA_KEY)
        )
    except ValueError as exc:
        raise ContextConsistencyError(
            "Missing or invalid MCP context metadata."
        ) from exc
