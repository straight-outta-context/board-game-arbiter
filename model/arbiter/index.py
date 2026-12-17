"""Embed chunks and write them to the vector index.

Run from the model/ folder:

    python -m arbiter.index tests/sample_chunks.jsonl
    python -m arbiter.index s3://some-bucket/chunks/

Re-running is safe: a chunk with the same chunk_id replaces the old one.
"""

import argparse
import json

from . import config
from .chunks import read_chunks
from .retrieve import _client, embed

BATCH_SIZE = 100


def flatten(value):
    """Make a metadata value storable: the index takes no nested objects.

    A player count of {"min": 3, "max": 4} becomes "3-4". Any other object is
    stored as its JSON text.
    """
    if isinstance(value, dict):
        if set(value) == {"min", "max"}:
            return f"{value['min']}-{value['max']}"
        return json.dumps(value, sort_keys=True)
    return value


def to_vector(chunk, embedding):
    """Build one index entry. The chunk text is stored beside its metadata."""
    metadata = {k: flatten(v) for k, v in chunk["metadata"].items() if v is not None}
    metadata["text"] = chunk["text"]
    return {
        "key": chunk["chunk_id"],
        "data": {"float32": embedding},
        "metadata": metadata,
    }


def index_chunks(chunks, bedrock=None, vectors=None):
    """Embed and store every chunk. Returns how many were written."""
    bedrock = bedrock or _client("bedrock-runtime")
    vectors = vectors or _client("s3vectors")
    batch, written = [], 0

    def flush():
        nonlocal written
        if batch:
            vectors.put_vectors(
                vectorBucketName=config.VECTOR_BUCKET,
                indexName=config.VECTOR_INDEX,
                vectors=list(batch),
            )
            written += len(batch)
            batch.clear()

    for chunk in chunks:
        game_id = chunk["metadata"]["game_id"]
        if game_id not in config.GAMES:
            raise ValueError(
                f"chunk {chunk['chunk_id']} has game_id {game_id!r}, "
                "which is not in games.json"
            )
        batch.append(to_vector(chunk, embed(chunk["text"], bedrock)))
        if len(batch) >= BATCH_SIZE:
            flush()
    flush()
    return written


def main():
    parser = argparse.ArgumentParser(description="Index rule chunks for retrieval.")
    parser.add_argument("path", help="chunk file, folder, or s3:// prefix")
    args = parser.parse_args()
    count = index_chunks(read_chunks(args.path))
    print(f"Indexed {count} chunks into {config.VECTOR_BUCKET}/{config.VECTOR_INDEX}")


if __name__ == "__main__":
    main()
