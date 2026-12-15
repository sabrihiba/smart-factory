from pydantic import BaseModel

from communication.payloads import ErrorPayload, ProposalDisposition
from shared.enums import AgentType, MessageType
from shared.schemas import (
    AgentMessage,
    AnomalyAlert,
    Decision,
    NegotiationRequest,
    Proposal,
)

SPECIALISTS = frozenset({AgentType.PLANNING, AgentType.RESOURCES})
COORDINATOR = AgentType.COORDINATOR
SUPERVISION = AgentType.SUPERVISION
TO_SPECIALISTS = frozenset((COORDINATOR, agent) for agent in SPECIALISTS)
FROM_SPECIALISTS = frozenset((agent, COORDINATOR) for agent in SPECIALISTS)

PAYLOAD_TYPES: dict[MessageType, type[BaseModel]] = {
    MessageType.ALERT: AnomalyAlert,
    MessageType.REQUEST: NegotiationRequest,
    MessageType.PROPOSAL: Proposal,
    MessageType.COUNTER_PROPOSAL: Proposal,
    MessageType.ACCEPT: ProposalDisposition,
    MessageType.REJECT: ProposalDisposition,
    MessageType.DECISION: Decision,
    MessageType.ERROR: ErrorPayload,
}
ROUTES = {
    MessageType.ALERT: {(SUPERVISION, COORDINATOR)},
    MessageType.REQUEST: TO_SPECIALISTS,
    MessageType.PROPOSAL: FROM_SPECIALISTS,
    MessageType.COUNTER_PROPOSAL: FROM_SPECIALISTS,
    MessageType.ACCEPT: TO_SPECIALISTS,
    MessageType.REJECT: TO_SPECIALISTS,
    MessageType.DECISION: {(COORDINATOR, SUPERVISION)},
    MessageType.ERROR: FROM_SPECIALISTS
    | {(SUPERVISION, COORDINATOR), (COORDINATOR, SUPERVISION)},
}
REPLY_TYPES = {
    MessageType.ALERT: {MessageType.DECISION},
    MessageType.REQUEST: {
        MessageType.PROPOSAL,
        MessageType.COUNTER_PROPOSAL,
        MessageType.ERROR,
    },
    MessageType.PROPOSAL: {MessageType.ACCEPT, MessageType.REJECT},
    MessageType.COUNTER_PROPOSAL: {MessageType.ACCEPT, MessageType.REJECT},
}
REQUIRED_REPLIES = {
    MessageType.DECISION,
    MessageType.PROPOSAL,
    MessageType.COUNTER_PROPOSAL,
    MessageType.ACCEPT,
    MessageType.REJECT,
}
BUSINESS_IDENTIFIERS = {
    MessageType.ALERT: ("alert_id", "machine_id"),
    MessageType.REQUEST: ("request_id", "negotiation_id", "alert_id", "machine_id"),
    MessageType.PROPOSAL: ("proposal_id", "request_id", "negotiation_id"),
    MessageType.COUNTER_PROPOSAL: ("proposal_id", "request_id", "negotiation_id"),
    MessageType.DECISION: ("decision_id", "alert_id"),
}


class MessageValidator:
    """Validate payloads and correlation at the communication boundary."""

    def validate(self, message: AgentMessage) -> BaseModel:
        if not message.message_id.strip() or not message.correlation_id.strip():
            raise ValueError("Message and correlation identifiers are required.")
        if (message.sender, message.recipient) not in ROUTES[message.message_type]:
            raise ValueError(
                "Sender and recipient are not allowed for this message type."
            )
        if message.timestamp.utcoffset() is None:
            raise ValueError("Message timestamps must be timezone aware.")
        if message.reply_to == message.message_id or (
            message.reply_to is not None and not message.reply_to.strip()
        ):
            raise ValueError("Invalid reply_to identifier.")
        if message.message_type in REQUIRED_REPLIES and message.reply_to is None:
            raise ValueError("This message type requires a reply_to identifier.")
        if message.reply_to is not None and message.message_type in {
            MessageType.ALERT,
            MessageType.REQUEST,
        }:
            raise ValueError("An alert or request cannot reply to another message.")

        for field in BUSINESS_IDENTIFIERS.get(message.message_type, ()):
            value = message.payload.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"Missing or invalid business identifier: {field}.")
        if message.message_type in {
            MessageType.REQUEST,
            MessageType.PROPOSAL,
            MessageType.COUNTER_PROPOSAL,
        }:
            round_number = message.payload.get("round_number")
            if type(round_number) is not int or round_number < 1:
                raise ValueError("An explicit positive round number is required.")

        payload = PAYLOAD_TYPES[message.message_type].model_validate(message.payload)
        if isinstance(payload, NegotiationRequest) and (
            payload.sender != message.sender or payload.recipient != message.recipient
        ):
            raise ValueError("Request identities do not match the envelope.")
        if isinstance(payload, Proposal) and payload.agent != message.sender:
            raise ValueError("Proposal author does not match the sender.")
        if isinstance(payload, AnomalyAlert) and (
            payload.machine_id != payload.sensor_reading.machine_id
        ):
            raise ValueError("Alert and sensor reading identify different machines.")
        if isinstance(payload, ErrorPayload) and payload.request_id is not None:
            if message.reply_to is None and (
                payload.proposal_id is None or message.sender != AgentType.RESOURCES
            ):
                raise ValueError(
                    "An error with a request requires a reply or a proposal."
                )
            if message.reply_to is not None and payload.proposal_id is not None:
                raise ValueError("A request error cannot reference a proposal.")
        return payload

    def validate_reply(self, parent: AgentMessage, reply: AgentMessage) -> BaseModel:
        parent_payload = self.validate(parent)
        reply_payload = self.validate(reply)
        if (
            reply.reply_to != parent.message_id
            or reply.correlation_id != parent.correlation_id
            or reply.sender != parent.recipient
            or reply.recipient != parent.sender
            or reply.message_type not in REPLY_TYPES.get(parent.message_type, ())
        ):
            raise ValueError("Reply does not match its parent envelope.")

        if isinstance(parent_payload, (NegotiationRequest, Proposal)):
            if any(
                getattr(reply_payload, key) != getattr(parent_payload, key)
                for key in ("request_id", "negotiation_id", "round_number")
            ):
                raise ValueError(
                    "Reply does not match the request, negotiation, or round."
                )
            if isinstance(parent_payload, Proposal) and (
                reply_payload.proposal_id != parent_payload.proposal_id
            ):
                raise ValueError("Disposition does not match its proposal.")
        elif isinstance(parent_payload, AnomalyAlert) and (
            reply_payload.alert_id != parent_payload.alert_id
        ):
            raise ValueError("Decision does not match its alert.")
        return reply_payload
