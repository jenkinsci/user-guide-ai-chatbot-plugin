import asyncio
import weakref
from collections import deque
from typing import AsyncIterator, Awaitable, Callable


class ChatBusyError(Exception):
    """Raised when a chat already has an answer being generated."""


class ChatRun:
    """
    One answer being generated for a chat.
    The run outlives the request that started it, so a closed tab or a dropped
    connection does not interrupt it. Only stop() cancels the agent.
    """

    def __init__(self, chat_id: int, qa_pair_id: int) -> None:
        self.chat_id = chat_id
        self.qa_pair_id = qa_pair_id
        self.finished = asyncio.Event()
        # The agent failed, or the answer or the agent memory could not be saved
        self.failed = False
        self.task: asyncio.Task | None = None
        self._events: asyncio.Queue[dict | None] = asyncio.Queue()
        self._agent_task: asyncio.Task | None = None
        self._agent_started = False
        self._stop_requested = False

    def emit(self, event: dict) -> None:
        self._events.put_nowait(event)

    def fail(self) -> None:
        self.failed = True
        self.emit({"event": "error", "detail": "Generation failed"})

    async def events(self) -> AsyncIterator[dict]:
        while (event := await self._events.get()) is not None:
            yield event

    async def run_agent(self, job: Callable[[], Awaitable[None]]) -> bool:
        """
        Runs the agent part of the answer in its own task so stop() can cancel it.
        Returns True if the agent was stopped. Other exceptions are re-raised.
        """
        self._agent_task = asyncio.create_task(self._agent(job))
        # asyncio.wait never cancels the task it waits on
        await asyncio.wait({self._agent_task})
        if self._agent_task.cancelled():
            return True
        self._agent_task.result()
        return False

    async def _agent(self, job: Callable[[], Awaitable[None]]) -> None:
        self._agent_started = True
        if self._stop_requested:
            # Stop arrived before this task got to run. Cancelling here lands the
            # CancelledError inside the agent, so it records the stopped turn.
            asyncio.current_task().cancel()  # type: ignore[union-attr]
        await job()

    def request_stop(self) -> None:
        # Cancel at most once: a second cancel cuts short LangGraph's checkpoint drain
        if self._stop_requested:
            return
        self._stop_requested = True
        if self._agent_started and self._agent_task is not None:
            self._agent_task.cancel()

    async def stop(self) -> None:
        self.request_stop()
        await self.finished.wait()

    def _close(self) -> None:
        self._events.put_nowait(None)
        self.finished.set()


class ChatRuns:
    """
    Tracks the answer being generated for each chat.
    Anything that starts a run or changes a chat's history takes the chat's lock first.
    Lives in memory, so it assumes a single worker process.
    """

    def __init__(self) -> None:
        self._runs: dict[int, ChatRun] = {}
        # A targeted Stop may still be waiting for the lock when a run fails.
        # Keep only recent IDs so completed runs and their streams can be freed.
        self._recent_failures: deque[tuple[int, int]] = deque(maxlen=256)
        # Unused chat locks get garbage collected
        self._locks: weakref.WeakValueDictionary[int, asyncio.Lock] = (
            weakref.WeakValueDictionary()
        )

    def lock(self, chat_id: int) -> asyncio.Lock:
        lock = self._locks.get(chat_id)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[chat_id] = lock
        return lock

    def is_answering(self, chat_id: int) -> bool:
        return chat_id in self._runs

    def start(
        self,
        chat_id: int,
        qa_pair_id: int,
        job: Callable[[ChatRun], Awaitable[None]],
    ) -> ChatRun:
        """Starts a run. The caller must hold the chat's lock."""
        if chat_id in self._runs:
            raise ChatBusyError(chat_id)
        run = ChatRun(chat_id, qa_pair_id)
        self._runs[chat_id] = run
        # Keep a reference so the task is not garbage collected mid-run
        run.task = asyncio.create_task(self._drive(run, job))
        return run

    async def stop(self, chat_id: int, qa_pair_id: int | None = None) -> ChatRun | None:
        """
        Stops the chat's run and waits until it has finished. If the returned run has
        failed, its answer or agent memory may not be saved completely.
        With qa_pair_id, only the run of that turn is stopped, so a stop meant for an
        answer that was already replaced cannot stop the new one.
        The caller must hold the chat's lock. Returns None if nothing was stopped.
        """
        run = self._runs.get(chat_id)
        if run is None or (qa_pair_id is not None and run.qa_pair_id != qa_pair_id):
            return None
        await run.stop()
        return run

    def recently_failed(self, chat_id: int, qa_pair_id: int) -> bool:
        return (chat_id, qa_pair_id) in self._recent_failures

    async def shutdown(self) -> None:
        runs = list(self._runs.values())
        for run in runs:
            run.request_stop()
        await asyncio.gather(*(run.finished.wait() for run in runs))

    async def _drive(
        self, run: ChatRun, job: Callable[[ChatRun], Awaitable[None]]
    ) -> None:
        try:
            await job(run)
        except Exception as error:
            print(f"[-] Run for chat {run.chat_id} failed: {error}")
            run.fail()
        finally:
            if run.failed:
                self._recent_failures.append((run.chat_id, run.qa_pair_id))
            if self._runs.get(run.chat_id) is run:
                del self._runs[run.chat_id]
            run._close()
