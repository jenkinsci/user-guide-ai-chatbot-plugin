import asyncio
import gc

import pytest

from services.runs import ChatBusyError, ChatRun, ChatRuns


def agent_job(log: list, started: asyncio.Event | None = None, cleanup_delay=0.0):
    """A run whose agent waits until it is cancelled, then takes a while to clean up."""

    async def job(run: ChatRun):
        async def agent():
            try:
                if started is not None:
                    started.set()
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                log.append("agent cancelled")
                await asyncio.sleep(cleanup_delay)
                log.append("agent cleaned up")
                raise

        stopped = await run.run_agent(agent)
        log.append(f"saved, stopped={stopped}")

    return job


async def test_stop_waits_until_the_stopped_answer_is_saved():
    runs, log, started = ChatRuns(), [], asyncio.Event()
    async with runs.lock(1):
        runs.start(1, 10, agent_job(log, started))
    await started.wait()

    async with runs.lock(1):
        run = await runs.stop(1)

    assert run is not None and not run.failed

    assert log == ["agent cancelled", "agent cleaned up", "saved, stopped=True"]
    assert not runs.is_answering(1)


async def test_a_second_stop_does_not_cut_the_cleanup_short():
    runs, log, started = ChatRuns(), [], asyncio.Event()
    run = runs.start(1, 10, agent_job(log, started, cleanup_delay=0.05))
    await started.wait()

    run.request_stop()
    await asyncio.sleep(0.01)
    run.request_stop()
    await run.finished.wait()

    assert log == ["agent cancelled", "agent cleaned up", "saved, stopped=True"]


async def test_stop_before_the_agent_starts_still_reaches_the_agent():
    runs, log = ChatRuns(), []
    run = runs.start(1, 10, agent_job(log))

    run.request_stop()
    await run.finished.wait()

    assert log == ["agent cancelled", "agent cleaned up", "saved, stopped=True"]


async def test_leaving_the_stream_does_not_stop_the_run():
    runs, release = ChatRuns(), asyncio.Event()

    async def job(run: ChatRun):
        run.emit({"event": "started"})
        await release.wait()
        run.emit({"event": "done"})

    run = runs.start(1, 10, job)
    events = run.events()
    assert await anext(events) == {"event": "started"}
    await events.aclose()

    release.set()
    await run.finished.wait()
    assert [e async for e in run.events()] == [{"event": "done"}]


async def test_a_chat_runs_one_answer_at_a_time():
    runs, started = ChatRuns(), asyncio.Event()
    runs.start(1, 10, agent_job([], started))
    await started.wait()

    with pytest.raises(ChatBusyError):
        runs.start(1, 11, agent_job([]))
    runs.start(2, 12, agent_job([]))

    await runs.shutdown()
    assert not runs.is_answering(1) and not runs.is_answering(2)


async def test_stop_with_nothing_running():
    assert await ChatRuns().stop(1) is None


async def test_a_stop_for_an_answer_that_was_replaced_leaves_the_new_one_running():
    runs, log, started = ChatRuns(), [], asyncio.Event()
    async with runs.lock(1):
        runs.start(1, 11, agent_job(log, started))
    await started.wait()

    async with runs.lock(1):
        assert await runs.stop(1, qa_pair_id=10) is None
    assert runs.is_answering(1) and log == []

    async with runs.lock(1):
        assert await runs.stop(1, qa_pair_id=11) is not None
    assert log[-1] == "saved, stopped=True"


async def test_waiting_request_shares_chat_lock():
    runs = ChatRuns()
    order = []

    async def waiter():
        async with runs.lock(1):
            order.append("waiter")

    async with runs.lock(1):
        waiting = asyncio.create_task(waiter())
        await asyncio.sleep(0)
        order.append("holder")
    await waiting

    assert order == ["holder", "waiter"]


async def test_unused_chat_lock_is_dropped():
    runs = ChatRuns()
    async with runs.lock(1):
        pass
    gc.collect()

    assert 1 not in runs._locks
