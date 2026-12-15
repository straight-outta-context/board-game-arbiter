"""Embed text and search the vector index."""

import json

from . import config


def _client(service):
    import boto3

    return boto3.client(service, region_name=config.REGION)


def embed(text, bedrock=None):
    """Turn text into a vector with Titan Embed v2."""
    bedrock = bedrock or _client("bedrock-runtime")
    response = bedrock.invoke_model(
        modelId=config.EMBED_MODEL_ID,
        body=json.dumps({
            "inputText": text,
            "dimensions": config.EMBED_DIMENSIONS,
            "normalize": True,
        }),
    )
    return json.loads(response["body"].read())["embedding"]


def retrieve(query, game_id, top_k=None, bedrock=None, vectors=None):
    """Return the chunks closest to the query, from this game only.

    Each result has the ingestion chunk shape (chunk_id, text, metadata) plus
    the search distance. The game filter runs inside the index, so a chunk
    from another game is never returned however well it matches.
    """
    vectors = vectors or _client("s3vectors")
    response = vectors.query_vectors(
        vectorBucketName=config.VECTOR_BUCKET,
        indexName=config.VECTOR_INDEX,
        queryVector={"float32": embed(query, bedrock)},
        topK=config.TOP_K if top_k is None else top_k,
        filter={"game_id": {"$eq": game_id}},
        returnMetadata=True,
        returnDistance=True,
    )
    chunks = []
    for hit in response["vectors"]:
        metadata = dict(hit.get("metadata") or {})
        text = metadata.pop("text", "")
        chunks.append({
            "chunk_id": hit["key"],
            "text": text,
            "metadata": metadata,
            "distance": hit.get("distance"),
        })
    return chunks
