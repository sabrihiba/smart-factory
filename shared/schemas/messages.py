from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field

from shared.enums import AgentType, MessageType


class AgentMessage(BaseModel):
    message_id: str = Field(default_factory=lambda: str(uuid4()))

    correlation_id: str = Field(default_factory=lambda: str(uuid4()))

    sender: AgentType

    recipient: AgentType

    message_type: MessageType

    payload: dict[str, Any]

    reply_to: str | None = None

    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
