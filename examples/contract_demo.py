from shared.enums import (
    ActionType,
    AgentType,
    MessageType,
    Severity,
)
from shared.schemas import (
    AgentMessage,
    AnomalyAlert,
    Decision,
    NegotiationRequest,
    Proposal,
    ProposedAction,
    SensorReading,
)


def main():
    print("\n=== 1. SENSOR DATA ===")

    reading = SensorReading(
        machine_id="M2",
        temperature=95.5,
        vibration=8.2,
        rpm=1500,
    )

    print(reading.model_dump_json(indent=2))

    print("\n=== 2. SUPERVISION ALERT ===")

    alert = AnomalyAlert(
        machine_id=reading.machine_id,
        severity=Severity.CRITICAL,
        confidence=0.96,
        description="Critical anomaly detected.",
        sensor_reading=reading,
        model_version="demo-v1",
    )

    message = AgentMessage(
        sender=AgentType.SUPERVISION,
        recipient=AgentType.COORDINATOR,
        message_type=MessageType.ALERT,
        payload=alert.model_dump(mode="json"),
    )

    print(message.model_dump_json(indent=2))

    print("\n=== 3. COORDINATOR REQUEST ===")

    received_alert = AnomalyAlert.model_validate(message.payload)

    request = NegotiationRequest(
        alert_id=received_alert.alert_id,
        machine_id=received_alert.machine_id,
        recipient=AgentType.PLANNING,
        objective="Minimize production delays.",
        constraints=[
            "Respect machine compatibility.",
            "Exclude unavailable machines.",
        ],
    )

    print(request.model_dump_json(indent=2))

    print("\n=== 4. PLANNING PROPOSAL ===")

    proposal = Proposal(
        request_id=request.request_id,
        negotiation_id=request.negotiation_id,
        agent=AgentType.PLANNING,
        actions=[
            ProposedAction(
                action_type=ActionType.REALLOCATE,
                machine_id="M2",
                target_machine_id="M4",
                operation_ids=["OP-001"],
            )
        ],
        explanation="Proposed reallocation to M4.",
        estimated_delay_minutes=15,
        feasible=True,
    )

    print(proposal.model_dump_json(indent=2))

    print("\n=== 5. PENDING DECISION ===")

    decision = Decision(
        negotiation_id=request.negotiation_id,
        alert_id=received_alert.alert_id,
        selected_proposal_id=proposal.proposal_id,
        actions=proposal.actions,
        explanation=(
            "Provisional reallocation proposal. "
            "Resource validation and human approval "
            "are required."
        ),
        estimated_delay_minutes=15,
        requires_human_approval=True,
    )

    print(decision.model_dump_json(indent=2))

    print("\nContract demonstration completed.")


if __name__ == "__main__":
    main()
