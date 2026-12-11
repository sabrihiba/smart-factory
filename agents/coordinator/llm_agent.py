import logging

from langchain_core.messages import HumanMessage, SystemMessage

from agents.coordinator.llm_client import create_llm
from agents.coordinator.prompts import COORDINATOR_SYSTEM_PROMPT
from agents.coordinator.reactive_agent import ReactiveCoordinatorAgent
from agents.coordinator.schemas import CoordinatorAnalysis
from shared.enums import Severity
from shared.schemas import AnomalyAlert, Decision

logger = logging.getLogger(__name__)


class LLMCoordinatorAgent:
    def __init__(self, llm=None):
        self.name = "LLM Coordinator"
        self.objective = "Ensure safe production continuity."

        self.llm = llm if llm is not None else create_llm()

        self.structured_llm = self.llm.with_structured_output(CoordinatorAnalysis)

        self.fallback_agent = ReactiveCoordinatorAgent()

    def analyze_alert(
        self,
        alert: AnomalyAlert,
    ) -> CoordinatorAnalysis:

        messages = [
            SystemMessage(content=COORDINATOR_SYSTEM_PROMPT),
            HumanMessage(
                content=(
                    "Analyze the following industrial alert:\n"
                    + alert.model_dump_json(indent=2)
                )
            ),
        ]

        response = self.structured_llm.invoke(messages)

        return CoordinatorAnalysis.model_validate(response)

    def handle_alert(
        self,
        alert: AnomalyAlert,
    ) -> Decision:

        decision = self.fallback_agent.handle_alert(alert)

        if alert.severity == Severity.NORMAL:
            return decision

        try:
            analysis = self.analyze_alert(alert)

            return self._build_safe_decision(
                decision,
                analysis,
            )

        except Exception as exc:
            logger.warning(
                "LLM analysis failed: %s",
                type(exc).__name__,
            )

            decision.explanation += (
                " LLM analysis unavailable. Deterministic fallback applied."
            )

            return decision

    def _build_safe_decision(
        self,
        decision: Decision,
        analysis: CoordinatorAnalysis,
    ) -> Decision:

        allowed_actions = {action.action_type for action in decision.actions}

        if analysis.recommended_action not in allowed_actions:
            decision.explanation += (
                " LLM recommendation rejected by the deterministic policy."
            )

            return decision

        decision.explanation += f" Unverified LLM advisory: {analysis.explanation}"

        return decision
