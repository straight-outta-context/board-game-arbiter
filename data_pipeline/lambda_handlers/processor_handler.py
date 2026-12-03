"""Step Functions task that processes one document staged in the raw S3 prefix."""

import logging
import os
from pathlib import Path, PurePosixPath
import re
import tempfile
from typing import Any

import boto3

from board_game_arbiter_ingest import process_document

logger = logging.getLogger()
logger.setLevel(logging.INFO)
s3 = boto3.client("s3")

_DOCUMENT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Process a raw S3 object and store extracted text and chunks in S3."""
    bucket = os.environ["BGA_BUCKET"]
    raw_prefix = _prefix(os.environ.get("BGA_RAW_PREFIX", "raw/"))
    extracted_prefix = _prefix(os.environ.get("BGA_EXTRACTED_PREFIX", "extracted/"))
    chunks_prefix = _prefix(os.environ.get("BGA_CHUNKS_PREFIX", "chunks/"))

    document_id = str(event.get("document_id", "")).strip()
    raw_bucket = str(event.get("raw_bucket", bucket)).strip()
    raw_key = str(event.get("raw_key", "")).lstrip("/")
    metadata = event.get("metadata")
    if not _DOCUMENT_ID.fullmatch(document_id):
        raise ValueError("document_id must use letters, numbers, hyphens, or underscores.")
    if not isinstance(metadata, dict):
        raise ValueError("Input requires a metadata object.")
    if raw_bucket != bucket:
        raise ValueError("raw_bucket must match the configured pipeline bucket.")
    if not raw_key.startswith(raw_prefix) or ".." in PurePosixPath(raw_key).parts:
        raise ValueError(f"raw_key must be within the {raw_prefix!r} prefix.")

    chunk_size = int(os.environ.get("BGA_CHUNK_SIZE", "1800"))
    chunk_overlap = int(os.environ.get("BGA_CHUNK_OVERLAP", "200"))
    output_keys: dict[str, str] = {}

    with tempfile.TemporaryDirectory(prefix="bga-ingest-") as temp_dir:
        work_dir = Path(temp_dir)
        input_path = work_dir / PurePosixPath(raw_key).name
        output_dir = work_dir / "artifacts"
        s3.download_file(bucket, raw_key, str(input_path))
        result = process_document(
            input_path=input_path,
            metadata=metadata,
            output_dir=output_dir,
            document_id=document_id,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            copy_raw=False,
        )

        output_keys["extracted_key"] = f"{extracted_prefix}{document_id}.jsonl"
        output_keys["chunks_key"] = f"{chunks_prefix}{document_id}.jsonl"
        s3.upload_file(
            str(result.artifact_paths["extracted"]), bucket, output_keys["extracted_key"]
        )
        s3.upload_file(str(result.artifact_paths["chunks"]), bucket, output_keys["chunks_key"])

    logger.info(
        "Processed document %s: %s blocks, %s chunks",
        document_id,
        result.extracted_block_count,
        result.chunk_count,
    )
    return {
        "document_id": document_id,
        "status": "chunked",
        "extracted_block_count": result.extracted_block_count,
        "chunk_count": result.chunk_count,
        "bucket": bucket,
        **output_keys,
    }


def _prefix(value: str) -> str:
    value = value.strip("/")
    return f"{value}/" if value else ""
