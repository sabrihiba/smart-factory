from datetime import timedelta

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from agents.coordinator.reactive_agent import ReactiveCoordinatorAgent
from agents.mocks import MockPlanningAgent, MockResourceAgent, MockSupervisionAgent
from examples.langgraph_demo import create_initial_state
from integrations.mcp.demo_context import create_demo_provider
from negotiation.arbitration import NegotiationPolicy
from orchestration.approval import (
    ApprovalPolicy,
    ApprovalRequest,
    ExecutionGate,
    utc_now,
)
from orchestration.graph import create_industrial_graph
from orchestration.persistence import (
    WorkflowConflict,
    WorkflowRunner,
    checkpoint_serializer,
    new_thread_id,
    sqlite_checkpointer,
)
from shared.enums import ActionType, DecisionStatus, Severity


@pytest.fixture
def anyio_backend():
    return "asyncio"


def runner(saver, policy, *, negotiate=False):
    return WorkflowRunner(
        create_industrial_graph(
            MockSupervisionAgent(Severity.CRITICAL),
            ReactiveCoordinatorAgent(),
            MockPlanningAgent(),
            MockResourceAgent(),
            checkpointer=saver,
            approval_policy=policy,
            negotiation_policy=NegotiationPolicy() if negotiate else None,
        )
    )


def approve(policy, state, *, accepted=True):
    request = ApprovalRequest.model_validate(state["approval_request"])
    return policy.attest(request, authenticated_actor="operator", approve=accepted)


@pytest.mark.anyio
async def test_approval_recovers_and_claim_is_durable(tmp_path):
    path = tmp_path / "workflows.sqlite3"
    policy = ApprovalPolicy(b"a" * 32, {"operator"})
    identifier = new_thread_id()
    async with sqlite_checkpointer(path) as saver:
        process = runner(saver, policy)
        pending = await process.start(identifier, create_initial_state())
        assert pending["decision"].status == DecisionStatus.PENDING
        assert pending["protective_actions"][0].action_type == ActionType.STOP_MACHINE
        with pytest.raises(WorkflowConflict):
            await ExecutionGate(path, process, policy).claim(identifier)

    async with sqlite_checkpointer(path) as saver:
        process = runner(saver, policy)
        final = await process.resume(identifier, approve(policy, pending))
        assert final["decision"].approved_by == "operator"
        assert final["decision"].status == DecisionStatus.APPROVED
        assert (await ExecutionGate(path, process, policy).claim(identifier)) == final[
            "decision"
        ]
        with pytest.raises(WorkflowConflict, match="already claimed"):
            await ExecutionGate(path, process, policy).claim(identifier)


@pytest.mark.anyio
async def test_forgery_keeps_pause_then_signed_rejection_ends_workflow():
    policy = ApprovalPolicy(b"b" * 32, {"operator"})
    process = runner(InMemorySaver(serde=checkpoint_serializer()), policy)
    identifier = new_thread_id()
    pending = await process.start(identifier, create_initial_state())
    request = ApprovalRequest.model_validate(pending["approval_request"])
    with pytest.raises(PermissionError):
        policy.attest(request, authenticated_actor="untrusted", approve=True)

    forged = approve(policy, pending)
    forged["signature"] = "0" * 64
    await process.resume(identifier, forged)
    assert (await process.snapshot(identifier)).next == ("human_approval",)

    final = await process.resume(identifier, approve(policy, pending, accepted=False))
    assert final["decision"].status == DecisionStatus.REJECTED
    assert final["approval_audit"][-1]["outcome"] == "rejected"


@pytest.mark.anyio
async def test_expiration_prevents_approval():
    clock = [utc_now()]
    policy = ApprovalPolicy(
        b"c" * 32, {"operator"}, ttl_seconds=2, now=lambda: clock[0]
    )
    process = runner(InMemorySaver(serde=checkpoint_serializer()), policy)
    identifier = new_thread_id()
    pending = await process.start(identifier, create_initial_state())
    proof = approve(policy, pending)
    clock[0] += timedelta(seconds=3)
    final = await process.resume(identifier, proof)
    assert final["decision"].status == DecisionStatus.REJECTED
    assert final["approval_audit"][-1]["outcome"] == "expired"


@pytest.mark.anyio
async def test_changed_context_rejects_selected_proposal():
    class Provider:
        def snapshot(self):
            copy = create_demo_provider().snapshot()
            copy.machines[:] = [
                machine for machine in copy.machines if machine.machine_id == "M2"
            ]
            return copy

    policy = ApprovalPolicy(b"d" * 32, {"operator"}, provider=Provider())
    process = runner(
        InMemorySaver(serde=checkpoint_serializer()), policy, negotiate=True
    )
    identifier = new_thread_id()
    pending = await process.start(identifier, create_initial_state())
    assert pending["decision"].selected_proposal_id
    final = await process.resume(identifier, approve(policy, pending))
    assert final["decision"].status == DecisionStatus.REJECTED
    assert final["approval_audit"][-1]["outcome"] == "failed_revalidation"
