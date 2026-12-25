from datetime import datetime, timedelta, timezone

import pytest
from alembic.config import Config
from sqlalchemy import inspect

from alembic import command
from backend.database import (
    MachineRecord,
    create_local_database,
)
from backend.services import (
    EntityNotFoundError,
    ScheduleNotFoundError,
    SQLAlchemyFactoryStore,
    StoreIntegrityError,
)
from optimization.dynamic_replanner import replan_after_incident
from shared.schemas import Machine, ProductionOperation, ProductionOrder

START = datetime(2026, 12, 12, 8, 0, tzinfo=timezone.utc)


def test_create_and_persist_local_machine(tmp_path):
    database_path = tmp_path / "factory.db"
    engine, session = create_local_database(
        f"sqlite:///{database_path.as_posix()}"
    )

    record = MachineRecord(
        machine_id="M1",
        payload={
            "machine_id": "M1",
            "name": "Machine fictive",
        },
    )
    session.add(record)
    session.commit()

    loaded = session.get(MachineRecord, "M1")

    assert loaded is not None
    assert loaded.payload["name"] == "Machine fictive"
    session.close()
    engine.dispose()


def test_sqlalchemy_store_persists_across_restart_and_replans(tmp_path):
    db_url = f"sqlite:///{(tmp_path / 'persisted.db').as_posix()}"
    store = SQLAlchemyFactoryStore(db_url)
    try:
        m1 = Machine(
            machine_id="M1",
            name="Assemblage 1",
            station="A",
            compatible_operations=["assembly"],
            capacity=100,
        )
        m2 = Machine(
            machine_id="M2",
            name="Assemblage 2",
            station="B",
            compatible_operations=["assembly"],
            capacity=100,
        )
        order = ProductionOrder(
            order_id="ORD-1",
            product_type="P1",
            quantity=1,
            deadline=START + timedelta(hours=2),
        )
        op = ProductionOperation(
            operation_id="OP-1",
            order_id="ORD-1",
            operation_type="assembly",
            sequence=1,
            duration_minutes=30,
            compatible_machine_ids=["M1", "M2"],
        )

        store.add_machine(m1)
        store.add_machine(m2)
        store.add_order(order)
        store.add_operation(op)
        initial = store.optimize(START.isoformat())
        replanned = replan_after_incident(
            orders=store.list_orders(),
            operations=store.list_operations(),
            machines=store.list_machines(),
            current_schedule=initial,
            incident_machine_id="M1",
            completed_operation_ids=set(),
            now=START,
        )
        store.set_current_schedule(replanned, reason="replan")
    finally:
        store.close()

    reloaded = SQLAlchemyFactoryStore(db_url)
    try:
        assert len(reloaded.list_machines()) == 2
        assert reloaded.get_machine("M1").name == "Assemblage 1"
        assert len(reloaded.list_orders()) == 1
        assert len(reloaded.list_operations()) == 1
        schedules = reloaded.list_schedules()
        assert len(schedules) == 2
        assert reloaded.require_current_schedule().schedule_id == replanned.schedule_id
        assert (
            reloaded.require_current_schedule().assignments[0].machine_id == "M2"
        )
        assert len(reloaded.list_audit_entries()) >= 6
    finally:
        reloaded.close()


def test_sqlalchemy_store_missing_references_and_rollback(tmp_path):
    db_url = f"sqlite:///{(tmp_path / 'rollback.db').as_posix()}"
    store = SQLAlchemyFactoryStore(db_url)
    try:
        with pytest.raises(ScheduleNotFoundError):
            store.require_current_schedule()

        with pytest.raises(EntityNotFoundError):
            store.get_machine("UNKNOWN")

        orphan_op = ProductionOperation(
            operation_id="OP-ORPHAN",
            order_id="MISSING-ORDER",
            operation_type="assembly",
            sequence=1,
            duration_minutes=15,
            compatible_machine_ids=["M1"],
        )
        with pytest.raises(EntityNotFoundError):
            store.add_operation(orphan_op)

        # Duplicate schedule_id must roll back cleanly without corrupting state
        from shared.schemas import ProductionSchedule

        s1 = ProductionSchedule(schedule_id="DUP-1", assignments=[])
        store.set_current_schedule(s1, reason="test")
        with pytest.raises(StoreIntegrityError):
            store.set_current_schedule(s1, reason="duplicate")

        assert len(store.list_schedules()) == 1
    finally:
        store.close()


def test_alembic_upgrade_and_downgrade_on_temp_sqlite(tmp_path, monkeypatch):
    db_url = f"sqlite:///{(tmp_path / 'alembic_test.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.delenv("DATABASE_SCHEMA", raising=False)

    alembic_cfg = Config("alembic.ini")
    command.upgrade(alembic_cfg, "head")

    from sqlalchemy import create_engine

    engine = create_engine(db_url)
    try:
        tables = set(inspect(engine).get_table_names())
        expected = {
            "machines",
            "production_orders",
            "production_operations",
            "production_schedules",
            "negotiation_requests",
            "anomaly_alerts",
            "proposals",
            "decisions",
            "audit_entries",
        }
        assert expected.issubset(tables)
    finally:
        engine.dispose()

    command.downgrade(alembic_cfg, "base")
