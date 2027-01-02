from collections import Counter
from pathlib import Path
from data.tools.common import read_json_file


def read_json_folder(folder: Path) -> list[dict]:
    """Load every JSON file the pipeline saved in a folder."""
    return [read_json_file(file) for file in folder.glob("*.json")]


def count_chunks_per_document(chunks: list[dict]) -> Counter:
    """Count how many chunks each document, or code block, was split into."""
    return Counter(chunk["metadata"]["parent_id"] for chunk in chunks)
