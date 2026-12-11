"""Callable processing core shared by the local CLI and a future API worker."""

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .chunk import make_chunks
from .extract import extract_file
from .models import ChunkingConfig, DocumentMetadata, PipelineConfig, Source
from .storage import write_artifacts


@dataclass(frozen=True)
class ProcessingResult:
    document_id: str
    extracted_block_count: int
    chunk_count: int
    artifact_paths: dict[str, Path]


def metadata_from_manifest(
    source: Source,
    defaults: PipelineConfig,
    retrieved_at: str | None = None,
) -> DocumentMetadata:
    """Adapt a manifest entry to the same metadata object an API worker supplies."""
    retrieved_at = retrieved_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    return DocumentMetadata.from_mapping(
        {
            "document_id": source.document_id or source.source_id,
            "game_id": defaults.game_id,
            "game_name": defaults.game_name,
            "edition_id": source.edition_id,
            "expansion_id": source.expansion_id,
            "player_count": source.player_count.as_dict() if source.player_count else None,
            "language": defaults.language,
            "source_id": source.source_id,
            "source_name": source.source_name,
            "source_type": source.source_type,
            "authority": source.authority,
            "source_title": source.title,
            "source_url": source.url,
            "source_version": source.source_version or retrieved_at[:10],
            "retrieved_at": retrieved_at,
        },
        document_id=source.document_id or source.source_id,
    )


def process_document(
    input_path: Path,
    metadata: DocumentMetadata | dict[str, Any],
    output_dir: Path = Path("data"),
    *,
    chunk_size: int = 1800,
    chunk_overlap: int = 200,
    copy_raw: bool = True,
) -> ProcessingResult:
    """Extract, normalize, chunk, and write one document independent of a manifest.

    An API worker can pass the metadata row after resolving `game_id` and
    `source_id`, and a temporary local path for the object uploaded to S3.
    Set `copy_raw=False` when the original is already durably stored in S3.
    """
    input_path = Path(input_path).resolve()
    if not input_path.is_file():
        raise FileNotFoundError(f"Input document does not exist: {input_path}")
    if chunk_size < 1 or chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("Require chunk_size > 0 and 0 <= chunk_overlap < chunk_size.")

    document_metadata = (
        metadata
        if isinstance(metadata, DocumentMetadata)
        else DocumentMetadata.from_mapping(metadata)
    )
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    document_metadata = replace(
        document_metadata,
        retrieved_at=document_metadata.retrieved_at or now,
        source_version=document_metadata.source_version or now[:10],
    )

    blocks = extract_file(input_path)
    chunks = make_chunks(
        blocks,
        document_metadata,
        ChunkingConfig(chunk_size=chunk_size, chunk_overlap=chunk_overlap),
    )
    paths = write_artifacts(
        document_metadata.document_id,
        input_path,
        blocks,
        chunks,
        Path(output_dir).resolve(),
        copy_raw=copy_raw,
    )
    return ProcessingResult(
        document_id=document_metadata.document_id,
        extracted_block_count=len(blocks),
        chunk_count=len(chunks),
        artifact_paths=paths,
    )
