"""Step Functions task that indexes one document's chunks with the model's indexer.

It runs after the processor and calls the model backend's arbiter.index.index_chunks, the same
code behind `python -m arbiter.index s3://<bucket>/chunks/`, on one chunk file.
"""

import logging
import os
from typing import Any

from arbiter.chunks import read_chunks
from arbiter.index import index_chunks

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def _prefix(value: str) -> str:
    value = value.strip("/")
    return f"{value}/" if value else ""


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Embed the chunks in event["chunks_key"] and write them to the vector index."""
    bucket = os.environ["BGA_BUCKET"]
    chunks_prefix = _prefix(os.environ.get("BGA_CHUNKS_PREFIX", "chunks/"))

    document_id = str(event.get("document_id", "")).strip()
    chunks_key = str(event.get("chunks_key", "")).lstrip("/")
    if str(event.get("bucket", bucket)) != bucket:
        raise ValueError("bucket must match the configured pipeline bucket.")
    if not chunks_key.startswith(chunks_prefix) or not chunks_key.endswith(".jsonl") or ".." in chunks_key:
        raise ValueError(f"chunks_key must be a .jsonl file within the {chunks_prefix!r} prefix.")

    # read_chunks lists by prefix, so pass the full key to read just this one file.
    count = index_chunks(read_chunks(f"s3://{bucket}/{chunks_key}"))
    logger.info("Indexed %s chunks for document %s", count, document_id)
    return {"document_id": document_id, "status": "indexed", "indexed_count": count}
