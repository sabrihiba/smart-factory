from uuid import uuid4

from orchestration.state import IndustrialState
from shared.enums import AgentType, Severity
from shared.interfaces import (
    CoordinatorAgentInterface,
    PlanningAgentInterface,
    ResourceAgentInterface,
    SupervisionAgentInterface,
)
from shared.schemas import NegotiationRequest


class IndustrialNodes:
    def __init__(
        self,
        supervision_agent: SupervisionAgentInterface,
        coordinator_agent: CoordinatorAgentInterface,
        planning_agent: PlanningAgentInterface,
        resource_agent: ResourceAgentInterface,
    ):
        self.supervision_agent = supervision_agent

        self.coordinator_agent = coordinator_agent

        self.planning_agent = planning_agent

        self.resource_agent = resource_agent

    def supervision_node(
        self,
        state: IndustrialState,
    ) -> dict:

        alert = self.supervision_agent.analyze(state["sensor_reading"])

        return {"alert": alert}

    def coordinator_node(
        self,
        state: IndustrialState,
    ) -> dict:

        alert = state["alert"]

        decision = self.coordinator_agent.handle_alert(alert)

        return {
            "decision": decision,
            "negotiation_id": str(uuid4()),
            "proposals": [],
            "valid_proposals": [],
        }

    def planning_node(
        self,
        state: IndustrialState,
    ) -> dict:

        alert = state["alert"]

        if alert.severity == Severity.NORMAL:
            return {}

        request = NegotiationRequest(
            negotiation_id=state["negotiation_id"],
            alert_id=alert.alert_id,
            machine_id=alert.machine_id,
            recipient=AgentType.PLANNING,
            objective=("Propose a production adaptation after the detected anomaly."),
        )

        proposal = self.planning_agent.propose(
            request=request,
            orders=state["orders"],
            operations=state["operations"],
            machines=state["machines"],
            current_schedule=state["current_schedule"],
        )

        return {
            "proposals": [
                *state["proposals"],
                proposal,
            ]
        }

    def resources_node(
        self,
        state: IndustrialState,
    ) -> dict:

        alert = state["alert"]

        if alert.severity == Severity.NORMAL:
            return {}

        request = NegotiationRequest(
            negotiation_id=state["negotiation_id"],
            alert_id=alert.alert_id,
            machine_id=alert.machine_id,
            recipient=AgentType.RESOURCES,
            objective=("Find suitable alternative industrial resources."),
        )

        proposal = self.resource_agent.propose(
            request=request,
            machines=state["machines"],
            operations=state["operations"],
            current_schedule=state["current_schedule"],
        )

        return {
            "proposals": [
                *state["proposals"],
                proposal,
            ]
        }

    def validation_node(
        self,
        state: IndustrialState,
    ) -> dict:

        valid_proposals = []

        for proposal in state["proposals"]:
            if proposal.negotiation_id != state["negotiation_id"]:
                continue

            if not proposal.feasible:
                continue

            valid = self.resource_agent.validate_proposal(
                proposal=proposal,
                machines=state["machines"],
                operations=state["operations"],
                current_schedule=state["current_schedule"],
            )

            if valid:
                valid_proposals.append(proposal)

        return {"valid_proposals": valid_proposals}
