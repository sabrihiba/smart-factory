from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from communication.factory import MessageFactory, Payload
from communication.payloads import ErrorCode, ErrorPayload
from communication.validator import MessageValidator
from shared.enums import MessageType
from shared.schemas import AgentMessage, NegotiationRequest, Proposal

ID_FIELDS = {
    MessageType.ALERT: "alert_id",
    MessageType.REQUEST: "request_id",
    MessageType.PROPOSAL: "proposal_id",
    MessageType.COUNTER_PROPOSAL: "proposal_id",
    MessageType.DECISION: "decision_id",
}


@dataclass(frozen=True)
class ExchangeResult:
    message_history: list[AgentMessage]
    proposal: Proposal | None = None
    error: ErrorPayload | None = None


class CommunicationService:
    """Validate local exchanges without retaining history across workflows."""

    def __init__(
        self,
        factory: MessageFactory | None = None,
        validator: MessageValidator | None = None,
    ):
        self.factory = factory if factory is not None else MessageFactory()
        self.validator = validator if validator is not None else MessageValidator()

    def record(
        self, history: Sequence[AgentMessage], message: AgentMessage
    ) -> list[AgentMessage]:
        """Return updated history after accepting one new message."""
        message = AgentMessage.model_validate(message.model_dump())
        payload = self.validator.validate(message)
        if history and message.correlation_id != history[0].correlation_id:
            raise ValueError("Message correlation does not match the workflow.")

        reference = ID_FIELDS.get(message.message_type)
        parent = None
        for previous in history:
            if previous.message_id == message.message_id:
                raise ValueError("Duplicate message identifier.")
            if (
                reference is not None
                and ID_FIELDS.get(previous.message_type) == reference
                and previous.payload[reference] == getattr(payload, reference)
            ):
                raise ValueError("Duplicate business identifier.")
            if message.reply_to is not None:
                if previous.reply_to == message.reply_to:
                    raise ValueError("This message already has a reply.")
                if previous.message_id == message.reply_to:
                    parent = previous

        if message.reply_to is not None:
            if parent is None:
                raise ValueError("Reply references a message outside this workflow.")
            self.validator.validate_reply(parent, message)
        if isinstance(payload, NegotiationRequest):
            self._validate_request_context(history, payload)
        if isinstance(payload, ErrorPayload) and payload.proposal_id is not None:
            self._validate_proposal_error(history, payload)

        stored = message.model_copy(update={"payload": payload.model_dump(mode="json")})
        return [*history, stored]

    @staticmethod
    def _validate_request_context(
        history: Sequence[AgentMessage], request: NegotiationRequest
    ) -> None:
        alerts = [
            entry.payload
            for entry in history
            if entry.message_type == MessageType.ALERT
        ]
        if alerts and not any(
            alert["alert_id"] == request.alert_id
            and alert["machine_id"] == request.machine_id
            for alert in alerts
        ):
            raise ValueError("Request does not match the workflow alert.")
        for previous in history:
            if (
                previous.message_type == MessageType.DECISION
                and previous.payload["alert_id"] == request.alert_id
                and previous.payload["negotiation_id"] != request.negotiation_id
            ):
                raise ValueError("Request does not match the workflow negotiation.")

    @staticmethod
    def _validate_proposal_error(
        history: Sequence[AgentMessage], error: ErrorPayload
    ) -> None:
        if not any(
            ID_FIELDS.get(entry.message_type) == "proposal_id"
            and all(
                entry.payload[field] == getattr(error, field)
                for field in (
                    "proposal_id",
                    "request_id",
                    "negotiation_id",
                    "round_number",
                )
            )
            for entry in history
        ):
            raise ValueError("Error does not reference a known proposal.")

    async def exchange(
        self,
        history: Sequence[AgentMessage],
        request: AgentMessage,
        deliver: Callable[[NegotiationRequest], Awaitable[Payload | AgentMessage]],
    ) -> ExchangeResult:
        """Deliver a verified request to a local agent and record its reply."""
        if request.message_type != MessageType.REQUEST:
            raise ValueError("Local exchange expects a request message.")
        history = self.record(history, request)
        request = history[-1]
        request_payload = NegotiationRequest.model_validate(request.payload)
        kind = (
            MessageType.COUNTER_PROPOSAL
            if request_payload.round_number > 1
            else MessageType.PROPOSAL
        )
        try:
            response = await deliver(request_payload.model_copy(deep=True))
        except Exception as exc:
            error = self._exchange_error(request_payload, exc)
        else:
            try:
                if isinstance(response, AgentMessage):
                    if response.message_type != kind:
                        raise ValueError("Expected a proposal from the remote agent.")
                    reply = response
                else:
                    reply = self.factory.reply(request, kind, response)
                updated = self.record(history, reply)
            except (ValueError, TypeError) as exc:
                error = self._exchange_error(request_payload, exc, code="invalid_reply")
            else:
                return ExchangeResult(
                    message_history=updated,
                    proposal=Proposal.model_validate(updated[-1].payload),
                )

        failure = self.factory.reply(request, MessageType.ERROR, error)
        return ExchangeResult(
            message_history=self.record(history, failure), error=error
        )

    @staticmethod
    def _exchange_error(
        request: NegotiationRequest, exc: Exception, *, code: ErrorCode | None = None
    ) -> ErrorPayload:
        return ErrorPayload.from_exception(
            exc,
            code=code,
            request_id=request.request_id,
            negotiation_id=request.negotiation_id,
            round_number=request.round_number,
        )
