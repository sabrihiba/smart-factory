import pytest
from langgraph.checkpoint.memory import InMemorySaver

from agents.coordinator.reactive_agent import ReactiveCoordinatorAgent
from agents.mocks import MockPlanningAgent, MockResourceAgent, MockSupervisionAgent
from examples.langgraph_demo import create_initial_state
from orchestration.graph import create_industrial_graph
from orchestration.persistence import (
    WorkflowConflict,
    WorkflowRunner,
    WorkflowStorageError,
    checkpoint_serializer,
    new_thread_id,
    sqlite_checkpointer,
)
from shared.enums import Severity


@pytest.fixture
def anyio_backend():
    return "asyncio"


def workflow(saver):
    graph = create_industrial_graph(
        MockSupervisionAgent(Severity.CRITICAL),
        ReactiveCoordinatorAgent(),
        MockPlanningAgent(),
        MockResourceAgent(),
        checkpointer=saver,
        interrupt_before=["planning"],
    )
    return WorkflowRunner(graph)


@pytest.mark.anyio
async def test_sqlite_restart_recovers_typed_state_and_message_history(tmp_path):
    path = tmp_path / "workflows.sqlite3"
    thread_id = new_thread_id()
    async with sqlite_checkpointer(path) as saver:
        first = workflow(saver)
        paused = await first.start(thread_id, create_initial_state())
        assert (await first.snapshot(thread_id)).next == ("planning",)
        decision_id = paused["decision"].decision_id

    async with sqlite_checkpointer(path) as saver:
        resumed = workflow(saver)
        with pytest.raises(WorkflowConflict):
            await resumed.start(thread_id, create_initial_state())
        assert (await resumed.snapshot(new_thread_id())).values == {}
        completed = await resumed.resume(thread_id)
        assert completed["decision"].decision_id == decision_id
        assert len(completed["message_history"]) == 6
        assert len(await resumed.history(thread_id)) > 2
        with pytest.raises(WorkflowConflict):
            await resumed.resume(thread_id)


@pytest.mark.anyio
async def test_memory_checkpoint_isolates_interrupted_threads():
    runner = workflow(InMemorySaver(serde=checkpoint_serializer()))
    one, two = new_thread_id(), new_thread_id()
    await runner.start(one, create_initial_state())
    await runner.start(two, create_initial_state())
    first = await runner.resume(one)
    second = await runner.snapshot(two)
    assert first["correlation_id"] != second.values["correlation_id"]
    assert second.next == ("planning",)


@pytest.mark.anyio
async def test_database_open_error_is_reported(tmp_path):
    with pytest.raises(WorkflowStorageError):
        async with sqlite_checkpointer(tmp_path / "uncreated" / "workflow.db"):
            pytest.fail("opening the absent parent should fail")
