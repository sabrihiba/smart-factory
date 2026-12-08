from shared.enums import ActionType, Severity
from shared.schemas import AnomalyAlert, Decision, ProposedAction


class ReactiveCoordinatorAgent:
    def __init__(self):
        self.name = "Reactive Coordinator"
        self.objective = "Ensure safe production continuity."

    def handle_alert(self, alert: AnomalyAlert) -> Decision:

        if alert.severity == Severity.NORMAL:
            return self._handle_normal(alert)

        if alert.severity == Severity.WARNING:
            return self._handle_warning(alert)

        return self._handle_critical(alert)

    def _handle_normal(self, alert: AnomalyAlert) -> Decision:
        return Decision(
            alert_id=alert.alert_id,
            actions=[
                ProposedAction(
                    action_type=ActionType.CONTINUE_PRODUCTION,
                    machine_id=alert.machine_id,
                )
            ],
            explanation="Machine operating normally.",
            requires_human_approval=False,
        )

    def _handle_warning(self, alert: AnomalyAlert) -> Decision:
        return Decision(
            alert_id=alert.alert_id,
            actions=[
                ProposedAction(
                    action_type=ActionType.REDUCE_SPEED,
                    machine_id=alert.machine_id,
                    speed_factor=0.7,
                )
            ],
            explanation="Warning detected. Speed reduction proposed.",
            requires_human_approval=True,
        )

    def _handle_critical(self, alert: AnomalyAlert) -> Decision:
        return Decision(
            alert_id=alert.alert_id,
            actions=[
                ProposedAction(
                    action_type=ActionType.STOP_MACHINE,
                    machine_id=alert.machine_id,
                ),
                ProposedAction(
                    action_type=ActionType.RESCHEDULE,
                ),
            ],
            explanation="Critical anomaly. Stop and reschedule proposed.",
            requires_human_approval=True,
        )
