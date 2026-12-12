import argparse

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


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--severity",
        choices=["normal", "warning", "critical"],
        default="critical",
    )

    parser.add_argument(
        "--mcp",
        action="store_true",
    )

    parser.add_argument("--mcp-url", help="Use a running Streamable HTTP MCP endpoint.")

    args = parser.parse_args()

    severity = Severity(args.severity)

    supervision = MockSupervisionAgent(severity=severity)

    planning = MockPlanningAgent()

    resources = MockResourceAgent()

    snapshot = create_demo_provider(severity).snapshot()
    if args.mcp or args.mcp_url:
        client = IndustrialMCPClient(url=args.mcp_url, demo_severity=severity)
        coordinator = MCPCoordinatorAgent(
            mcp_client=client,
            expected_context=snapshot.stamp,
        )
    else:
        coordinator = ReactiveCoordinatorAgent()

    graph = create_industrial_graph(
        supervision_agent=supervision,
        coordinator_agent=coordinator,
        planning_agent=planning,
        resource_agent=resources,
    )

    initial_state = create_initial_state(snapshot=snapshot)

    print("=== LANGGRAPH WORKFLOW ===")

    print(graph.get_graph().draw_mermaid())

    result = graph.invoke(initial_state)

    print("\n=== SUPERVISION ALERT ===")

    print(result["alert"].model_dump_json(indent=2))

    print("\n=== COORDINATOR INITIAL DECISION ===")

    print(result["decision"].model_dump_json(indent=2))

    print("\n=== RECEIVED PROPOSALS ===")

    for proposal in result["proposals"]:
        print(proposal.model_dump_json(indent=2))

    print("\n=== VALIDATION RESULTS ===")

    print(f"Received proposals: {len(result['proposals'])}")

    print(f"Valid proposals: {len(result['valid_proposals'])}")

    print("\nLangGraph workflow completed.")


if __name__ == "__main__":
    main()
