from database import AsyncSessionLocal, get_database_session, release_connection
from routers.auth import get_current_user, User
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload
from fastapi.responses import StreamingResponse
from sqlalchemy import update
from agent.execute_agent import execute_agent
from agent.history import (
    Rollback,
    find_rollback_point_for_turns,
    rewind_memory,
    stopped_answer,
)
from services.runs import ChatRun
import models
import schemas
import asyncio
import json

router = APIRouter(prefix="/messages", tags=["Messages & Generation"])


async def generate_ai_answer_stream(question_text: str):
    """
    Mock generator representing a streaming response from an LLM.
    Yields words one by one to simulate typing.
    """
    mock_response = f"This is an automated streaming response to: '{question_text}'"
    words = mock_response.split(" ")

    for word in words:
        await asyncio.sleep(0.1)
        yield word + " "


async def subsequent_qa_pair_ids(
    db_session: AsyncSession, chat_id: int, first_qa_pair_id: int
) -> list[int]:
    """
    Ids of the QAPairs in a chat from first_qa_pair_id on, oldest first. Ids are used
    instead of created_at, which is the start of a request's transaction and can be
    earlier than that of a request that took the chat's lock before it.
    """
    query = (
        select(models.QAPairEntity.id)
        .where(
            models.QAPairEntity.chat_id == chat_id,
            models.QAPairEntity.id >= first_qa_pair_id,
            models.QAPairEntity.deleted_at.is_(None),
        )
        .order_by(models.QAPairEntity.id)
    )
    return list((await db_session.execute(query)).scalars().all())


async def get_legacy_questions(
    db_session: AsyncSession, qa_pair_ids: list[int]
) -> dict[int, str]:
    """
    Questions by QAPair id, for those of qa_pair_ids sent before runs were tagged.
    """
    query = (
        select(models.QAPairEntity.id, models.QuestionEntity.content)
        .join(models.QAPairEntity.question)
        .where(
            models.QAPairEntity.id.in_(qa_pair_ids),
            models.QAPairEntity.runs_tagged.is_(False),
        )
    )
    return {
        qa_pair_id: content
        for qa_pair_id, content in (await db_session.execute(query)).all()
    }


async def soft_delete_qa_pairs(db_session: AsyncSession, qa_pair_ids: list[int]):
    """
    Soft-deletes the QAPairs of qa_pair_ids and their questions and answers.
    """
    if not qa_pair_ids:
        return

    now_utc = datetime.now(timezone.utc)

    # Bulk update deleted_at for the QA pairs, questions, and answers
    await db_session.execute(
        update(models.QAPairEntity)
        .where(models.QAPairEntity.id.in_(qa_pair_ids))
        .values(deleted_at=now_utc)
    )

    await db_session.execute(
        update(models.QuestionEntity)
        .where(models.QuestionEntity.qa_pair_id.in_(qa_pair_ids))
        .values(deleted_at=now_utc)
    )

    await db_session.execute(
        update(models.AnswerEntity)
        .where(models.AnswerEntity.qa_pair_id.in_(qa_pair_ids))
        .values(deleted_at=now_utc)
    )


@router.post("/send")
async def send_message_stream(
    payload: schemas.MessageSendRequest,
    request: Request,
    db_session: AsyncSession = Depends(get_database_session),
    current_user: User = Depends(get_current_user),
):
    """
    Standard chat flow using Server-Sent Events (SSE).
    Saves the question, streams the AI reply, and saves the final answer.
    """
    # Check ownership before taking the chat's lock, so other users cannot create locks
    owned_chat = select(models.ChatEntity.id).where(
        models.ChatEntity.id == payload.chat_id,
        models.ChatEntity.user_id == current_user.id,
        models.ChatEntity.deleted_at.is_(None),
    )
    if (await db_session.execute(owned_chat)).first() is None:
        raise HTTPException(status_code=404, detail="Chat not found or access denied.")

    runs = request.app.state.chat_runs

    await release_connection(db_session)
    async with runs.lock(payload.chat_id):
        if runs.is_answering(payload.chat_id):
            raise HTTPException(
                status_code=409, detail="An answer is still being generated."
            )
        return await stream_answer(payload, request, db_session, current_user)


async def stream_answer(
    payload: schemas.MessageSendRequest,
    request: Request,
    db_session: AsyncSession,
    current_user: User,
    rollback: Rollback | None = None,
):
    """
    Saves the question and starts generating the answer, then streams it to the client.
    With a rollback, the agent continues from that checkpoint instead of the latest one.
    The caller must hold the chat's lock, with no answer running for the chat.
    """
    agent_checkpointer = request.app.state.agent_checkpointer

    # Verify chat exists and belongs to the active user
    chat_query = select(models.ChatEntity).where(
        models.ChatEntity.id == payload.chat_id,
        models.ChatEntity.user_id == current_user.id,
        models.ChatEntity.deleted_at.is_(None),
    )
    chat = (await db_session.execute(chat_query)).scalars().first()

    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found or access denied.")

    # Create the QA Pair and Question
    new_qa_pair = models.QAPairEntity(chat_id=chat.id, runs_tagged=True)
    db_session.add(new_qa_pair)
    await db_session.flush()

    new_question = models.QuestionEntity(
        qa_pair_id=new_qa_pair.id, content=payload.content
    )
    db_session.add(new_question)

    await db_session.commit()

    async def generate_answer(run: ChatRun):
        await answer_question(
            run, payload.content, chat.id, agent_checkpointer, rollback
        )

    run = request.app.state.chat_runs.start(chat.id, new_qa_pair.id, generate_answer)

    async def sse_generator():
        # A dropped connection only ends this stream, the run keeps going
        async for event in run.events():
            yield f"data: {json.dumps(event)}\n\n"

    return StreamingResponse(sse_generator(), media_type="text/event-stream")


async def answer_question(
    run: ChatRun,
    prompt: str,
    chat_id: int,
    agent_checkpointer,
    rollback: Rollback | None,
):
    """
    Generates the answer for the run's question, streams it as events and saves it.
    The run outlives the request, so it opens its own database sessions.
    """
    accumulated_answer = ""

    # Send an initial event to let the frontend know the IDs
    run.emit({"event": "started", "qa_pair_id": run.qa_pair_id})

    # A stop can cancel a query on this session midway, which leaves the session
    # unusable, so the answer is saved with a separate one
    agent_session = AsyncSessionLocal()

    def on_agent_error():
        run.failed = True

    async def stream_from_agent():
        # A stop cancels this task, so it must not await anything after the agent
        # finished, or a complete answer would be recorded as stopped
        nonlocal accumulated_answer
        async for chunk in execute_agent(
            prompt,
            chat_id,
            agent_session,
            agent_checkpointer,
            run.qa_pair_id,
            rollback,
            on_agent_error,
        ):
            accumulated_answer += chunk
            run.emit({"event": "chunk", "content": chunk})

    failed = False
    try:
        stopped = await run.run_agent(stream_from_agent)
    except Exception as streaming_error:
        print(f"[-] Streaming interrupted: {streaming_error}")
        failed = True
    finally:
        # Release the agent connection before saving the answer
        await agent_session.close()

    if failed:
        # Save whatever partial answer was generated before the crash, so the
        # question is never left without an answer
        await save_answer(
            run.qa_pair_id,
            (accumulated_answer + "\n" if accumulated_answer else "")
            + "[System: Generation interrupted]",
        )

        run.fail()
        return

    if stopped:
        final_answer = stopped_answer(accumulated_answer)
        # Send the stopped note as the last chunk so the client shows what was saved
        run.emit({"event": "chunk", "content": final_answer[len(accumulated_answer) :]})
    else:
        final_answer = accumulated_answer

    await save_answer(run.qa_pair_id, final_answer)

    # The agent can report a failure as answer text without raising.
    if run.failed:
        run.fail()
        return

    # Send a final termination event to close the frontend connection cleanly
    run.emit({"event": "stopped" if stopped else "done"})


async def save_answer(qa_pair_id: int, content: str) -> None:
    async with AsyncSessionLocal() as db_session:
        db_session.add(models.AnswerEntity(qa_pair_id=qa_pair_id, content=content))
        await db_session.commit()


@router.post("/{qa_pair_id}/retry", response_model=schemas.QAPairResponse)
async def retry_message(
    qa_pair_id: int,
    request: Request,
    db_session: AsyncSession = Depends(get_database_session),
    current_user: User = Depends(get_current_user),
):
    """
    Regenerates the answer for a specific message.
    Truncates the chat history from this point onward and creates a new QA pair.
    """
    # Fetch the target QA Pair with its question
    query = (
        select(models.QAPairEntity)
        .options(
            selectinload(models.QAPairEntity.chat),
            selectinload(models.QAPairEntity.question),
        )
        .where(
            models.QAPairEntity.id == qa_pair_id,
            models.QAPairEntity.deleted_at.is_(None),
        )
    )
    target_qa = (await db_session.execute(query)).scalars().first()

    if not target_qa or target_qa.chat.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Message not found.")

    # Extract the old question content before we hide it
    original_question_text = target_qa.question.content

    runs = request.app.state.chat_runs

    await release_connection(db_session)
    async with runs.lock(target_qa.chat_id):
        # Checked before stopping, so a stale request from another tab cannot stop the
        # answer that replaced this turn
        await db_session.refresh(target_qa)
        if target_qa.deleted_at is not None:
            raise HTTPException(status_code=404, detail="Message not found.")
        await release_connection(db_session)

        # Stop a running answer first, so it is saved before its history is rolled back
        await runs.stop(target_qa.chat_id)

        # Every turn from this one on is removed, and the earliest of them that
        # reached memory is where the agent rolls back to
        removed_qa_pair_ids = await subsequent_qa_pair_ids(
            db_session, target_qa.chat_id, target_qa.id
        )
        rollback = await find_rollback_point_for_turns(
            request.app.state.agent_checkpointer,
            target_qa.chat_id,
            removed_qa_pair_ids,
            await get_legacy_questions(db_session, removed_qa_pair_ids),
        )

        # Memory is rewound before the turns are removed from the chat. If a later
        # step fails, the agent forgets turns the user still sees, which is safer
        # than remembering turns the user removed. Retrying the request fixes it.
        if rollback is not None:
            await rewind_memory(
                request.app.state.agent_checkpointer, target_qa.chat_id, rollback
            )

        # Soft delete this QA Pair and everything that came after it
        await soft_delete_qa_pairs(db_session, removed_qa_pair_ids)

        # Starts the answer under the held lock. The busy check in /send is skipped
        # because the running answer was stopped above
        retry_payload = schemas.MessageSendRequest(
            chat_id=target_qa.chat_id, content=original_question_text
        )

        return await stream_answer(
            payload=retry_payload,
            request=request,
            db_session=db_session,
            current_user=current_user,
            rollback=rollback,
        )


@router.put("/{qa_pair_id}/edit", response_model=schemas.QAPairResponse)
async def edit_message(
    qa_pair_id: int,
    payload: schemas.MessageEditRequest,
    request: Request,
    db_session: AsyncSession = Depends(get_database_session),
    current_user: User = Depends(get_current_user),
):
    """
    Edits a specific question.
    Truncates the chat history from this point onward and generates a new answer.
    """
    # Fetch the target QA Pair
    query = (
        select(models.QAPairEntity)
        .options(
            selectinload(models.QAPairEntity.chat),
            selectinload(models.QAPairEntity.question),
        )
        .where(
            models.QAPairEntity.id == qa_pair_id,
            models.QAPairEntity.deleted_at.is_(None),
        )
    )
    target_qa = (await db_session.execute(query)).scalars().first()

    if not target_qa or target_qa.chat.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Message not found.")

    runs = request.app.state.chat_runs

    await release_connection(db_session)
    async with runs.lock(target_qa.chat_id):
        # Checked before stopping, so a stale request from another tab cannot stop the
        # answer that replaced this turn
        await db_session.refresh(target_qa)
        if target_qa.deleted_at is not None:
            raise HTTPException(status_code=404, detail="Message not found.")
        await release_connection(db_session)

        # Stop a running answer first, so it is saved before its history is rolled back
        await runs.stop(target_qa.chat_id)

        # Every turn from this one on is removed, and the earliest of them that
        # reached memory is where the agent rolls back to
        removed_qa_pair_ids = await subsequent_qa_pair_ids(
            db_session, target_qa.chat_id, target_qa.id
        )
        rollback = await find_rollback_point_for_turns(
            request.app.state.agent_checkpointer,
            target_qa.chat_id,
            removed_qa_pair_ids,
            await get_legacy_questions(db_session, removed_qa_pair_ids),
        )

        # Memory is rewound before the turns are removed from the chat. If a later
        # step fails, the agent forgets turns the user still sees, which is safer
        # than remembering turns the user removed. Retrying the request fixes it.
        if rollback is not None:
            await rewind_memory(
                request.app.state.agent_checkpointer, target_qa.chat_id, rollback
            )

        # Soft delete this QA Pair and everything that came after it
        await soft_delete_qa_pairs(db_session, removed_qa_pair_ids)

        # Starts the answer under the held lock. The busy check in /send is skipped
        # because the running answer was stopped above
        edit_payload = schemas.MessageSendRequest(
            chat_id=target_qa.chat_id, content=payload.new_content
        )

        return await stream_answer(
            payload=edit_payload,
            request=request,
            db_session=db_session,
            current_user=current_user,
            rollback=rollback,
        )
