"""Persistance SQLAlchemy compatible SQLite (local/tests) et PostgreSQL."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    Engine,
    Float,
    ForeignKey,
    Integer,
    String,
    create_engine,
)
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    mapped_column,
    relationship,
    sessionmaker,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Base commune des modèles SQLAlchemy du backend Zakaria."""


class MachineRecord(Base):
    __tablename__ = "machines"

    machine_id: Mapped[str] = mapped_column(String, primary_key=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        onupdate=_utcnow,
    )


class ProductionOrderRecord(Base):
    __tablename__ = "production_orders"

    order_id: Mapped[str] = mapped_column(String, primary_key=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        onupdate=_utcnow,
    )


class ProductionOperationRecord(Base):
    __tablename__ = "production_operations"

    operation_id: Mapped[str] = mapped_column(String, primary_key=True)
    order_id: Mapped[str] = mapped_column(
        String,
        ForeignKey("production_orders.order_id"),
        nullable=False,
    )
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    order: Mapped[ProductionOrderRecord] = relationship()


class ScheduleRecord(Base):
    __tablename__ = "production_schedules"

    schedule_id: Mapped[str] = mapped_column(String, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    reason: Mapped[str] = mapped_column(String, nullable=False, default="manual")
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    total_delay_minutes: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
    )


class NegotiationRequestRecord(Base):
    __tablename__ = "negotiation_requests"

    request_id: Mapped[str] = mapped_column(String, primary_key=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
    )


class AnomalyAlertRecord(Base):
    __tablename__ = "anomaly_alerts"

    alert_id: Mapped[str] = mapped_column(String, primary_key=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
    )


class ProposalRecord(Base):
    __tablename__ = "proposals"

    proposal_id: Mapped[str] = mapped_column(String, primary_key=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
    )


class DecisionRecord(Base):
    __tablename__ = "decisions"

    decision_id: Mapped[str] = mapped_column(String, primary_key=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
    )


class AuditRecord(Base):
    __tablename__ = "audit_entries"

    audit_id: Mapped[str] = mapped_column(String, primary_key=True)
    entity_type: Mapped[str] = mapped_column(String, nullable=False)
    entity_id: Mapped[str] = mapped_column(String, nullable=False)
    action: Mapped[str] = mapped_column(String, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
    )


def create_db_engine(
    database_url: str = "sqlite:///./smart_factory.db",
    *,
    schema: str | None = None,
) -> Engine:
    """Crée un moteur SQLAlchemy configuré pour SQLite ou PostgreSQL."""
    is_sqlite = database_url.startswith("sqlite")
    kwargs: dict[str, Any] = {"pool_pre_ping": not is_sqlite}

    if is_sqlite:
        database_path = database_url.removeprefix("sqlite:///")
        if database_path and database_path != ":memory:" and "/" in database_path:
            Path(database_path).parent.mkdir(parents=True, exist_ok=True)
        kwargs["connect_args"] = {"check_same_thread": False}
    elif schema:
        kwargs["execution_options"] = {"schema_translate_map": {None: schema}}

    return create_engine(database_url, **kwargs)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Crée une fabrique de sessions liée à un moteur unique."""
    return sessionmaker(bind=engine, expire_on_commit=False)


def create_local_database(
    database_url: str = "sqlite:///./smart_factory.db",
) -> tuple[Engine, Session]:
    """Crée un moteur et une session SQLite locale de développement."""
    engine = create_db_engine(database_url)
    Base.metadata.create_all(engine)
    return engine, Session(engine)


@contextmanager
def local_session(
    database_url: str = "sqlite:///./smart_factory.db",
) -> Iterator[Session]:
    """Fournit une session transactionnelle locale et libère le moteur."""
    engine = create_db_engine(database_url)
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()
