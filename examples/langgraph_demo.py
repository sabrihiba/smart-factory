import argparse
import asyncio
from contextlib import AsyncExitStack, aclosing

from langgraph.graph.state import CompiledStateGraph

from agents.coordinator.industrial_context import IndustrialSnapshot
from agents.coordinator.mcp_agent import MCPCoordinatorAgent
from agents.coordinator.reactive_agent import (
    ReactiveCoordinatorAgent,
)
from agents.mocks import (
    MockPlanningAgent,
    MockResourceAgent,
    MockSupervisionAgent,
)
from integrations.mcp.client import IndustrialMCPClient
from integrations.mcp.demo_context import create_demo_provider
from negotiation.arbitration import NegotiationPolicy
from orchestration.graph import create_industrial_graph
from orchestration.state import IndustrialState
from shared.enums import Severity


def create_initial_state(
    severity: Severity = Severity.CRITICAL,
    *,
    snapshot: IndustrialSnapshot | None = None,
) -> IndustrialState:
    if snapshot is None:
        snapshot = create_demo_provider(severity).snapshot()

    return {
        "sensor_reading": snapshot.sensor_readings[0],
        "machines": snapshot.machines,
        "orders": snapshot.orders,
        "operations": snapshot.operations,
        "current_schedule": snapshot.current_schedule,
    }


async def run_workflow(
    graph: CompiledStateGraph,
    initial_state: IndustrialState,
    *,
    stream: bool,
) -> IndustrialState:
    if not stream:
        return await graph.ainvoke(initial_state)

    current_state = initial_state
    async with aclosing(
        graph.astream(initial_state, stream_mode=["updates", "values"])
    ) as events:
        async for mode, data in events:
            if mode == "updates":
                for node_name in data:
                    print(f"Completed node: {node_name}")
            else:
                current_state = data
    return current_state


def print_result(result: IndustrialState) -> None:
    alert = result["alert"]
    decision = result["decision"]
    print("\n=== SUPERVISION ALERT ===")
    print(alert.model_dump_json(indent=2) if alert else "No validated alert.")

    print("\n=== COORDINATOR INITIAL DECISION ===")
    print(decision.model_dump_json(indent=2) if decision else "No decision.")

    print("\n=== RECEIVED PROPOSALS ===")
    for proposal in result["proposals"]:
        print(proposal.model_dump_json(indent=2))

    print("\n=== VALIDATION RESULTS ===")
    print(f"Received proposals: {len(result['proposals'])}")
    print(f"Valid proposals: {len(result['valid_proposals'])}")

    for issue in result["issues"]:
        print(f"Workflow issue in {issue['stage']}: {issue['error_type']}")

    print(f"\n=== MESSAGE HISTORY ({result['correlation_id']}) ===")
    for message in result["message_history"]:
        print(
            f"{message.message_type.value}: "
            f"{message.sender.value} -> {message.recipient.value} "
            f"(id={message.message_id}, reply_to={message.reply_to or '-'})"
        )


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--severity",
        choices=[severity.value for severity in Severity],
        default="critical",
    )
    parser.add_argument(
        "--mcp", action="store_true", help="Use the local stdio server."
    )
    parser.add_argument("--mcp-url", help="Use a running Streamable HTTP MCP endpoint.")
    parser.add_argument(
        "--stream", action="store_true", help="Show each node as it completes."
    )
    parser.add_argument("--negotiate", action="store_true")
    args = parser.parse_args()
    severity = Severity(args.severity)
    snapshot = create_demo_provider(severity).snapshot()

    async with AsyncExitStack() as resources:
        if args.mcp or args.mcp_url:
            client = IndustrialMCPClient(url=args.mcp_url, demo_severity=severity)
            coordinator = await resources.enter_async_context(
                MCPCoordinatorAgent(mcp_client=client, expected_context=snapshot.stamp)
            )
        else:
            coordinator = ReactiveCoordinatorAgent()

        graph = create_industrial_graph(
            supervision_agent=MockSupervisionAgent(severity=severity),
            coordinator_agent=coordinator,
            planning_agent=MockPlanningAgent(),
            resource_agent=MockResourceAgent(),
            negotiation_policy=NegotiationPolicy() if args.negotiate else None,
        )
        print("=== LANGGRAPH WORKFLOW ===")
        print(graph.get_graph().draw_mermaid())
        result = await run_workflow(
            graph, create_initial_state(snapshot=snapshot), stream=args.stream
        )

    print_result(result)
    return 0 if result["decision"] is not None else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
