import pytest
from data.preprocessing.processors import start_processors
from data.formatting.formatters import start_formatters
from data.chunking.chunker import start_chunker
from data.embedding.embedder import embedder
from data.models import DataSource
from pathlib import Path
from langchain_qdrant import QdrantVectorStore
from tests.mock_data.expected_pipeline_output import (
    EXPECTED_CHUNKS,
    EXPECTED_CODE_BLOCKS,
    EXPECTED_DOCUMENTS,
)
from tests.mock_data.mock_collector_output_data import (
    COLLECTOR_OUTPUT_DISCOURSE_TOPICS,
    COLLECTOR_OUTPUT_JENKINS_DOCS,
    COLLECTOR_OUTPUT_PLUGIN_DOCS,
    COLLECTOR_OUTPUT_REDDIT_THREADS,
)
from tests.integration.data.utils import COLLECTION_NAME, ephemeral_vector_db
from tests.pipeline_utils import count_chunks_per_document, read_json_folder
from data.tools.common import write_json_file

COLLECTOR_OUTPUTS = {
    DataSource.JENKINS_DOCS: COLLECTOR_OUTPUT_JENKINS_DOCS,
    DataSource.PLUGIN_DOCS: COLLECTOR_OUTPUT_PLUGIN_DOCS,
    DataSource.DISCOURSE_TOPICS: COLLECTOR_OUTPUT_DISCOURSE_TOPICS,
    DataSource.REDDIT_THREADS: COLLECTOR_OUTPUT_REDDIT_THREADS,
}


@pytest.mark.parametrize("source", COLLECTOR_OUTPUTS, ids=lambda source: source.value)
async def test_source_pipeline(
    source: DataSource, tmp_path: Path, ephemeral_vector_db: QdrantVectorStore
):
    output_dir = tmp_path / "output"
    write_json_file(
        output_dir / "raw" / f"{source.value}.json", COLLECTOR_OUTPUTS[source]
    )

    start_processors([source], output_dir)
    start_formatters([source], output_dir)
    documents = read_json_folder(output_dir / "documents" / source.value)
    metadata_by_id = {doc["id"]: doc["metadata"] for doc in documents}
    assert metadata_by_id == EXPECTED_DOCUMENTS[source]

    # Chunking Phase
    await start_chunker([source], output_dir, test=True)
    chunks = read_json_folder(output_dir / "chunks" / source.value)
    code_block_chunks = read_json_folder(output_dir / "chunks" / "code_blocks")
    assert count_chunks_per_document(chunks) == EXPECTED_CHUNKS[source]
    assert count_chunks_per_document(code_block_chunks) == EXPECTED_CODE_BLOCKS[source]

    links_to_code_blocks = {
        (code_block_id, chunk["id"])
        for chunk in chunks
        for code_block_id in chunk["metadata"].get("cb_ids", [])
    }
    links_to_chunks = {
        (chunk["metadata"]["parent_id"], chunk["metadata"].get("related_id"))
        for chunk in code_block_chunks
    }
    linked_code_blocks = {code_block_id for code_block_id, _ in links_to_code_blocks}
    assert linked_code_blocks == set(EXPECTED_CODE_BLOCKS[source])
    assert links_to_chunks <= links_to_code_blocks

    embedder([source], output_dir, ephemeral_vector_db)
    stored_chunks = ephemeral_vector_db.client.count(COLLECTION_NAME).count
    assert stored_chunks == len(chunks) + len(code_block_chunks)
    for chunk in chunks:
        [result] = ephemeral_vector_db.similarity_search(chunk["page_content"], k=1)
        assert result.metadata["_id"] == chunk["id"]
        assert result.metadata["parent_id"] == chunk["metadata"]["parent_id"]
