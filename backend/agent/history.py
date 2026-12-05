from dataclasses import dataclass

from langgraph.checkpoint.base import BaseCheckpointSaver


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
        {"configurable": {"thread_id": str(chat_id)}}
    ):
        if checkpoint.metadata.get("qa_pair_id") != qa_pair_id:
            continue
        if turn_start is None or checkpoint.metadata.get(
            "step", 0
        ) < turn_start.metadata.get("step", 0):
            turn_start = checkpoint

    if turn_start is None:
        return None

    parent = turn_start.parent_config
    return Rollback(parent["configurable"]["checkpoint_id"] if parent else None)


async def apply_history_options(
    execution_config: dict,
    checkpointer: BaseCheckpointSaver,
    chat_id: int,
    qa_pair_id: int | None,
    rollback: Rollback | None,
) -> None:
    """
    Tags the run with its qa_pair_id and, for edit/retry, points it at the rollback checkpoint
    so LangGraph branches from there instead of appending to the latest state.
    """
    if qa_pair_id is not None:
        execution_config["metadata"]["qa_pair_id"] = qa_pair_id

    if rollback is None:
        return

    if rollback.checkpoint_id is None:
        await checkpointer.adelete_thread(str(chat_id))
    else:
        execution_config["configurable"]["checkpoint_id"] = rollback.checkpoint_id
