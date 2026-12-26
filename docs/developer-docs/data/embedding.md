# Embedding

## Overview
This module handles the embedding phase of the data pipeline. It reads previously generated JSON chunk files from the filesystem, reconstructs them into LangChain `Document` objects, and uploads them in batches to a Qdrant vector store for semantic search.

**To run embedding phase:**
```bash
python -m data.embedding.embedder
```

## Embedding Models

Each chunk is stored with two vectors, which are used together for hybrid search:

| Vector | Default model | Setting |
|---|---|---|
| Dense | `all-MiniLM-L6-v2` | `HUGGING_FACE_EMBEDDING_NAME` |
| Sparse | `Qdrant/bm25` | `FAST_EMBED_SPARSE_MODEL_NAME` |

`EMBEDDING_SIZE` must match the vector size of the dense model (384 for the default one). See [Configuration](../../user-guide/configuration.md) for how to change these settings.

After changing a model, set a new `QDRANT_COLLECTION_NAME` and run the embedding phase again. The existing vectors come from the old model, and the vector size is fixed when the collection is created.

## Functions

### `embedder`
Reads chunk files for specified data sources, reconstructs them into document objects, and inserts them into the vector database in batches.

**Logic and Data Flow:**
1.  **Directory Mapping**: Maps each source to its respective subdirectory inside `{output_dir}/chunks/`.
2.  **Document Reconstruction**: Iterates through all `.json` files in the source directory, reads the content, and reconstructs LangChain `Document` objects using the `page_content`, `metadata`, and `id`.
3.  **Batch Insertion**: To optimize memory and network usage, documents are pushed to the Qdrant vector store in batches of 5,000 using `vector_store.add_documents()`.
