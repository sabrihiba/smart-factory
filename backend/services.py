"""Services métier et dépôts (en mémoire ou SQLAlchemy) du backend Zakaria."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from backend.database import (
    AnomalyAlertRecord,
    AuditRecord,
    Base,
    DecisionRecord,
    MachineRecord,
    NegotiationRequestRecord,
    ProductionOperationRecord,
    ProductionOrderRecord,
    ProposalRecord,
    ScheduleRecord,
    create_db_engine,
    create_session_factory,
)
from optimization.scheduler import create_schedule
from shared.enums import DecisionStatus
from shared.schemas import (
    AnomalyAlert,
    Decision,
    Machine,
    NegotiationRequest,
    ProductionOperation,
    ProductionOrder,
    ProductionSchedule,
    Proposal,
)


class ScheduleNotFoundError(LookupError):
    """Aucun planning courant disponible."""


class EntityNotFoundError(LookupError):
    """Entité demandée introuvable."""


class StoreIntegrityError(RuntimeError):
    """Erreur d'intégrité ou de persistance dans le stockage."""


class ScheduleConflictError(ValueError):
    """Le planning de référence a changé avant la publication."""


class FactoryStore:
    """Magasin local en mémoire pour les tests unitaires rapides."""

    def __init__(self):
        self._machines: dict[str, Machine] = {}
        self._orders: dict[str, ProductionOrder] = {}
        self._operations: dict[str, ProductionOperation] = {}
        self._schedules: list[ProductionSchedule] = []
        self._requests: dict[str, NegotiationRequest] = {}
        self._alerts: dict[str, AnomalyAlert] = {}
        self._proposals: dict[str, Proposal] = {}
        self._decisions: dict[str, Decision] = {}
        self._audit_entries: list[dict[str, Any]] = []
        self._current_schedule: ProductionSchedule | None = None

    def _record_audit(
        self,
        entity_type: str,
        entity_id: str,
        action: str,
        payload: dict[str, Any],
    ) -> None:
        self._audit_entries.append(
            {
                "audit_id": str(uuid4()),
                "entity_type": entity_type,
                "entity_id": entity_id,
                "action": action,
                "payload": payload,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        )

    def add_machine(self, machine: Machine) -> Machine:
        action = "updated" if machine.machine_id in self._machines else "created"
        self._machines[machine.machine_id] = machine
        self._record_audit(
            "machine", machine.machine_id, action, {"status": machine.status.value}
        )
        return machine

    def get_machine(self, machine_id: str) -> Machine:
        machine = self._machines.get(machine_id)
        if machine is None:
            raise EntityNotFoundError(f"Machine introuvable : {machine_id}")
        return machine

    def list_machines(self) -> list[Machine]:
        return list(self._machines.values())

    def add_order(self, order: ProductionOrder) -> ProductionOrder:
        action = "updated" if order.order_id in self._orders else "created"
        self._orders[order.order_id] = order
        self._record_audit("order", order.order_id, action, {})
        return order

    def list_orders(self) -> list[ProductionOrder]:
        return list(self._orders.values())

    def add_operation(
        self,
        operation: ProductionOperation,
    ) -> ProductionOperation:
        if operation.order_id not in self._orders:
            raise EntityNotFoundError(f"Commande introuvable : {operation.order_id}")
        action = "updated" if operation.operation_id in self._operations else "created"
        self._operations[operation.operation_id] = operation
        self._record_audit(
            "operation",
            operation.operation_id,
            action,
            {"order_id": operation.order_id},
        )
        return operation

    def list_operations(self) -> list[ProductionOperation]:
        return list(self._operations.values())

    def optimize(self, start_time: str) -> ProductionSchedule:
        start = datetime.fromisoformat(start_time)
        schedule = create_schedule(
            orders=self.list_orders(),
            operations=self.list_operations(),
            machines=self.list_machines(),
            start_time=start,
        )
        self.set_current_schedule(schedule, reason="optimize")
        return schedule

    def list_schedules(self) -> list[ProductionSchedule]:
        return list(self._schedules)

    def get_current_schedule(self) -> ProductionSchedule | None:
        return self._current_schedule

    def set_current_schedule(
        self,
        schedule: ProductionSchedule,
        *,
        reason: str = "manual",
        audit_context: dict[str, Any] | None = None,
    ) -> None:
        self._current_schedule = schedule
        self._schedules.append(schedule)
        payload = {"total_delay_minutes": schedule.total_delay_minutes}
        if audit_context:
            payload.update(audit_context)
        self._record_audit("schedule", schedule.schedule_id, reason, payload)

    def require_current_schedule(self) -> ProductionSchedule:
        if self._current_schedule is None:
            raise ScheduleNotFoundError("Aucun planning courant disponible.")
        return self._current_schedule

    def add_negotiation_request(
        self,
        request: NegotiationRequest,
    ) -> NegotiationRequest:
        self._requests[request.request_id] = request
        return request

    def list_negotiation_requests(self) -> list[NegotiationRequest]:
        return list(self._requests.values())

    def add_alert(self, alert: AnomalyAlert) -> AnomalyAlert:
        self._alerts[alert.alert_id] = alert
        return alert

    def list_alerts(self) -> list[AnomalyAlert]:
        return list(self._alerts.values())

    def add_proposal(self, proposal: Proposal) -> Proposal:
        self._proposals[proposal.proposal_id] = proposal
        return proposal

    def list_proposals(self) -> list[Proposal]:
        return list(self._proposals.values())

    def add_decision(self, decision: Decision) -> Decision:
        self._decisions[decision.decision_id] = decision
        return decision

    def list_decisions(self) -> list[Decision]:
        return list(self._decisions.values())

    def list_audit_entries(self) -> list[dict[str, Any]]:
        return list(self._audit_entries)

    def close(self) -> None:
        """Aucune ressource à libérer pour le stockage en mémoire."""


class SQLAlchemyFactoryStore:
    """Dépôt persistant SQLAlchemy compatible SQLite et PostgreSQL."""

    def __init__(
        self,
        database_url: str = "sqlite:///./smart_factory.db",
        *,
        schema: str | None = None,
    ):
        self.database_url = database_url
        self.schema = schema
        self.engine = create_db_engine(database_url, schema=schema)
        self._session_factory = create_session_factory(self.engine)
        Base.metadata.create_all(self.engine)

    def _audit(
        self,
        session,
        entity_type: str,
        entity_id: str,
        action: str,
        payload: dict[str, Any],
    ) -> None:
        session.add(
            AuditRecord(
                audit_id=str(uuid4()),
                entity_type=entity_type,
                entity_id=entity_id,
                action=action,
                payload=payload,
            )
        )

    def _commit(self, session) -> None:
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise StoreIntegrityError(
                "Contrainte d'intégrité violée lors de l'enregistrement."
            ) from exc
        except SQLAlchemyError as exc:
            session.rollback()
            raise StoreIntegrityError(
                "Erreur de persistance lors de la transaction."
            ) from exc

    def _lock_schedule_writes(self, session) -> None:
        if self.engine.dialect.name == "postgresql":
            session.execute(text("SELECT pg_advisory_xact_lock(18762481)"))
        elif self.engine.dialect.name == "sqlite":
            session.execute(text("BEGIN IMMEDIATE"))

    def add_machine(self, machine: Machine) -> Machine:
        with self._session_factory() as session:
            existing = session.get(MachineRecord, machine.machine_id)
            payload = machine.model_dump(mode="json")
            if existing is None:
                session.add(
                    MachineRecord(machine_id=machine.machine_id, payload=payload)
                )
                action = "created"
            else:
                existing.payload = payload
                existing.updated_at = datetime.now(timezone.utc)
                action = "updated"
            self._audit(
                session,
                "machine",
                machine.machine_id,
                action,
                {"status": machine.status.value},
            )
            self._commit(session)
        return machine

    def get_machine(self, machine_id: str) -> Machine:
        with self._session_factory() as session:
            record = session.get(MachineRecord, machine_id)
            if record is None:
                raise EntityNotFoundError(f"Machine introuvable : {machine_id}")
            return Machine.model_validate(record.payload)

    def list_machines(self) -> list[Machine]:
        with self._session_factory() as session:
            rows = session.scalars(select(MachineRecord)).all()
            return [Machine.model_validate(row.payload) for row in rows]

    def add_order(self, order: ProductionOrder) -> ProductionOrder:
        with self._session_factory() as session:
            existing = session.get(ProductionOrderRecord, order.order_id)
            payload = order.model_dump(mode="json")
            if existing is None:
                session.add(
                    ProductionOrderRecord(order_id=order.order_id, payload=payload)
                )
                action = "created"
            else:
                existing.payload = payload
                existing.updated_at = datetime.now(timezone.utc)
                action = "updated"
            self._audit(session, "order", order.order_id, action, {})
            self._commit(session)
        return order

    def list_orders(self) -> list[ProductionOrder]:
        with self._session_factory() as session:
            rows = session.scalars(select(ProductionOrderRecord)).all()
            return [ProductionOrder.model_validate(row.payload) for row in rows]

    def add_operation(
        self,
        operation: ProductionOperation,
    ) -> ProductionOperation:
        with self._session_factory() as session:
            if session.get(ProductionOrderRecord, operation.order_id) is None:
                raise EntityNotFoundError(
                    f"Commande introuvable : {operation.order_id}"
                )
            existing = session.get(ProductionOperationRecord, operation.operation_id)
            payload = operation.model_dump(mode="json")
            if existing is None:
                session.add(
                    ProductionOperationRecord(
                        operation_id=operation.operation_id,
                        order_id=operation.order_id,
                        payload=payload,
                    )
                )
                action = "created"
            else:
                existing.order_id = operation.order_id
                existing.payload = payload
                action = "updated"
            self._audit(
                session,
                "operation",
                operation.operation_id,
                action,
                {"order_id": operation.order_id},
            )
            self._commit(session)
        return operation

    def list_operations(self) -> list[ProductionOperation]:
        with self._session_factory() as session:
            rows = session.scalars(select(ProductionOperationRecord)).all()
            return [ProductionOperation.model_validate(row.payload) for row in rows]

    def optimize(self, start_time: str) -> ProductionSchedule:
        start = datetime.fromisoformat(start_time)
        schedule = create_schedule(
            orders=self.list_orders(),
            operations=self.list_operations(),
            machines=self.list_machines(),
            start_time=start,
        )
        self.set_current_schedule(schedule, reason="optimize")
        return schedule

    def list_schedules(self) -> list[ProductionSchedule]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(ScheduleRecord).order_by(ScheduleRecord.version.asc())
            ).all()
            return [ProductionSchedule.model_validate(row.payload) for row in rows]

    def get_current_schedule(self) -> ProductionSchedule | None:
        with self._session_factory() as session:
            row = session.scalars(
                select(ScheduleRecord).order_by(ScheduleRecord.version.desc()).limit(1)
            ).first()
            if row is None:
                return None
            return ProductionSchedule.model_validate(row.payload)

    def get_current_schedule_version(self) -> dict[str, str | int]:
        with self._session_factory() as session:
            row = session.scalars(
                select(ScheduleRecord).order_by(ScheduleRecord.version.desc()).limit(1)
            ).first()
            if row is None:
                raise ScheduleNotFoundError("Aucun planning courant disponible.")
            return {"schedule_id": row.schedule_id, "version": row.version}

    def set_current_schedule(
        self,
        schedule: ProductionSchedule,
        *,
        reason: str = "manual",
        audit_context: dict[str, Any] | None = None,
    ) -> None:
        with self._session_factory() as session:
            self._lock_schedule_writes(session)
            max_version = session.scalar(select(func.max(ScheduleRecord.version)))
            next_version = (max_version or 0) + 1
            session.add(
                ScheduleRecord(
                    schedule_id=schedule.schedule_id,
                    version=next_version,
                    reason=reason,
                    payload=schedule.model_dump(mode="json"),
                    total_delay_minutes=schedule.total_delay_minutes,
                )
            )
            audit_payload: dict[str, Any] = {
                "version": next_version,
                "total_delay_minutes": schedule.total_delay_minutes,
            }
            if audit_context:
                audit_payload.update(audit_context)
            self._audit(
                session,
                "schedule",
                schedule.schedule_id,
                reason,
                audit_payload,
            )
            self._commit(session)

    def apply_approved_schedule(
        self,
        schedule: ProductionSchedule,
        decision: Decision,
        *,
        alert_id: str,
        proposal_id: str,
        parent_schedule_id: str,
        expected_version: int,
    ) -> bool:
        """Publie une version et journalise la décision dans la transaction.

        Le booléen indique si cette invocation a créé la version.
        """
        if not all((alert_id, proposal_id, parent_schedule_id)):
            raise ValueError("Les références métier sont requises.")
        if decision.status != DecisionStatus.APPROVED or not decision.approved_by:
            raise ValueError("La décision doit être approuvée.")
        if (
            decision.alert_id != alert_id
            or decision.selected_proposal_id != proposal_id
        ):
            raise ValueError("La décision ne correspond pas au planning.")
        try:
            with self._session_factory() as session, session.begin():
                self._lock_schedule_writes(session)

                prior = session.get(DecisionRecord, decision.decision_id)
                if prior is not None:
                    if (
                        prior.payload.get("published_schedule_id")
                        == schedule.schedule_id
                    ):
                        existing = session.get(ScheduleRecord, schedule.schedule_id)
                        if (
                            existing is not None
                            and existing.payload == schedule.model_dump(mode="json")
                        ):
                            return False
                    raise ScheduleConflictError(
                        "Décision déjà utilisée avec un autre planning."
                    )

                current = session.scalars(
                    select(ScheduleRecord)
                    .order_by(ScheduleRecord.version.desc())
                    .limit(1)
                ).first()
                if (
                    current is None
                    or current.schedule_id != parent_schedule_id
                    or current.version != expected_version
                ):
                    raise ScheduleConflictError("Le planning courant a changé.")
                if session.get(ScheduleRecord, schedule.schedule_id) is not None:
                    raise ScheduleConflictError("Identifiant de planning déjà utilisé.")

                version = current.version + 1
                context = {
                    "alert_id": alert_id,
                    "decision_id": decision.decision_id,
                    "proposal_id": proposal_id,
                    "parent_schedule_id": parent_schedule_id,
                    "version": version,
                    "total_delay_minutes": schedule.total_delay_minutes,
                    "simulated": True,
                }
                session.add(
                    ScheduleRecord(
                        schedule_id=schedule.schedule_id,
                        version=version,
                        reason="approved_proposal",
                        payload=schedule.model_dump(mode="json"),
                        total_delay_minutes=schedule.total_delay_minutes,
                    )
                )
                session.add(
                    DecisionRecord(
                        decision_id=decision.decision_id,
                        payload={
                            **decision.model_dump(mode="json"),
                            "published_schedule_id": schedule.schedule_id,
                        },
                    )
                )
                self._audit(
                    session,
                    "schedule",
                    schedule.schedule_id,
                    "approved_proposal",
                    context,
                )
            return True
        except (IntegrityError, SQLAlchemyError) as exc:
            raise StoreIntegrityError("Publication du planning impossible.") from exc

    def require_current_schedule(self) -> ProductionSchedule:
        current = self.get_current_schedule()
        if current is None:
            raise ScheduleNotFoundError("Aucun planning courant disponible.")
        return current

    def add_negotiation_request(
        self,
        request: NegotiationRequest,
    ) -> NegotiationRequest:
        with self._session_factory() as session:
            session.merge(
                NegotiationRequestRecord(
                    request_id=request.request_id,
                    payload=request.model_dump(mode="json"),
                )
            )
            self._commit(session)
        return request

    def list_negotiation_requests(self) -> list[NegotiationRequest]:
        with self._session_factory() as session:
            rows = session.scalars(select(NegotiationRequestRecord)).all()
            return [NegotiationRequest.model_validate(row.payload) for row in rows]

    def add_alert(self, alert: AnomalyAlert) -> AnomalyAlert:
        with self._session_factory() as session:
            session.merge(
                AnomalyAlertRecord(
                    alert_id=alert.alert_id,
                    payload=alert.model_dump(mode="json"),
                )
            )
            self._commit(session)
        return alert

    def list_alerts(self) -> list[AnomalyAlert]:
        with self._session_factory() as session:
            rows = session.scalars(select(AnomalyAlertRecord)).all()
            return [AnomalyAlert.model_validate(row.payload) for row in rows]

    def add_proposal(self, proposal: Proposal) -> Proposal:
        with self._session_factory() as session:
            session.merge(
                ProposalRecord(
                    proposal_id=proposal.proposal_id,
                    payload=proposal.model_dump(mode="json"),
                )
            )
            self._commit(session)
        return proposal

    def list_proposals(self) -> list[Proposal]:
        with self._session_factory() as session:
            rows = session.scalars(select(ProposalRecord)).all()
            return [Proposal.model_validate(row.payload) for row in rows]

    def add_decision(self, decision: Decision) -> Decision:
        with self._session_factory() as session:
            session.merge(
                DecisionRecord(
                    decision_id=decision.decision_id,
                    payload=decision.model_dump(mode="json"),
                )
            )
            self._commit(session)
        return decision

    def list_decisions(self) -> list[Decision]:
        with self._session_factory() as session:
            rows = session.scalars(select(DecisionRecord)).all()
            return [Decision.model_validate(row.payload) for row in rows]

    def list_audit_entries(self) -> list[dict[str, Any]]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(AuditRecord).order_by(AuditRecord.created_at.desc())
            ).all()
            return [
                {
                    "audit_id": row.audit_id,
                    "entity_type": row.entity_type,
                    "entity_id": row.entity_id,
                    "action": row.action,
                    "payload": row.payload,
                    "created_at": row.created_at.isoformat(),
                }
                for row in rows
            ]

    def close(self) -> None:
        self.engine.dispose()
