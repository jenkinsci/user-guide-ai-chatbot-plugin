from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from tokenizers import Tokenizer
from tokenizers.models import WordLevel
from tokenizers.pre_tokenizers import Whitespace
from transformers import PreTrainedTokenizerFast

from routers import context

MAX_TOKENS = 30


def make_tokenizer():
    """An offline tokenizer that counts one token per word or punctuation group."""
    tokenizer = Tokenizer(WordLevel({"[UNK]": 0}, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = Whitespace()
    return PreTrainedTokenizerFast(tokenizer_object=tokenizer, unk_token="[UNK]")


@pytest.mark.asyncio
async def test_log_chunks_fit_the_embedding_model(monkeypatch):
    """The embedding model ignores text past its limit, so no chunk may exceed it."""
    tokenizer = make_tokenizer()
    monkeypatch.setattr(
        context,
        "get_embedding_tokenizer",
        lambda: (tokenizer, MAX_TOKENS),
        raising=False,
    )
    lines = [f"[INFO] Downloaded artifact number {i}" for i in range(100)]
    lines.insert(60, "java.lang.OutOfMemoryError: Java heap space")
    vector_store = SimpleNamespace(
        client=Mock(), collection_name="test", aadd_documents=AsyncMock()
    )

    assert await context.manage_logs("\n".join(lines), vector_store, chat_id=1)

    chunks = [d.page_content for d in vector_store.aadd_documents.await_args.args[0]]
    assert max(len(tokenizer.tokenize(chunk)) for chunk in chunks) <= MAX_TOKENS
    for line in lines:
        assert any(line in chunk for chunk in chunks)
