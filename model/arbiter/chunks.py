"""Read the chunk records Mae's pipeline produces and check their shape."""

import json
from pathlib import Path

REQUIRED_FIELDS = ("chunk_id", "text")
REQUIRED_METADATA = ("game_id", "authority", "source_title")


def check_chunk(record):
    """Return the record if it has every required field, else raise ValueError."""
    if not isinstance(record, dict):
        raise ValueError(f"chunk is not a JSON object: {record!r}")
    metadata = record.get("metadata") or {}
    missing = [name for name in REQUIRED_FIELDS if not record.get(name)]
    missing += [f"metadata.{name}" for name in REQUIRED_METADATA if not metadata.get(name)]
    if missing:
        label = record.get("chunk_id", "<no chunk_id>")
        raise ValueError(f"chunk {label} is missing: {', '.join(missing)}")
    return record


def parse_chunks(text):
    """Parse one file's text: a JSON object, a JSON array, or JSON Lines."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = [json.loads(line) for line in text.splitlines() if line.strip()]
    return data if isinstance(data, list) else [data]


def _local_texts(path):
    path = Path(path)
    files = sorted(p for p in path.rglob("*") if p.suffix in (".json", ".jsonl")) \
        if path.is_dir() else [path]
    for file in files:
        yield file.read_text(encoding="utf-8")


def _s3_texts(uri):
    import boto3  # imported here so local use and tests need no AWS setup

    bucket, _, prefix = uri.removeprefix("s3://").partition("/")
    s3 = boto3.client("s3")
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
        for item in page.get("Contents", []):
            if item["Key"].endswith((".json", ".jsonl")):
                body = s3.get_object(Bucket=bucket, Key=item["Key"])["Body"]
                yield body.read().decode("utf-8")


def read_chunks(path):
    """Yield checked chunks from a local file, a local folder, or an s3:// prefix."""
    texts = _s3_texts(path) if str(path).startswith("s3://") else _local_texts(path)
    for text in texts:
        for record in parse_chunks(text):
            yield check_chunk(record)
