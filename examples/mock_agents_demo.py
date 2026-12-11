from datetime import datetime, timedelta, timezone
from uuid import uuid4

from agents.coordinator.reactive_agent import (
    ReactiveCoordinatorAgent,
)
from agents.mocks import (
    MockPlanningAgent,
    MockResourceAgent,
    MockSupervisionAgent,
)
from shared.enums import (
    AgentType,
    MachineStatus,
    Severity,
)
from shared.schemas import (
    Machine,
    NegotiationRequest,
    ProductionOperation,
    ProductionOrder,
    ProductionSchedule,
    ScheduleAssignment,
    SensorReading,
)


def main():

    now = datetime.now(timezone.utc)

    machines = [
        Machine(
            machine_id="M2",
            name="Machining Machine A",
            station="machining",
            capacity=120,
            status=MachineStatus.UNAVAILABLE,
            severity=Severity.CRITICAL,
            compatible_operations=["machining"],
        ),
        Machine(
            machine_id="M3",
            name="Machining Machine B",
            station="machining",
            capacity=110,
            status=MachineStatus.AVAILABLE,
            severity=Severity.NORMAL,
            compatible_operations=["machining"],
        ),
        Machine(
            machine_id="M4",
            name="Machining Machine C",
            station="machining",
            capacity=140,
            status=MachineStatus.AVAILABLE,
            severity=Severity.NORMAL,
            compatible_operations=["machining"],
        ),
    ]

    orders = [
        ProductionOrder(
            order_id="ORD-001",
            product_type="product_a",
            quantity=50,
            deadline=now + timedelta(hours=4),
        )
    ]

    operations = [
        ProductionOperation(
            operation_id="OP-001",
            order_id="ORD-001",
            operation_type="machining",
            sequence=1,
            duration_minutes=60,
            compatible_machine_ids=["M2", "M3", "M4"],
        )
    ]

    schedule = ProductionSchedule(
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
    )

    supervision = MockSupervisionAgent(severity=Severity.CRITICAL)

    planning = MockPlanningAgent()

    resources = MockResourceAgent()

    coordinator = ReactiveCoordinatorAgent()

    print("\n=== 1. SENSOR READING ===")

    reading = SensorReading(
        machine_id="M2",
        temperature=98.0,
        vibration=7.8,
        rpm=1500,
    )

    print(reading.model_dump_json(indent=2))

    print("\n=== 2. SUPERVISION ALERT ===")

    alert = supervision.analyze(reading)

    print(alert.model_dump_json(indent=2))

    print("\n=== 3. COORDINATOR INITIAL DECISION ===")

    decision = coordinator.handle_alert(alert)

    print(decision.model_dump_json(indent=2))

    negotiation_id = str(uuid4())

    print("\n=== 4. PLANNING REQUEST ===")

    planning_request = NegotiationRequest(
        negotiation_id=negotiation_id,
        alert_id=alert.alert_id,
        machine_id=alert.machine_id,
        recipient=AgentType.PLANNING,
        objective="Propose an alternative allocation.",
    )

    planning_proposal = planning.propose(
        request=planning_request,
        orders=orders,
        operations=operations,
        machines=machines,
        current_schedule=schedule,
    )

    print(planning_proposal.model_dump_json(indent=2))

    print("\n=== 5. RESOURCE REQUEST ===")

    resource_request = NegotiationRequest(
        negotiation_id=negotiation_id,
        alert_id=alert.alert_id,
        machine_id=alert.machine_id,
        recipient=AgentType.RESOURCES,
        objective="Find suitable alternative resources.",
    )

    resource_proposal = resources.propose(
        request=resource_request,
        machines=machines,
        operations=operations,
        current_schedule=schedule,
    )

    print(resource_proposal.model_dump_json(indent=2))

    print("\n=== 6. RESOURCE VALIDATION ===")

    planning_valid = resources.validate_proposal(
        proposal=planning_proposal,
        machines=machines,
        operations=operations,
        current_schedule=schedule,
    )

    resource_valid = resources.validate_proposal(
        proposal=resource_proposal,
        machines=machines,
        operations=operations,
        current_schedule=schedule,
    )

    print(f"Planning proposal valid: {planning_valid}")
    print(f"Resource proposal valid: {resource_valid}")

    print("\n=== 7. PROPOSAL COMPARISON ===")

    for proposal in [
        planning_proposal,
        resource_proposal,
    ]:
        print(f"\nAgent: {proposal.agent.value}")

        for action in proposal.actions:
            print(f"{action.machine_id} -> {action.target_machine_id}")

        print(f"Illustrative delay: {proposal.estimated_delay_minutes} minutes")

    print("\nProposals collected. Final arbitration is not implemented yet.")


if __name__ == "__main__":
    main()
