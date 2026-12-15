import asyncio
from unittest.mock import Mock
from uuid import UUID

import pytest

from agents.coordinator.reactive_agent import ReactiveCoordinatorAgent
from agents.mocks import MockPlanningAgent, MockResourceAgent, MockSupervisionAgent
from communication import CommunicationService, MessageFactory, MessageValidator
from communication.payloads import ErrorPayload, ProposalDisposition
from examples.langgraph_demo import create_initial_state
from orchestration.graph import create_industrial_graph
from shared.enums import AgentType, MessageType, Severity
from shared.schemas import NegotiationRequest, Proposal


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def conversation():
    factory = MessageFactory()
    request = NegotiationRequest(
        negotiation_id="negotiation-1",
        alert_id="alert-1",
        machine_id="M2",
        recipient=AgentType.PLANNING,
        objective="Review the schedule.",
        round_number=2,
    )
    message = factory.create(
        MessageType.REQUEST,
        request,
        sender=AgentType.COORDINATOR,
        recipient=request.recipient,
    )
    return factory, request, message


def proposal_for(request):
    return Proposal(
        request_id=request.request_id,
        negotiation_id=request.negotiation_id,
        agent=request.recipient,
        explanation="Candidate planning proposal.",
        estimated_delay_minutes=5,
        feasible=True,
        round_number=request.round_number,
    )


def make_graph(*, severity=Severity.CRITICAL, planning=None):
    return create_industrial_graph(
        supervision_agent=MockSupervisionAgent(severity),
        coordinator_agent=ReactiveCoordinatorAgent(),
        planning_agent=planning if planning is not None else MockPlanningAgent(),
        resource_agent=MockResourceAgent(),
    )


def test_factory_creates_unique_ids_and_keeps_payload_isolated(conversation):
    factory, request, msg = conversation
    reply = factory.reply(msg, MessageType.PROPOSAL, proposal_for(request))
    assert UUID(msg.message_id) != UUID(reply.message_id)
    assert UUID(msg.correlation_id) == UUID(reply.correlation_id)
    assert msg.timestamp.utcoffset().total_seconds() == 0
    assert reply.reply_to == msg.message_id
    assert (reply.sender, reply.recipient) == (msg.recipient, msg.sender)
    request.constraints.append("new local constraint")
    assert msg.payload["constraints"] == []


@pytest.mark.parametrize(
    "field",
    ["request_id", "negotiation_id", "round_number", "agent", "feasible"],
)
def test_invalid_payload_is_rejected(conversation, field):
    factory, request, msg = conversation
    payload = proposal_for(request).model_dump(mode="json")
    del payload[field]
    reply = factory.reply(msg, MessageType.PROPOSAL, payload)
    with pytest.raises(ValueError):
        MessageValidator().validate_reply(msg, reply)


@pytest.mark.parametrize(
    "update",
    [
        {"sender": AgentType.RESOURCES},
        {"recipient": AgentType.SUPERVISION},
        {"correlation_id": "another-conversation"},
        {"reply_to": "another-message"},
        {"message_type": MessageType.ACCEPT},
    ],
)
def test_invalid_reply_envelope_is_rejected(conversation, update):
    factory, request, msg = conversation
    proposal = proposal_for(request)
    if "sender" in update:
        proposal.agent = update["sender"]
    reply = factory.reply(msg, MessageType.PROPOSAL, proposal).model_copy(update=update)
    with pytest.raises(ValueError):
        MessageValidator().validate_reply(msg, reply)


@pytest.mark.parametrize(
    "update",
    [
        {"request_id": "unrelated-request"},
        {"negotiation_id": "unrelated-negotiation"},
        {"round_number": 1},
    ],
)
def test_wrong_business_reference_is_rejected(conversation, update):
    factory, request, msg = conversation
    proposal = proposal_for(request).model_copy(update=update)
    with pytest.raises(ValueError, match="request, negotiation, or round"):
        MessageValidator().validate_reply(
            msg, factory.reply(msg, MessageType.PROPOSAL, proposal)
        )


def test_record_rejects_duplicate_ids_and_second_reply(conversation):
    factory, request, msg = conversation
    service = CommunicationService()
    history = service.record([], msg)
    with pytest.raises(ValueError, match="Duplicate message"):
        service.record(history, msg)
    renewed = msg.model_copy(update={"message_id": "renewed-envelope"})
    with pytest.raises(ValueError, match="Duplicate business"):
        service.record(history, renewed)

    reply = factory.reply(msg, MessageType.PROPOSAL, proposal_for(request))
    history = service.record(history, reply)
    second = factory.reply(msg, MessageType.PROPOSAL, proposal_for(request))
    with pytest.raises(ValueError, match="already has a reply"):
        service.record(history, second)


def test_record_rejects_unknown_parent(conversation):
    factory, request, msg = conversation
    reply = factory.reply(msg, MessageType.PROPOSAL, proposal_for(request))
    with pytest.raises(ValueError, match="outside this workflow"):
        CommunicationService().record([], reply)


def test_validation_error_cannot_reference_an_unknown_proposal(conversation):
    factory, request, msg = conversation
    service = CommunicationService()
    proposal = proposal_for(request)
    history = service.record([], msg)
    history = service.record(
        history, factory.reply(msg, MessageType.PROPOSAL, proposal)
    )
    error = ErrorPayload.from_exception(
        ConnectionError(),
        request_id=proposal.request_id,
        negotiation_id=proposal.negotiation_id,
        round_number=proposal.round_number,
        proposal_id="different-proposal",
    )
    notice = factory.create(
        MessageType.ERROR,
        error,
        sender=AgentType.RESOURCES,
        recipient=AgentType.COORDINATOR,
        correlation_id=msg.correlation_id,
    )

    with pytest.raises(ValueError, match="known proposal"):
        service.record(history, notice)
    notice.payload["proposal_id"] = proposal.proposal_id
    assert service.record(history, notice)[-1].message_type == MessageType.ERROR


@pytest.mark.parametrize("kind", [MessageType.ACCEPT, MessageType.REJECT])
def test_counter_proposal_and_disposition_use_existing_thread(conversation, kind):
    factory, request, msg = conversation
    service = CommunicationService()
    history = service.record([], msg)
    proposal = proposal_for(request)
    counter = factory.reply(msg, MessageType.COUNTER_PROPOSAL, proposal)
    history = service.record(history, counter)
    disposition = ProposalDisposition(
        proposal_id=proposal.proposal_id,
        request_id=request.request_id,
        negotiation_id=request.negotiation_id,
        round_number=request.round_number,
    )
    wrong = disposition.model_copy(update={"proposal_id": "different-proposal"})
    with pytest.raises(ValueError, match="Disposition does not match"):
        service.record(history, factory.reply(counter, kind, wrong))

    history = service.record(history, factory.reply(counter, kind, disposition))
    assert history[-1].reply_to == counter.message_id
    assert history[-1].message_type == kind


@pytest.mark.anyio
async def test_async_exchange_accepts_correlated_proposal(conversation):
    _, request, msg = conversation

    async def deliver(received):
        await asyncio.sleep(0)
        assert received == request
        received.constraints.append("local mutation")
        return proposal_for(received)

    service = CommunicationService()
    original = []
    result = await service.exchange(original, msg, deliver)
    assert original == []
    assert result.proposal.request_id == request.request_id
    assert result.error is None
    outgoing, incoming = result.message_history
    assert outgoing.payload["constraints"] == []
    assert incoming.reply_to == outgoing.message_id
    assert incoming.correlation_id == outgoing.correlation_id

    with pytest.raises(ValueError, match="Duplicate message"):
        await service.exchange(result.message_history, msg, deliver)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("problem", "expected_code"),
    [
        (TimeoutError("private diagnostic"), "timeout"),
        (ConnectionError("private diagnostic"), "agent_failure"),
        ({"request_id": "invalid"}, "invalid_reply"),
    ],
)
async def test_exchange_records_safe_structured_error(
    conversation, problem, expected_code
):
    _, request, msg = conversation

    async def deliver(received):
        if isinstance(problem, Exception):
            raise problem
        return problem

    result = await CommunicationService().exchange([], msg, deliver)
    assert result.proposal is None
    assert result.error.code == expected_code
    outgoing, error = result.message_history
    assert error.message_type == MessageType.ERROR
    assert error.reply_to == outgoing.message_id
    assert error.correlation_id == outgoing.correlation_id
    assert error.payload["request_id"] == request.request_id
    assert error.payload["negotiation_id"] == request.negotiation_id
    assert error.payload["round_number"] == request.round_number
    assert "private diagnostic" not in str(error.payload)


@pytest.mark.anyio
async def test_exchange_propagates_cancellation(conversation):
    _, _, msg = conversation

    async def deliver(received):
        raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await CommunicationService().exchange([], msg, deliver)


@pytest.mark.anyio
async def test_async_graph_stores_all_message_relationships():
    graph = make_graph()
    result = await graph.ainvoke(create_initial_state())
    history = result["message_history"]
    assert [msg.message_type for msg in history] == [
        MessageType.ALERT,
        MessageType.DECISION,
        MessageType.REQUEST,
        MessageType.PROPOSAL,
        MessageType.REQUEST,
        MessageType.PROPOSAL,
    ]
    assert {msg.correlation_id for msg in history} == {result["correlation_id"]}
    assert len({msg.message_id for msg in history}) == len(history)
    assert history[1].reply_to == history[0].message_id
    assert history[1].payload["decision_id"] == result["decision"].decision_id
    for request, reply in zip(history[2::2], history[3::2], strict=True):
        proposal = MessageValidator().validate_reply(request, reply)
        assert proposal in result["valid_proposals"]
        assert request.payload["alert_id"] == result["alert"].alert_id
        assert request.payload["negotiation_id"] == result["negotiation_id"]

    reexecuted = await graph.ainvoke(result)
    assert len(reexecuted["message_history"]) == len(history)
    assert reexecuted["correlation_id"] != result["correlation_id"]


@pytest.mark.anyio
async def test_graph_keeps_failed_request_and_resource_success():
    planning = Mock()
    planning.propose.side_effect = ConnectionError("private diagnostic")
    result = await make_graph(planning=planning).ainvoke(create_initial_state())

    history = result["message_history"]
    assert history[3].message_type == MessageType.ERROR
    assert history[3].reply_to == history[2].message_id
    assert history[3].payload["request_id"] == result["issues"][0]["request_id"]
    assert history[-1].message_type == MessageType.PROPOSAL
    assert [proposal.agent for proposal in result["valid_proposals"]] == [
        AgentType.RESOURCES
    ]


def test_sync_normal_workflow_has_alert_and_decision_only():
    graph = make_graph(severity=Severity.NORMAL)
    result = graph.invoke(create_initial_state(Severity.NORMAL))

    assert [message.message_type for message in result["message_history"]] == [
        MessageType.ALERT,
        MessageType.DECISION,
    ]
