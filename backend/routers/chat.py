from fastapi import APIRouter, Depends, HTTPException, status, Query, Request
from routers.auth import get_current_user, User
from sqlalchemy.ext.asyncio import AsyncSession
from database import get_database_session, release_connection
from sqlalchemy.orm import selectinload
from sqlalchemy.future import select
from sqlalchemy import func
from typing import List
import schemas
from datetime import datetime, timezone
import models

router = APIRouter(prefix="/chats", tags=["Chats Management"])


@router.post(
    "", response_model=schemas.ChatResponse, status_code=status.HTTP_201_CREATED
)
async def create_new_chat(
    chat_data: schemas.ChatCreateRequest,
    db_session: AsyncSession = Depends(get_database_session),
    current_user: User = Depends(get_current_user),
):
    """
    Creates a new chat session linked to the authenticated user.
    """
    new_chat_record = models.ChatEntity(title=chat_data.title, user_id=current_user.id)

    db_session.add(new_chat_record)
    await db_session.commit()

    await db_session.refresh(new_chat_record)

    return new_chat_record


@router.get("", response_model=schemas.PaginatedChatResponse)
async def get_my_chats(
    limit: int = Query(
        20, ge=1, le=100, description="Number of chats to return per page"
    ),
    offset: int = Query(0, ge=0, description="Number of chats to skip"),
    db_session: AsyncSession = Depends(get_database_session),
    current_user: User = Depends(get_current_user),
):
    """
    Retrieves the paginated list of active chats belonging to the authenticated user.
    Ordered by the most recently updated chats first.
    Strictly filters out soft-deleted chats.
    """
    count_query = select(func.count(models.ChatEntity.id)).where(
        models.ChatEntity.user_id == current_user.id,
        models.ChatEntity.deleted_at.is_(None),
    )
    total_chats = (await db_session.execute(count_query)).scalar_one()

    query = (
        select(models.ChatEntity)
        .where(
            models.ChatEntity.user_id == current_user.id,
            models.ChatEntity.deleted_at.is_(None),
        )
        .order_by(models.ChatEntity.updated_at.desc())
        .limit(limit)
        .offset(offset)
    )

    paginated_results = (await db_session.execute(query)).scalars().all()

    return schemas.PaginatedChatResponse(
        items=list(paginated_results),
        total_items=total_chats,
        limit=limit,
        offset=offset,
    )


@router.get("/{chat_id}", response_model=schemas.PaginatedQAResponse)
async def get_chat_history(
    chat_id: int,
    request: Request,
    limit: int = Query(
        20, ge=1, le=100, description="Number of messages to return per page"
    ),
    offset: int = Query(0, ge=0, description="Number of messages to skip"),
    before_id: int | None = Query(
        None, ge=1, le=2**31 - 1, description="Only return messages older than this one"
    ),
    db_session: AsyncSession = Depends(get_database_session),
    current_user: User = Depends(get_current_user),
):
    """
    Retrieves the paginated history of a specific chat.
    Messages are ordered from the newest to the oldest. Page with before_id rather than
    offset, which skips messages if another tab edited the chat in the meantime.
    """

    # Verify that the chat exists, belongs to the user, and is not soft-deleted
    chat_validation_query = select(models.ChatEntity).where(
        models.ChatEntity.id == chat_id,
        models.ChatEntity.user_id == current_user.id,
        models.ChatEntity.deleted_at.is_(None),
    )
    target_chat = (await db_session.execute(chat_validation_query)).scalars().first()

    if not target_chat:
        raise HTTPException(status_code=404, detail="Chat not found or access denied.")

    # Count the total number of active QA pairs for this chat
    count_query = select(func.count(models.QAPairEntity.id)).where(
        models.QAPairEntity.chat_id == chat_id, models.QAPairEntity.deleted_at.is_(None)
    )
    total_messages = (await db_session.execute(count_query)).scalar_one()

    # Read before the history, so an answer that finishes in between is still
    # reported as running and the client polls again for it
    was_answering = request.app.state.chat_runs.is_answering(chat_id)

    # Fetch the paginated QA pairs
    history_query = (
        select(models.QAPairEntity)
        .options(
            selectinload(models.QAPairEntity.question),
            selectinload(models.QAPairEntity.answer),
        )
        .where(
            models.QAPairEntity.chat_id == chat_id,
            models.QAPairEntity.deleted_at.is_(None),
        )
        # Order by id like edit and retry, created_at can be out of order
        .order_by(models.QAPairEntity.id.desc())
        .limit(limit)
        .offset(offset)
    )
    if before_id is not None:
        history_query = history_query.where(models.QAPairEntity.id < before_id)

    paginated_results = (await db_session.execute(history_query)).scalars().all()

    return schemas.PaginatedQAResponse(
        items=list(paginated_results),
        total_items=total_messages,
        limit=limit,
        offset=offset,
        is_answering=was_answering or request.app.state.chat_runs.is_answering(chat_id),
    )


@router.post("/{chat_id}/stop", status_code=status.HTTP_200_OK)
async def stop_answer(
    chat_id: int,
    request: Request,
    qa_pair_id: int | None = None,
    db_session: AsyncSession = Depends(get_database_session),
    current_user: User = Depends(get_current_user),
):
    """
    Stops the answer being generated for a chat. With qa_pair_id, only the answer of
    that turn is stopped. Returns once the stopped answer and the agent memory are saved,
    or fails with a 500 if the answer failed or they could not be.
    """
    query = select(models.ChatEntity).where(
        models.ChatEntity.id == chat_id,
        models.ChatEntity.user_id == current_user.id,
        models.ChatEntity.deleted_at.is_(None),
    )
    if not (await db_session.execute(query)).scalars().first():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chat not found or access denied.",
        )

    runs = request.app.state.chat_runs

    await release_connection(db_session)
    async with runs.lock(chat_id):
        run = await runs.stop(chat_id, qa_pair_id)
        if run is not None:
            failed = run.failed
        else:
            failed = qa_pair_id is not None and runs.recently_failed(
                chat_id, qa_pair_id
            )

    if failed:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "code": "answer_failed",
                "message": "The answer failed or could not be saved completely.",
            },
        )

    return {"stopped": run is not None}


@router.put("/{chat_id}/title", response_model=schemas.ChatResponse)
async def update_chat_title(
    chat_id: int,
    payload: schemas.ChatTitleUpdateRequest,
    db_session: AsyncSession = Depends(get_database_session),
    current_user: User = Depends(get_current_user),
):
    """
    Updates the title of a specific chat.
    """
    query = select(models.ChatEntity).where(
        models.ChatEntity.id == chat_id,
        models.ChatEntity.user_id == current_user.id,
        models.ChatEntity.deleted_at.is_(None),
    )

    execution_result = await db_session.execute(query)
    target_chat = execution_result.scalars().first()

    if not target_chat:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chat not found or access denied.",
        )

    target_chat.title = payload.new_title

    await db_session.commit()
    await db_session.refresh(target_chat)

    return target_chat


@router.delete("/{chat_id}", status_code=status.HTTP_200_OK)
async def soft_delete_chat(
    chat_id: int,
    request: Request,
    db_session: AsyncSession = Depends(get_database_session),
    current_user: User = Depends(get_current_user),
):
    """
    Performs a soft delete on a specific chat by setting the deleted_at timestamp.
    """
    query = select(models.ChatEntity).where(
        models.ChatEntity.id == chat_id,
        models.ChatEntity.user_id == current_user.id,
        models.ChatEntity.deleted_at.is_(None),
    )

    execution_result = await db_session.execute(query)
    target_chat = execution_result.scalars().first()

    if not target_chat:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chat not found or already deleted.",
        )

    runs = request.app.state.chat_runs

    await release_connection(db_session)
    async with runs.lock(chat_id):
        # Another delete may have finished while this one waited for the lock
        await db_session.refresh(target_chat)
        if target_chat.deleted_at is not None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Chat not found or already deleted.",
            )
        await release_connection(db_session)

        # A running answer would write the chat's agent history back after it is removed
        await runs.stop(chat_id)

        # Remove the agent history before hiding the chat, so if this fails the chat
        # is still there and deleting it again retries the cleanup
        await request.app.state.agent_checkpointer.adelete_thread(str(chat_id))

        target_chat.deleted_at = datetime.now(timezone.utc)

        await db_session.commit()

    return {"message": f"Chat {chat_id} successfully deleted."}
