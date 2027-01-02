import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph

from agent.history import (
    Rollback,
    apply_history_options,
    find_rollback_point,
    find_rollback_point_for_turns,
    question_message,
    rewind_memory,
)

CHAT_ID = 7


def build_app(checkpointer: MemorySaver):
    def echo(state: MessagesState) -> dict:
        return {"messages": [AIMessage(f"echo: {state['messages'][-1].content}")]}

    graph = StateGraph(MessagesState)
    graph.add_node("echo", echo)
    graph.add_edge(START, "echo")
    graph.add_edge("echo", END)
    return graph.compile(checkpointer=checkpointer)


async def run_turn(app, checkpointer, text, qa_pair_id, rollback=None):
    config = {"configurable": {"thread_id": str(CHAT_ID)}, "metadata": {}}
    apply_history_options(config, qa_pair_id, rollback)
    await app.ainvoke({"messages": [question_message(text, qa_pair_id)]}, config)


async def history(app) -> list[str]:
    state = await app.aget_state({"configurable": {"thread_id": str(CHAT_ID)}})
    return [m.content for m in state.values.get("messages", [])]


async def test_edit_branches_from_before_the_edited_turn():
    checkpointer = MemorySaver()
    app = build_app(checkpointer)
    await run_turn(app, checkpointer, "first", qa_pair_id=1)
    await run_turn(app, checkpointer, "secret", qa_pair_id=2)

    rollback = await find_rollback_point(checkpointer, CHAT_ID, qa_pair_id=2)
    await run_turn(app, checkpointer, "edited", qa_pair_id=3, rollback=rollback)

    assert await history(app) == ["first", "echo: first", "edited", "echo: edited"]


async def test_next_turn_continues_from_the_new_branch():
    checkpointer = MemorySaver()
    app = build_app(checkpointer)
    await run_turn(app, checkpointer, "first", qa_pair_id=1)
    await run_turn(app, checkpointer, "secret", qa_pair_id=2)
    rollback = await find_rollback_point(checkpointer, CHAT_ID, qa_pair_id=2)
    await run_turn(app, checkpointer, "edited", qa_pair_id=3, rollback=rollback)

    await run_turn(app, checkpointer, "next", qa_pair_id=4)

    assert "secret" not in await history(app)
    assert (await history(app))[-2:] == ["next", "echo: next"]


async def test_editing_a_later_turn_after_an_earlier_edit():
    checkpointer = MemorySaver()
    app = build_app(checkpointer)
    await run_turn(app, checkpointer, "first", qa_pair_id=1)
    await run_turn(app, checkpointer, "secret", qa_pair_id=2)
    rollback = await find_rollback_point(checkpointer, CHAT_ID, qa_pair_id=2)
    await run_turn(app, checkpointer, "edited", qa_pair_id=3, rollback=rollback)
    await run_turn(app, checkpointer, "third", qa_pair_id=4)

    rollback = await find_rollback_point(checkpointer, CHAT_ID, qa_pair_id=4)
    await run_turn(app, checkpointer, "third retried", qa_pair_id=5, rollback=rollback)

    assert await history(app) == [
        "first",
        "echo: first",
        "edited",
        "echo: edited",
        "third retried",
        "echo: third retried",
    ]


async def test_retrying_the_first_turn_starts_from_an_empty_history():
    checkpointer = MemorySaver()
    app = build_app(checkpointer)
    await run_turn(app, checkpointer, "first", qa_pair_id=1)
    await run_turn(app, checkpointer, "second", qa_pair_id=2)

    rollback = await find_rollback_point(checkpointer, CHAT_ID, qa_pair_id=1)
    assert rollback == Rollback(checkpoint_id=None)

    await rewind_memory(checkpointer, CHAT_ID, rollback)
    await run_turn(app, checkpointer, "first again", qa_pair_id=3, rollback=rollback)

    assert await history(app) == ["first again", "echo: first again"]


async def test_untagged_turn_has_no_rollback_point():
    checkpointer = MemorySaver()
    app = build_app(checkpointer)
    await app.ainvoke(
        {"messages": [HumanMessage("old turn")]},
        {"configurable": {"thread_id": str(CHAT_ID)}},
    )

    assert await find_rollback_point(checkpointer, CHAT_ID, qa_pair_id=1) is None


async def test_send_only_tags_the_run():
    config = {"configurable": {"thread_id": str(CHAT_ID)}, "metadata": {}}

    apply_history_options(config, 9, None)

    assert config["metadata"]["qa_pair_id"] == 9
    assert "checkpoint_id" not in config["configurable"]


async def test_a_rewind_keeps_removed_turns_out_even_if_the_edit_run_never_saves():
    checkpointer = MemorySaver()
    app = build_app(checkpointer)
    await run_turn(app, checkpointer, "first", qa_pair_id=1)
    await run_turn(app, checkpointer, "secret", qa_pair_id=2)

    rollback = await find_rollback_point(checkpointer, CHAT_ID, qa_pair_id=2)
    await rewind_memory(checkpointer, CHAT_ID, rollback)
    # The edit's run failed before it saved anything; the user sends again
    await run_turn(app, checkpointer, "next", qa_pair_id=4)

    assert await history(app) == ["first", "echo: first", "next", "echo: next"]


async def test_rewinding_to_before_the_first_turn_empties_the_memory():
    checkpointer = MemorySaver()
    app = build_app(checkpointer)
    await run_turn(app, checkpointer, "secret", qa_pair_id=1)

    rollback = await find_rollback_point(checkpointer, CHAT_ID, qa_pair_id=1)
    await rewind_memory(checkpointer, CHAT_ID, rollback)

    assert await history(app) == []


async def test_retrying_a_turn_that_never_reached_memory_also_removes_the_later_turns():
    checkpointer = MemorySaver()
    app = build_app(checkpointer)
    await run_turn(app, checkpointer, "first", qa_pair_id=1)
    # The run of qa 2 failed before it saved anything
    await run_turn(app, checkpointer, "later", qa_pair_id=3)

    rollback = await find_rollback_point_for_turns(checkpointer, CHAT_ID, [2, 3], {})
    await rewind_memory(checkpointer, CHAT_ID, rollback)
    await run_turn(app, checkpointer, "retried", qa_pair_id=4, rollback=rollback)

    assert await history(app) == ["first", "echo: first", "retried", "echo: retried"]


async def test_a_first_turn_that_never_reached_memory_rolls_back_to_empty():
    checkpointer = MemorySaver()
    app = build_app(checkpointer)
    await run_turn(app, checkpointer, "later", qa_pair_id=2)

    rollback = await find_rollback_point_for_turns(checkpointer, CHAT_ID, [1, 2], {})
    await rewind_memory(checkpointer, CHAT_ID, rollback)

    assert rollback == Rollback(None)
    assert await history(app) == []


async def test_removed_turns_that_never_reached_memory_have_no_rollback_point():
    checkpointer = MemorySaver()
    app = build_app(checkpointer)
    await run_turn(app, checkpointer, "first", qa_pair_id=1)

    rollback = await find_rollback_point_for_turns(checkpointer, CHAT_ID, [2, 3], {})

    assert rollback is None


async def run_untagged_turn(app, text):
    await app.ainvoke(
        {"messages": [HumanMessage(text)]},
        {"configurable": {"thread_id": str(CHAT_ID)}},
    )


async def test_remove_legacy_turn_clears_memory():
    checkpointer = MemorySaver()
    app = build_app(checkpointer)
    await run_untagged_turn(app, "old secret")
    await run_turn(app, checkpointer, "new", qa_pair_id=2)

    rollback = await find_rollback_point_for_turns(
        checkpointer, CHAT_ID, [1, 2], {1: "old secret"}
    )
    await rewind_memory(checkpointer, CHAT_ID, rollback)

    assert rollback == Rollback(None)
    assert await history(app) == []


async def test_remove_turn_from_legacy_chat_clears_memory():
    checkpointer = MemorySaver()
    app = build_app(checkpointer)
    await run_untagged_turn(app, "old")
    await run_untagged_turn(app, "old secret")

    rollback = await find_rollback_point_for_turns(
        checkpointer, CHAT_ID, [2], {2: "old secret"}
    )

    assert rollback == Rollback(None)


async def test_remove_failed_legacy_turn_also_removes_later_legacy_turn():
    checkpointer = MemorySaver()
    app = build_app(checkpointer)
    await run_untagged_turn(app, "old")
    # Turn 2 failed before its first checkpoint
    await run_untagged_turn(app, "later secret")

    rollback = await find_rollback_point_for_turns(
        checkpointer, CHAT_ID, [2, 3], {2: "failed", 3: "later secret"}
    )
    await rewind_memory(checkpointer, CHAT_ID, rollback)

    # The earlier turn is forgotten too, since legacy turns can't be told apart
    assert rollback == Rollback(None)
    assert await history(app) == []


async def test_remove_failed_legacy_turn_keeps_earlier_legacy_turn():
    checkpointer = MemorySaver()
    app = build_app(checkpointer)
    await run_untagged_turn(app, "old")
    # Turn 2 failed before its first checkpoint

    rollback = await find_rollback_point_for_turns(
        checkpointer, CHAT_ID, [2], {2: "failed"}
    )

    assert rollback is None
    assert await history(app) == ["old", "echo: old"]


async def test_remove_tagged_turn_keeps_legacy_turns():
    checkpointer = MemorySaver()
    app = build_app(checkpointer)
    await run_untagged_turn(app, "old")
    await run_turn(app, checkpointer, "secret", qa_pair_id=2)

    rollback = await find_rollback_point_for_turns(checkpointer, CHAT_ID, [2], {})
    await rewind_memory(checkpointer, CHAT_ID, rollback)

    assert await history(app) == ["old", "echo: old"]


async def test_retry_failed_turn_in_legacy_chat_keeps_earlier_turns():
    checkpointer = MemorySaver()
    app = build_app(checkpointer)
    await run_untagged_turn(app, "old")
    await run_turn(app, checkpointer, "two", qa_pair_id=2)
    # Turn 3 failed before its first checkpoint
    await run_turn(app, checkpointer, "four", qa_pair_id=4)

    rollback = await find_rollback_point_for_turns(checkpointer, CHAT_ID, [3, 4], {})
    await rewind_memory(checkpointer, CHAT_ID, rollback)

    assert await history(app) == ["old", "echo: old", "two", "echo: two"]


async def test_retry_first_failed_turn_after_upgrade_keeps_legacy_turns():
    checkpointer = MemorySaver()
    app = build_app(checkpointer)
    await run_untagged_turn(app, "old")
    # Turn 2 failed before its first checkpoint

    rollback = await find_rollback_point_for_turns(checkpointer, CHAT_ID, [2], {})

    assert rollback is None
    assert await history(app) == ["old", "echo: old"]


async def test_retry_failed_turn_with_same_question_as_legacy_turn_keeps_memory():
    checkpointer = MemorySaver()
    app = build_app(checkpointer)
    await run_untagged_turn(app, "hello")
    # Turn 2 asked "hello" again and failed before its first checkpoint

    rollback = await find_rollback_point_for_turns(checkpointer, CHAT_ID, [2], {})

    assert rollback is None
    assert await history(app) == ["hello", "echo: hello"]


class FailsFirstSave(MemorySaver):
    """Loses the first checkpoint of a turn, like a short database outage."""

    fail_next = False

    async def aput(self, *args, **kwargs):
        if self.fail_next:
            self.fail_next = False
            raise ConnectionError("database outage")
        return await super().aput(*args, **kwargs)


@pytest.mark.parametrize("earlier_turns", [[], ["first", "second"]])
async def test_retry_a_turn_whose_first_checkpoint_was_not_saved(earlier_turns):
    checkpointer = FailsFirstSave()
    app = build_app(checkpointer)
    for qa_pair_id, text in enumerate(earlier_turns, start=1):
        await run_turn(app, checkpointer, text, qa_pair_id)
    before = await history(app)
    checkpointer.fail_next = True
    with pytest.raises(ConnectionError):
        await run_turn(app, checkpointer, "third", qa_pair_id=3)
    assert "third" in await history(app)

    rollback = await find_rollback_point(checkpointer, CHAT_ID, qa_pair_id=3)
    await rewind_memory(checkpointer, CHAT_ID, rollback)
    assert await history(app) == before

    await run_turn(app, checkpointer, "third again", qa_pair_id=4, rollback=rollback)
    assert await history(app) == [*before, "third again", "echo: third again"]
