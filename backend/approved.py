"""Frontière de publication d'un planning approuvé par LangGraph."""

from pydantic import BaseModel, ConfigDict

from optimization.resource_allocator import validate_allocation
from orchestration.approval import ApprovalPolicy, ApprovalRequest
from orchestration.persistence import WorkflowRunner
from shared.enums import DecisionStatus
from shared.schemas import Decision, ProductionSchedule, Proposal


class PublishApprovedRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    thread_id: str
    approval_request: ApprovalRequest
    approval_proof: dict
    expected_schedule_id: str
    expected_version: int


class ApprovedWorkflowBridge:
    """Lit un checkpoint fiable. Le client ne fournit aucun planning à écrire."""

    def __init__(self, runner: WorkflowRunner, policy: ApprovalPolicy):
        self.runner = runner
        self.policy = policy

    async def candidate(self, payload: PublishApprovedRequest):
        snapshot = await self.runner.snapshot(payload.thread_id)
        state = snapshot.values
        decision = Decision.model_validate(state.get("decision"))
        audit = state.get("approval_audit") or []
        if snapshot.next or decision.status != DecisionStatus.APPROVED or not audit:
            raise ValueError("Décision approuvée indisponible.")
        last = audit[-1]
        proof = self.policy.verify(payload.approval_request, payload.approval_proof)
        if (
            last.get("outcome") != "approved"
            or last.get("decision_id") != decision.decision_id
            or last.get("request_id") != proof.request_id
            or last.get("approver") != proof.approver
            or decision.approved_by != proof.approver
            or not proof.approved
            or last.get("expires_at") != payload.approval_request.expires_at.isoformat()
        ):
            raise ValueError("La preuve ne correspond pas à la décision enregistrée.")
        if decision.selected_proposal_id is None:
            raise ValueError("Aucune proposition sélectionnée.")
        proposal = next(
            (
                Proposal.model_validate(item)
                for item in state.get("valid_proposals", [])
                if Proposal.model_validate(item).proposal_id
                == decision.selected_proposal_id
            ),
            None,
        )
        if (
            proposal is None
            or not proposal.feasible
            or proposal.proposed_schedule is None
        ):
            raise ValueError("Proposition approuvée introuvable ou sans planning.")
        baseline = ProductionSchedule.model_validate(state["current_schedule"])
        if baseline.schedule_id != payload.expected_schedule_id:
            raise ValueError("Planning de référence incohérent.")
        alert = state["alert"]
        if decision.alert_id != alert.alert_id:
            raise ValueError("L'alerte ne correspond pas à la décision.")
        if self.policy.provider is None:
            raise ValueError("Contexte industriel de référence indisponible.")
        _, revision = await self.policy.live_context(state)
        if revision != last.get("context_revision"):
            raise ValueError("Le contexte a changé après approbation.")

        candidate = proposal.proposed_schedule
        before = {item.operation_id: item for item in baseline.assignments}
        after = {item.operation_id: item for item in candidate.assignments}
        operations = state["operations"]
        if (
            len(before) != len(baseline.assignments)
            or len(after) != len(candidate.assignments)
            or len(operations) != len({op.operation_id for op in operations})
        ):
            raise ValueError("Affectations ou opérations dupliquées.")
        if set(before) != set(after) or set(after) != {
            op.operation_id for op in operations
        }:
            raise ValueError("Planning incomplet.")
        incident_time = alert.sensor_reading.timestamp
        if incident_time.utcoffset() is None:
            raise ValueError("Date d'incident sans fuseau horaire.")
        completed = {
            op_id for op_id, item in before.items() if item.end_time <= incident_time
        }
        if any(
            before[op_id].start_time < incident_time < before[op_id].end_time
            for op_id in before
        ):
            raise ValueError("Opération en cours au moment de l'incident.")
        if any(before[op_id] != after[op_id] for op_id in completed):
            raise ValueError("Une opération terminée a été modifiée.")
        remaining = [op for op in operations if op.operation_id not in completed]
        if any(
            after[op.operation_id].machine_id == alert.machine_id for op in remaining
        ):
            raise ValueError("Une opération restante utilise la machine incidente.")
        if any(after[op.operation_id].start_time < incident_time for op in remaining):
            raise ValueError("Le planning démarre avant l'incident.")
        pending = candidate.model_copy(
            update={"assignments": [after[op.operation_id] for op in remaining]}
        )
        errors = validate_allocation(pending, remaining, state["machines"])
        if errors:
            raise ValueError("Planning invalide : " + ", ".join(errors))
        return candidate, decision, alert, proposal
