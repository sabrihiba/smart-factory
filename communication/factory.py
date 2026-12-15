from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from pydantic import BaseModel

from shared.enums import AgentType, MessageType
from shared.schemas import AgentMessage

Payload = BaseModel | Mapping[str, Any]


class MessageFactory:
    """Build independent envelopes with the identifiers of their conversation."""

    @staticmethod
    def create(
        message_type: MessageType,
        payload: Payload,
        *,
        sender: AgentType,
        recipient: AgentType,
        correlation_id: str | None = None,
        reply_to: str | None = None,
    ) -> AgentMessage:
        if isinstance(payload, BaseModel):
            data = payload.model_dump(mode="json")
        elif isinstance(payload, Mapping):
            data = deepcopy(dict(payload))
        else:
            raise TypeError("Message payload must be a model or a mapping.")
        identifiers = (
            {"correlation_id": correlation_id} if correlation_id is not None else {}
        )
        return AgentMessage(
            sender=sender,
            recipient=recipient,
            message_type=message_type,
            payload=data,
            reply_to=reply_to,
            **identifiers,
        )

    def reply(
        self, parent: AgentMessage, message_type: MessageType, payload: Payload
    ) -> AgentMessage:
        return self.create(
            message_type,
            payload,
            sender=parent.recipient,
            recipient=parent.sender,
            correlation_id=parent.correlation_id,
            reply_to=parent.message_id,
        )
