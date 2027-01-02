import pytest
from langchain_qdrant import QdrantVectorStore
from qdrant_client import QdrantClient
from langchain_core.embeddings import DeterministicFakeEmbedding
from qdrant_client.http.models import Distance, VectorParams

COLLECTION_NAME = "test_collection"
VECTOR_SIZE = 384


@pytest.fixture
def ephemeral_vector_db():
    client = QdrantClient(":memory:")

    test_embedding_model = DeterministicFakeEmbedding(size=VECTOR_SIZE)

    client.create_collection(
        collection_name=COLLECTION_NAME,
        vectors_config=VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE),
    )

    temporary_db = QdrantVectorStore(
        client=client,
        collection_name=COLLECTION_NAME,
        embedding=test_embedding_model,
    )

    yield temporary_db

    client.delete_collection(COLLECTION_NAME)
