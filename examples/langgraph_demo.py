import argparse
from datetime import datetime, timedelta, timezone

from agents.coordinator.mcp_agent import MCPCoordinatorAgent
from agents.coordinator.reactive_agent import (
    ReactiveCoordinatorAgent,
)
from agents.mocks import (
    MockPlanningAgent,
    MockResourceAgent,
    MockSupervisionAgent,
)
from orchestration.graph import create_industrial_graph
from orchestration.state import IndustrialState
from shared.enums import MachineStatus, Severity
from shared.schemas import (
    Machine,
    ProductionOperation,
    ProductionOrder,
    ProductionSchedule,
    ScheduleAssignment,
    SensorReading,
)


def create_initial_state(
    severity: Severity = Severity.CRITICAL,
) -> IndustrialState:

    now = datetime.now(timezone.utc)

    machine_status = {
        Severity.NORMAL: MachineStatus.BUSY,
        Severity.WARNING: MachineStatus.DEGRADED,
        Severity.CRITICAL: MachineStatus.UNAVAILABLE,
    }

    measurements = {
        Severity.NORMAL: (45.0, 1.2),
        Severity.WARNING: (72.0, 3.5),
        Severity.CRITICAL: (98.0, 7.8),
    }

    temperature, vibration = measurements[severity]

    return {
        "sensor_reading": SensorReading(
            machine_id="M2",
            temperature=temperature,
            vibration=vibration,
            rpm=1500,
        ),
        "machines": [
            Machine(
                machine_id="M2",
                name="Machine 2",
                station="machining",
                capacity=120,
                status=machine_status[severity],
                severity=severity,
                compatible_operations=["machining"],
            ),
            Machine(
                machine_id="M3",
                name="Machine 3",
                station="machining",
                capacity=110,
                status=MachineStatus.AVAILABLE,
                severity=Severity.NORMAL,
                compatible_operations=["machining"],
            ),
            Machine(
                machine_id="M4",
                name="Machine 4",
                station="machining",
                capacity=140,
                status=MachineStatus.AVAILABLE,
                severity=Severity.NORMAL,
                compatible_operations=["machining"],
            ),
        ],
        "orders": [
            ProductionOrder(
                order_id="ORD-001",
                product_type="product_a",
                quantity=50,
                deadline=now + timedelta(hours=4),
            )
        ],
        "operations": [
            ProductionOperation(
                operation_id="OP-001",
                order_id="ORD-001",
                operation_type="machining",
                sequence=1,
                duration_minutes=60,
                compatible_machine_ids=["M2", "M3", "M4"],
            )
        ],
        "current_schedule": ProductionSchedule(
            schedule_id="SCH-001",
            assignments=[
                ScheduleAssignment(
                    operation_id="OP-001",
                    order_id="ORD-001",
                    machine_id="M2",
                    start_time=now,
                    end_time=now + timedelta(minutes=60),
                )
            ],
        ),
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

    args = parser.parse_args()

    severity = Severity(args.severity)

    supervision = MockSupervisionAgent(severity=severity)

    planning = MockPlanningAgent()

    resources = MockResourceAgent()

    if args.mcp:
        coordinator = MCPCoordinatorAgent()
    else:
        coordinator = ReactiveCoordinatorAgent()

    graph = create_industrial_graph(
        supervision_agent=supervision,
        coordinator_agent=coordinator,
        planning_agent=planning,
        resource_agent=resources,
    )

    initial_state = create_initial_state(severity)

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
