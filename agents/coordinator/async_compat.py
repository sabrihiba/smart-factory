import asyncio
from collections.abc import Callable, Coroutine
from typing import Any, ParamSpec, TypeVar

Parameters = ParamSpec("Parameters")
Result = TypeVar("Result")


def run_sync(
    operation: Callable[Parameters, Coroutine[Any, Any, Result]],
    *args: Parameters.args,
    **kwargs: Parameters.kwargs,
) -> Result:
    """Run a legacy entry point from a thread without an event loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        pass
    else:
        raise RuntimeError("Use the coordinator's async API inside an event loop.")

    return asyncio.run(operation(*args, **kwargs))


class BlockingCallAdapter:
    """Serialize blocking calls for a dependency used on one event loop."""

    def __init__(self) -> None:
        self._slot = asyncio.Semaphore(1)
        self._worker: asyncio.Task[Any] | None = None

    async def call(
        self,
        operation: Callable[Parameters, Result],
        *args: Parameters.args,
        **kwargs: Parameters.kwargs,
    ) -> Result:
        await self._slot.acquire()
        worker = asyncio.create_task(asyncio.to_thread(operation, *args, **kwargs))
        self._worker = worker
        worker.add_done_callback(self._release_worker)
        return await asyncio.shield(worker)

    def _release_worker(self, worker: asyncio.Task[Any]) -> None:
        self._worker = None
        self._slot.release()
        if not worker.cancelled():
            # Retrieve failures even if the caller stopped waiting.
            worker.exception()
