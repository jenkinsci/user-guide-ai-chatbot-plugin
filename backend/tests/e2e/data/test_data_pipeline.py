from tests.mock_data.mock_collector_output_data import (
    COLLECTOR_OUTPUT_DISCOURSE_TOPICS,
    COLLECTOR_OUTPUT_PLUGIN_DOCS,
    COLLECTOR_OUTPUT_REDDIT_THREADS,
    COLLECTOR_OUTPUT_JENKINS_DOCS,
)
from tests.mock_data.expected_pipeline_output import (
    EXPECTED_CHUNKS,
    EXPECTED_CODE_BLOCKS,
)
from tests.pipeline_utils import count_chunks_per_document, read_json_folder
from pathlib import Path
from data.preprocessing.processors import start_processors
from data.formatting.formatters import start_formatters
from data.chunking.chunker import start_chunker
from data.models import DataSource
import json


async def test_data_pipeline(tmp_path: Path):
    SOURCES = [
        DataSource.JENKINS_DOCS,
        DataSource.PLUGIN_DOCS,
        DataSource.DISCOURSE_TOPICS,
        DataSource.REDDIT_THREADS,
    ]

    output_dir = tmp_path / "output"
    output_dir.mkdir()

    raw_dir = output_dir / "raw"
    raw_dir.mkdir()

    # (Mock) Collection Phase
    COLLECTOR_OUTPUTS = {
        DataSource.JENKINS_DOCS: COLLECTOR_OUTPUT_JENKINS_DOCS,
        DataSource.PLUGIN_DOCS: COLLECTOR_OUTPUT_PLUGIN_DOCS,
        DataSource.DISCOURSE_TOPICS: COLLECTOR_OUTPUT_DISCOURSE_TOPICS,
        DataSource.REDDIT_THREADS: COLLECTOR_OUTPUT_REDDIT_THREADS,
    }

    for source, data in COLLECTOR_OUTPUTS.items():
        (raw_dir / f"{source.value}.json").write_text(json.dumps(data))

    # Preprocessing Phase
    start_processors(SOURCES, output_dir)

    # Formatting Phase
    start_formatters(SOURCES, output_dir)

    # Chunking Phase
    await start_chunker(SOURCES, output_dir, test=True)

    # Verifying outputs (chunks)
    chunks_dir = output_dir / "chunks"

    for source in SOURCES:
        chunks = read_json_folder(chunks_dir / source.value)
        assert count_chunks_per_document(chunks) == EXPECTED_CHUNKS[source]

    expected_code_blocks = {
        code_block_id: chunk_count
        for source in SOURCES
        for code_block_id, chunk_count in EXPECTED_CODE_BLOCKS[source].items()
    }
    code_block_chunks = read_json_folder(chunks_dir / "code_blocks")
    assert count_chunks_per_document(code_block_chunks) == expected_code_blocks
