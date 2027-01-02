from dataclasses import dataclass

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.graph.state import CompiledStateGraph

STOPPED_NOTE = "[Stopped by the user]"


def stopped_answer(partial_answer: str) -> str:
    """The answer saved for a turn the user stopped, in both the database and agent memory."""
    return f"{partial_answer}\n\n{STOPPED_NOTE}" if partial_answer else STOPPED_NOTE


def question_message(prompt: str, qa_pair_id: int | None) -> HumanMessage:
    """
    The turn's question as it goes into agent memory. The id ties it to its qa_pair,
    so a stopped turn can tell whether the question already reached memory.
    """
    if qa_pair_id is None:
        return HumanMessage(content=prompt)
    return HumanMessage(content=prompt, id=f"question-{qa_pair_id}")


@dataclass
class Rollback:
    """
    Where the agent should continue from when a turn is edited or retried.
    checkpoint_id is None when the turn was the first one in the chat.
    """

    checkpoint_id: str | None


async def find_rollback_point(
    checkpointer: BaseCheckpointSaver, chat_id: int, qa_pair_id: int
) -> Rollback | None:
    """
    Finds the checkpoint the agent was at right before the turn of qa_pair_id started.
    Every run is tagged with its qa_pair_id in the checkpoint metadata, so the earliest
    checkpoint with that tag is the start of the turn and its parent is the state before it.

    Returns None when no checkpoint carries the tag (e.g. turns saved before tagging existed).
    """
    turn_start = None

    async for checkpoint in checkpointer.alist(
        {"configurable": {"thread_id": str(chat_id), "checkpoint_ns": ""}},
        filter={"qa_pair_id": qa_pair_id},
    ):
        if turn_start is None or checkpoint.metadata.get(
            "step", 0
        ) < turn_start.metadata.get("step", 0):
            turn_start = checkpoint

    if turn_start is None:
        return None

    parent = turn_start.parent_config
    if parent is not None and await checkpointer.aget_tuple(parent) is None:
        # The turn's first checkpoint could not be saved, but later ones were. The
        # state before the turn is then the newest checkpoint older than the lost one.
        parent = None
        async for checkpoint in checkpointer.alist(
            {"configurable": {"thread_id": str(chat_id), "checkpoint_ns": ""}},
            before=turn_start.parent_config,
            limit=1,
        ):
            parent = checkpoint.config

    return Rollback(parent["configurable"]["checkpoint_id"] if parent else None)


async def find_rollback_point_for_turns(
    checkpointer: BaseCheckpointSaver,
    chat_id: int,
    qa_pair_ids: list[int],
    legacy_questions: dict[int, str],
) -> Rollback | None:
    """
    Find the checkpoint before the earliest removed turn that has a tagged run.
    Turns without a tag failed before saving anything, so they are skipped. The
    exception is turns sent before runs were tagged. legacy_questions maps the ids of
    those among the removed turns to their questions. If any of them is in memory, it
    can't be located there, so the whole memory is dropped, including earlier turns
    that stay visible in the chat.

    Returns None if nothing has to be rolled back.
    """
    untagged = (
        await untagged_questions(checkpointer, chat_id) if legacy_questions else set()
    )
    for qa_pair_id in qa_pair_ids:
        if legacy_questions.get(qa_pair_id) in untagged:
            return Rollback(None)
        rollback = await find_rollback_point(checkpointer, chat_id, qa_pair_id)
        if rollback is not None:
            return rollback
    return None


async def untagged_questions(
    checkpointer: BaseCheckpointSaver, chat_id: int
) -> set[str]:
    """The questions in memory that were sent before runs were tagged."""
    latest = await checkpointer.aget_tuple(
        {"configurable": {"thread_id": str(chat_id), "checkpoint_ns": ""}}
    )
    if latest is None:
        return set()
    return {
        message.content
        for message in latest.checkpoint["channel_values"].get("messages", [])
        if isinstance(message, HumanMessage)
        and not (message.id or "").startswith("question-")
    }


def apply_history_options(
    execution_config: dict, qa_pair_id: int | None, rollback: Rollback | None
) -> None:
    """
    Tags the run with its qa_pair_id and, for edit/retry, points it at the rollback checkpoint
    so LangGraph branches from there instead of appending to the latest state.
    """
    if qa_pair_id is not None:
        execution_config["metadata"]["qa_pair_id"] = qa_pair_id

    # rewind_memory already cleared the thread for Rollback(None)
    if rollback is not None and rollback.checkpoint_id is not None:
        execution_config["configurable"]["checkpoint_id"] = rollback.checkpoint_id


async def rewind_memory(
    checkpointer: BaseCheckpointSaver, chat_id: int, rollback: Rollback
) -> None:
    """
    Makes the rollback point the latest state of the chat's agent memory, so the
    removed turns stay out of it even if the run that follows fails before saving.
    """
    if rollback.checkpoint_id is None:
        await checkpointer.adelete_thread(str(chat_id))
        return

    # Copying a checkpoint only needs the agent's state shape, not its nodes, so
    # this does not build the agent and its LLM clients
    graph = StateGraph(MessagesState)
    graph.add_node("noop", lambda state: {})
    graph.add_edge(START, "noop")
    graph.add_edge("noop", END)
    app = graph.compile(checkpointer=checkpointer)

    # Copies the rollback checkpoint as the newest one in the thread
    await app.aupdate_state(
        {
            "configurable": {
                "thread_id": str(chat_id),
                "checkpoint_ns": "",
                "checkpoint_id": rollback.checkpoint_id,
            }
        },
        None,
        as_node="__copy__",
    )


async def record_stopped_turn(
    app: CompiledStateGraph,
    execution_config: dict,
    qa_pair_id: int,
    prompt: str,
    partial_answer: str,
) -> None:
    """
    Leaves agent memory in a valid state after the user stopped the turn of qa_pair_id.
    The turn stays in memory as the question plus the stopped answer, with a cancelled
    result for any tool call that never ran, so the next message can continue from it.
    execution_config must already have the history options applied.
    """
    thread_id = execution_config["configurable"]["thread_id"]
    config = {
        **execution_config,
        "configurable": {**execution_config["configurable"]},
    }

    turn_reached_memory = False
    async for _ in app.checkpointer.alist(  # type: ignore[union-attr]
        {"configurable": {"thread_id": thread_id, "checkpoint_ns": ""}},
        filter={"qa_pair_id": qa_pair_id},
        limit=1,
    ):
        turn_reached_memory = True

    # Once the turn wrote checkpoints, its branch is the newest one in the thread
    if turn_reached_memory:
        config["configurable"].pop("checkpoint_id", None)

    # Read the saved checkpoint itself. Without a checkpoint_id, aget_state also shows
    # results of steps that finished after it, which aupdate_state does not keep.
    latest = await app.checkpointer.aget_tuple(config)  # type: ignore[union-attr]
    if latest is not None:
        config["configurable"].update(latest.config["configurable"])

    state = await app.aget_state(config)
    messages = state.values.get("messages", [])
    question = question_message(prompt, qa_pair_id)

    question_in_memory = any(m.id == question.id for m in messages)
    answer = AIMessage(content=stopped_answer(partial_answer))

    updates: list = []
    if not question_in_memory:
        updates.append(question)
    elif not state.next and isinstance(messages[-1], AIMessage):
        # The stop landed after the final answer was saved. Replace that answer
        # (same id) with the stopped one so memory matches what the user sees.
        answer.id = messages[-1].id
    else:
        updates.extend(_cancelled_tool_results(messages))
    updates.append(answer)

    await app.aupdate_state(
        config, {"messages": updates}, as_node="generate_final_response"
    )


def _cancelled_tool_results(messages: list) -> list[ToolMessage]:
    """Tool results for the tool calls of the last tool-calling message that never got one."""
    for index in range(len(messages) - 1, -1, -1):
        message = messages[index]
        if isinstance(message, AIMessage) and message.tool_calls:
            answered = {
                m.tool_call_id
                for m in messages[index + 1 :]
                if isinstance(m, ToolMessage)
            }
            return [
                ToolMessage(
                    content="Cancelled by the user.",
                    tool_call_id=call["id"],
                    name=call["name"],
                )
                for call in message.tool_calls
                if call["id"] not in answered
            ]
    return []
