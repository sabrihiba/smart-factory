import argparse
import asyncio
import secrets

from agents.mocks import MockPlanningAgent, MockResourceAgent, MockSupervisionAgent
from integrations.mcp.demo_context import create_demo_provider
from orchestration.approval import ApprovalPolicy, ApprovalRequest, ExecutionGate
from orchestration.persistence import new_thread_id, sqlite_checkpointer
from orchestration.runtime import AgentEndpoints, LocalAgents, open_runtime
from shared.enums import DecisionStatus, Severity


async def main():
    parser = argparse.ArgumentParser(
        description="Local agentic workflow with mock agents."
    )
    parser.add_argument("--database", required=True)
    parser.add_argument("--response", choices=("approve", "reject"), default="approve")
    args = parser.parse_args()
    provider = create_demo_provider()
    local = LocalAgents(
        MockSupervisionAgent(Severity.CRITICAL),
        MockPlanningAgent(),
        MockResourceAgent(),
    )
    policy = ApprovalPolicy(
        secrets.token_bytes(32), {"demo-operator"}, provider=provider
    )
    async with (
        sqlite_checkpointer(args.database) as saver,
        open_runtime(
            provider,
            "M2",
            endpoints=AgentEndpoints(),
            local=local,
            checkpointer=saver,
            approval_policy=policy,
        ) as runtime,
    ):
        thread = new_thread_id()
        pending = await runtime.runner.start(thread, runtime.state)
        print("Pending decision", pending["decision"].decision_id)
        request = ApprovalRequest.model_validate(pending["approval_request"])
        proof = policy.attest(
            request,
            authenticated_actor="demo-operator",
            approve=args.response == "approve",
        )
        final = await runtime.runner.resume(thread, proof)
        print("Final status", final["decision"].status.value)
        if final["decision"].status == DecisionStatus.APPROVED:
            gate = ExecutionGate(args.database, runtime.runner, policy)
            reservation = await gate.claim(thread)
            print("Simulated execution reservation", reservation.decision_id)


if __name__ == "__main__":
    asyncio.run(main())
