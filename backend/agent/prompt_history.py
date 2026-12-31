import json

import tiktoken
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    ToolMessage,
    trim_messages,
)

_encoder = tiktoken.get_encoding("cl100k_base")
_MARKER = "\n[truncated]"
_MARKER_TOKENS = len(_encoder.encode_ordinary(_MARKER))


def _size(message: BaseMessage) -> int:
    size = len(_encoder.encode_ordinary(str(message.content)))
    if isinstance(message, AIMessage) and message.tool_calls:
        size += len(_encoder.encode_ordinary(str(message.tool_calls)))
    return size


def _excerpt(text: str, limit: int) -> str:
    tokens = _encoder.encode_ordinary(text)
    marker = _MARKER if limit >= _MARKER_TOKENS else ""
    end = min(len(tokens), limit - (_MARKER_TOKENS if marker else 0))
    while True:
        prefix = _encoder.decode(tokens[:end], errors="ignore")
        excerpt = prefix + marker
        excess = len(_encoder.encode_ordinary(excerpt)) - limit
        if excess <= 0:
            return excerpt
        end = max(0, end - excess)


def _tool_excerpt(message: ToolMessage, name: str, limit: int) -> str:
    text = str(message.content)
    if name == "get_build_details":
        # The retriever returns log chunks in relevance order, after the build metadata.
        try:
            build = json.loads(text)
        except ValueError:
            build = None
        logs = build.get("build_logs") if isinstance(build, dict) else None
        if isinstance(logs, str) and logs:
            text = logs
            if "build_details" in build:
                text += "\n\nBuild details: " + json.dumps(
                    build["build_details"], ensure_ascii=False
                )
    return _excerpt(text, limit)


def trim_prompt_history(
    messages: list[BaseMessage], max_tokens: int
) -> list[BaseMessage]:
    """Keep whole recent turns when possible, then fit evidence around the latest question."""
    if max_tokens <= 0:
        return []
    # LangChain tries several suffixes. Tokenize each original message only once.
    sizes = {id(message): _size(message) for message in messages}

    def message_size(message: BaseMessage) -> int:
        return sizes[id(message)]

    def previous_exchange(start: int, remaining: int) -> list[BaseMessage]:
        """Recover the last omitted turn's question and reply without its tool traffic."""
        if start < 2:
            return []
        reply = messages[start - 1]
        if (
            not isinstance(reply, AIMessage)
            or reply.tool_calls
            or reply.invalid_tool_calls
        ):
            return []
        # An interrupted turn can end at the router, before the user gets an answer.
        if (
            not isinstance(messages[start - 2], AIMessage)
            and isinstance(reply.content, str)
            and reply.content.startswith(
                ("[READY]:", "[OUT_OF_SCOPE]:", "[MISSING_CONTEXT]:")
            )
        ):
            return []
        for index in range(start - 2, -1, -1):
            question = messages[index]
            if isinstance(question, HumanMessage):
                if message_size(question) + message_size(reply) <= remaining:
                    return [question, reply]
                break
        return []

    history = trim_messages(
        messages,
        max_tokens=max_tokens,
        token_counter=message_size,
        strategy="last",
        start_on="human",
    )
    if history:
        if len(history) == len(messages):
            return history
        remaining = max_tokens - sum(map(message_size, history))
        return previous_exchange(len(messages) - len(history), remaining) + history

    question_index = next(
        (
            i
            for i in reversed(range(len(messages)))
            if isinstance(messages[i], HumanMessage)
        ),
        None,
    )
    if question_index is None:
        return []
    question = messages[question_index]
    remaining = max_tokens - message_size(question)
    if remaining < 0:
        return [
            question.model_copy(
                update={"content": _excerpt(str(question.content), max_tokens)}
            )
        ]

    # Select whole tool rounds by budgeting for their calls and a minimal excerpt per result.
    def minimum_size(message: BaseMessage) -> int:
        size = message_size(message)
        if isinstance(message, ToolMessage):
            return min(size, _MARKER_TOKENS + 1)
        return size

    rounds = trim_messages(
        messages[question_index + 1 :],
        max_tokens=remaining,
        token_counter=minimum_size,
        strategy="last",
        start_on="ai",
    )
    call_names = {
        call["id"]: call["name"]
        for m in rounds
        if isinstance(m, AIMessage)
        for call in m.tool_calls
    }
    remaining -= sum(message_size(m) for m in rounds if not isinstance(m, ToolMessage))
    previous = previous_exchange(question_index, remaining)
    previous_tokens = sum(map(message_size, previous))
    # Keep small results intact before sharing the remaining tokens among large ones.
    results = sorted(
        ((i, m) for i, m in enumerate(rounds) if isinstance(m, ToolMessage)),
        key=lambda item: message_size(item[1]),
    )
    for position, (i, result) in enumerate(results):
        limit = remaining // (len(results) - position)
        size = message_size(result)
        if size > limit:
            # A single excerpt can spare up to half its budget for the previous Q&A.
            excerpt_budget = limit
            if (
                len(results) == 1
                and previous_tokens <= limit // 2
                and limit - previous_tokens > _MARKER_TOKENS
            ):
                excerpt_budget -= previous_tokens
            name = result.name or call_names.get(result.tool_call_id, "")
            excerpt = _tool_excerpt(result, name, excerpt_budget)
            if excerpt_budget < limit and excerpt == _MARKER:
                # The first character may need more than one token.
                excerpt = _tool_excerpt(result, name, limit)
            rounds[i] = result.model_copy(update={"content": excerpt})
            size = _size(rounds[i])
        remaining -= size

    if previous_tokens > remaining:
        previous = []
    return [*previous, question, *rounds]
