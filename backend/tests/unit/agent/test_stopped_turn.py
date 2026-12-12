import asyncio

from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph

from agent.history import (
    STOPPED_NOTE,
    apply_history_options,
    find_rollback_point,
    question_message,
    record_stopped_turn,
    rewind_memory,
)

CHAT_ID = 7


def build_app(checkpointer: MemorySaver, tool_started: asyncio.Event):
    def router(state: MessagesState) -> dict:
        last = state["messages"][-1]
        if last.type == "human" and last.content.startswith("tool"):
            call = {"name": "read_log", "args": {}, "id": f"call-{last.id}"}
            return {"messages": [AIMessage("", tool_calls=[call])]}
        return {"messages": [AIMessage("[READY]")]}

    async def tools(state: MessagesState) -> dict:
        tool_started.set()
        await asyncio.Event().wait()
        return {}

    def generate_final_response(state: MessagesState) -> dict:
        return {"messages": [AIMessage(f"answer: {state['messages'][-2].content}")]}

    def route(state: MessagesState) -> str:
        last = state["messages"][-1]
        return (
            "tools" if getattr(last, "tool_calls", None) else "generate_final_response"
        )

    graph = StateGraph(MessagesState)
    graph.add_node("router", router)
    graph.add_node("tools", tools)
    graph.add_node("generate_final_response", generate_final_response)
    graph.add_edge(START, "router")
    graph.add_conditional_edges("router", route)
    graph.add_edge("tools", "router")
    graph.add_edge("generate_final_response", END)
    return graph.compile(checkpointer=checkpointer)


async def turn_config(checkpointer, qa_pair_id, rollback=None) -> dict:
    config = {"configurable": {"thread_id": str(CHAT_ID)}, "metadata": {}}
    apply_history_options(config, qa_pair_id, rollback)
    return config


async def run_turn(app, checkpointer, text, qa_pair_id, rollback=None):
    config = await turn_config(checkpointer, qa_pair_id, rollback)
    await app.ainvoke({"messages": [question_message(text, qa_pair_id)]}, config)


async def stop_turn_during_tools(app, checkpointer, tool_started, text, qa_pair_id):
    config = await turn_config(checkpointer, qa_pair_id)
    run = asyncio.create_task(
        app.ainvoke({"messages": [question_message(text, qa_pair_id)]}, config)
    )
    await tool_started.wait()
    run.cancel()
    await asyncio.wait({run})
    await record_stopped_turn(app, config, qa_pair_id, text, "")


async def history(app) -> list:
    state = await app.aget_state({"configurable": {"thread_id": str(CHAT_ID)}})
    return state.values.get("messages", [])


async def test_stopping_during_a_tool_call_leaves_a_valid_history():
    checkpointer, tool_started = MemorySaver(), asyncio.Event()
    app = build_app(checkpointer, tool_started)
    await run_turn(app, checkpointer, "first", qa_pair_id=1)

    await stop_turn_during_tools(app, checkpointer, tool_started, "tool please", 2)

    messages = await history(app)
    tool_call = messages[-3].tool_calls[0]
    assert isinstance(messages[-2], ToolMessage)
    assert messages[-2].tool_call_id == tool_call["id"]
    assert messages[-1].content == STOPPED_NOTE

    state = await app.aget_state({"configurable": {"thread_id": str(CHAT_ID)}})
    assert state.next == ()


async def test_next_message_continues_after_a_stopped_turn():
    checkpointer, tool_started = MemorySaver(), asyncio.Event()
    app = build_app(checkpointer, tool_started)
    await stop_turn_during_tools(app, checkpointer, tool_started, "tool please", 1)

    await run_turn(app, checkpointer, "next", qa_pair_id=2)

    contents = [m.content for m in await history(app) if m.type != "tool"]
    assert contents[0] == "tool please"
    assert STOPPED_NOTE in contents
    assert contents[-1] == "answer: next"


async def test_editing_a_stopped_turn_rolls_it_back():
    checkpointer, tool_started = MemorySaver(), asyncio.Event()
    app = build_app(checkpointer, tool_started)
    await run_turn(app, checkpointer, "first", qa_pair_id=1)
    await stop_turn_during_tools(app, checkpointer, tool_started, "tool please", 2)
    await run_turn(app, checkpointer, "third", qa_pair_id=3)

    rollback = await find_rollback_point(checkpointer, CHAT_ID, qa_pair_id=2)
    await run_turn(app, checkpointer, "edited", qa_pair_id=4, rollback=rollback)

    assert [m.content for m in await history(app)] == [
        "first",
        "[READY]",
        "answer: first",
        "edited",
        "[READY]",
        "answer: edited",
    ]


async def test_stop_before_the_question_reached_memory_still_records_the_turn():
    checkpointer = MemorySaver()
    app = build_app(checkpointer, asyncio.Event())
    await run_turn(app, checkpointer, "first", qa_pair_id=1)

    config = await turn_config(checkpointer, qa_pair_id=2)
    await record_stopped_turn(app, config, 2, "never ran", "")

    contents = [m.content for m in await history(app)]
    assert contents[-2:] == ["never ran", STOPPED_NOTE]
    rollback = await find_rollback_point(checkpointer, CHAT_ID, qa_pair_id=2)
    assert rollback is not None and rollback.checkpoint_id is not None


async def test_stopping_an_edit_of_the_first_turn_records_it_on_an_empty_history():
    checkpointer = MemorySaver()
    app = build_app(checkpointer, asyncio.Event())
    await run_turn(app, checkpointer, "first", qa_pair_id=1)
    rollback = await find_rollback_point(checkpointer, CHAT_ID, qa_pair_id=1)
    await rewind_memory(checkpointer, CHAT_ID, rollback)

    config = await turn_config(checkpointer, qa_pair_id=2, rollback=rollback)
    await record_stopped_turn(app, config, 2, "first edited", "partial")

    assert [m.content for m in await history(app)] == [
        "first edited",
        f"partial\n\n{STOPPED_NOTE}",
    ]


async def test_a_stop_after_the_answer_was_saved_replaces_it_instead_of_adding_one():
    checkpointer = MemorySaver()
    app = build_app(checkpointer, asyncio.Event())
    config = await turn_config(checkpointer, qa_pair_id=1)
    await app.ainvoke({"messages": [question_message("first", 1)]}, config)

    await record_stopped_turn(app, config, 1, "first", "answer: first")

    assert [m.content for m in await history(app)] == [
        "first",
        "[READY]",
        f"answer: first\n\n{STOPPED_NOTE}",
    ]


async def test_a_tool_result_written_after_the_last_checkpoint_does_not_leave_a_tool_call_unanswered():
    checkpointer = MemorySaver()
    app = build_app(checkpointer, asyncio.Event())
    config = await turn_config(checkpointer, qa_pair_id=1)
    await app.ainvoke(
        {"messages": [question_message("tool please", 1)]},
        config,
        interrupt_before=["tools"],
    )
    state = await app.aget_state(config)
    call = state.values["messages"][-1].tool_calls[0]
    # The tool finished and its result was written, but the stop came before the next checkpoint
    result = ToolMessage("log", tool_call_id=call["id"], name=call["name"])
    await checkpointer.aput_writes(
        state.config, [("messages", [result])], state.tasks[0].id
    )

    await record_stopped_turn(app, config, 1, "tool please", "")

    messages = await history(app)
    assert {m.tool_call_id for m in messages if isinstance(m, ToolMessage)} == {
        call["id"]
    }
    assert messages[-1].content == STOPPED_NOTE
