from vectordb.qdrant import get_vector_store
from langchain_core.documents import Document
from qdrant_client import models
import asyncio


class RetrievalError(RuntimeError):
    """The vector store could not be initialized or searched."""


async def hybrid_retriever(
    query: str, payload_filter: models.Filter | None = None, k: int = 2
) -> list[Document]:
    """
    Make a query using Qdrant Hybrid Retriever

    Args:
        query (str)
        metadata (dict): Filter using metadata
        k (int): Get top k results

    Returns:
        list[Document]

    Raises:
        RetrievalError: The search failed rather than returning no matches.
    """
    try:
        return await get_vector_store().asimilarity_search(
            query=query, k=k, filter=payload_filter
        )
    except Exception as exc:
        # Log the cause on the server without sending provider details to the model.
        print(f"VectorDB Error: {exc!r}")
        raise RetrievalError("vector database retrieval failed.") from exc


if __name__ == "__main__":
    query = "Jenkins EC2 memory"
    results = asyncio.run(hybrid_retriever(query))
    print(results)
