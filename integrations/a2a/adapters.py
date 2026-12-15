from pydantic import BaseModel, StrictBool, TypeAdapter

from integrations.a2a.client import A2AAgentClient
from shared.enums import AgentType
from shared.schemas import AgentMessage, AnomalyAlert, SensorReading

ANALYZE = "analyze-reading"
PROPOSE = "propose-adaptation"
VALIDATE = "validate-proposal"


class RemoteSupervisionAgent:
    def __init__(self, client: A2AAgentClient):
        self.client = client

    async def analyze(self, reading: SensorReading) -> AnomalyAlert:
        result = await self.client.call(
            ANALYZE, {"reading": reading.model_dump(mode="json")}
        )
        return AnomalyAlert.model_validate(result)


def _json(value):
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    return [_json(item) for item in value] if isinstance(value, list) else value


class RemotePlanningAgent:
    def __init__(self, client: A2AAgentClient, role: AgentType = AgentType.PLANNING):
        self.client = client
        self.role = role

    async def propose_message(self, message: AgentMessage, **context) -> AgentMessage:
        if message.recipient != self.role:
            raise ValueError("Request addresses the wrong agent.")
        result = await self.client.call(
            PROPOSE,
            {
                "message": message.model_dump(mode="json"),
                "context": _json_context(context),
            },
            message_id=message.message_id,
        )
        required = {"message_id", "correlation_id", "reply_to", "timestamp"}
        if required - result.keys():
            raise ValueError("Remote envelope omitted traceability fields.")
        return AgentMessage.model_validate(result)


def _json_context(context: dict) -> dict:
    return {key: _json(value) for key, value in context.items()}


class RemoteResourceAgent(RemotePlanningAgent):
    def __init__(self, client: A2AAgentClient):
        super().__init__(client, AgentType.RESOURCES)

    async def validate_proposal(self, **context) -> bool:
        result = await self.client.call(VALIDATE, _json_context(context))
        return TypeAdapter(StrictBool).validate_python(result.get("accepted"))
