import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from sqlite3 import Error as SqliteError
from uuid import UUID, uuid4

import aiosqlite
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

from shared import enums, schemas
from shared.schemas import ProposedAction, ScheduleAssignment

MODELS = (
    schemas.AgentMessage,
    schemas.AnomalyAlert,
    schemas.Decision,
    schemas.Machine,
    schemas.ProductionOperation,
    schemas.ProductionOrder,
    schemas.ProductionSchedule,
    schemas.Proposal,
    schemas.SensorReading,
    ProposedAction,
    ScheduleAssignment,
)
ENUMS = (
    enums.ActionType,
    enums.AgentType,
    enums.DecisionStatus,
    enums.MachineStatus,
    enums.MessageType,
    enums.OrderPriority,
    enums.OrderStatus,
    enums.ProposalStatus,
    enums.Severity,
)


class WorkflowStorageError(RuntimeError):
    """Unable to read or store a local workflow checkpoint."""


class WorkflowConflict(ValueError):
    """A start or resume request is incompatible with the thread state."""


def checkpoint_serializer() -> JsonPlusSerializer:
    return JsonPlusSerializer(
        allowed_msgpack_modules=[
            (item.__module__, item.__name__) for item in MODELS + ENUMS
        ]
    )


def new_thread_id() -> str:
    return str(uuid4())


def thread_config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": str(UUID(thread_id))}}


@asynccontextmanager
async def sqlite_checkpointer(database: str | Path):
    """Open the local checkpoint file for the lifetime of the graph."""
    try:
        async with aiosqlite.connect(str(database)) as connection:
            saver = AsyncSqliteSaver(connection, serde=checkpoint_serializer())
            await saver.setup()
            yield saver
    except SqliteError as exc:
        raise WorkflowStorageError(
            "Local SQLite checkpoint storage is unavailable."
        ) from exc


class WorkflowRunner:
    """Serialize starts and resumes in the coordinator process."""

    def __init__(self, graph):
        self.graph = graph
        self._lock = asyncio.Lock()

    async def snapshot(self, thread_id: str):
        try:
            return await self.graph.aget_state(thread_config(thread_id))
        except SqliteError as exc:
            raise WorkflowStorageError(
                "Unable to load the workflow checkpoint."
            ) from exc

    async def start(self, thread_id: str, state: dict):
        async with self._lock:
            if (await self.snapshot(thread_id)).values:
                raise WorkflowConflict("Workflow thread already exists.")
            return await self._invoke(state, thread_id)

    async def resume(self, thread_id: str, value: dict | None = None):
        async with self._lock:
            if not (await self.snapshot(thread_id)).next:
                raise WorkflowConflict("Workflow thread has no pending step.")
            return await self._invoke(
                Command(resume=value) if value is not None else None, thread_id
            )

    async def history(self, thread_id: str, *, limit: int = 100):
        if not 1 <= limit <= 1000:
            raise ValueError("History limit must be between 1 and 1000.")
        try:
            return [
                item
                async for item in self.graph.aget_state_history(
                    thread_config(thread_id), limit=limit
                )
            ]
        except SqliteError as exc:
            raise WorkflowStorageError("Unable to load workflow history.") from exc

    async def _invoke(self, value, thread_id: str):
        try:
            return await self.graph.ainvoke(value, thread_config(thread_id))
        except SqliteError as exc:
            raise WorkflowStorageError(
                "Unable to write a workflow checkpoint."
            ) from exc
