"""Persistance SQLite locale indépendante des services externes."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import JSON, DateTime, Float, ForeignKey, String, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship


class Base(DeclarativeBase):
    """Base commune des modèles SQLAlchemy locaux."""


class MachineRecord(Base):
    __tablename__ = "machines"

    machine_id: Mapped[str] = mapped_column(String, primary_key=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )


class ProductionOrderRecord(Base):
    __tablename__ = "production_orders"

    order_id: Mapped[str] = mapped_column(String, primary_key=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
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
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    total_delay_minutes: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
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
        default=lambda: datetime.now(timezone.utc),
    )


def create_local_database(
    database_url: str = "sqlite:///./smart_factory.db",
) -> tuple[Any, Session]:
    """Crée un moteur et une session SQLite locale de développement."""
    if database_url.startswith("sqlite"):
        database_path = database_url.removeprefix("sqlite:///")
        if database_path and "/" in database_path:
            Path(database_path).parent.mkdir(parents=True, exist_ok=True)

    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    return engine, Session(engine)


@contextmanager
def local_session(
    database_url: str = "sqlite:///./smart_factory.db",
) -> Iterator[Session]:
    """Fournit une session transactionnelle locale à un repository."""
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
